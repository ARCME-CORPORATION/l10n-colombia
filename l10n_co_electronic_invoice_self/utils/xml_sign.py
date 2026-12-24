# Copyright 2025 IKU Solutions - Yan Chirino <yan.chirino@iku.solutions>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Digital signing helpers for DIAN Colombia (XAdES-EPES + WS-Security).

This module performs the XML-DSig operations using only ``lxml`` and
``cryptography`` (both core Odoo dependencies).  The RSA-SHA256 (PKCS#1 v1.5)
signature computation is identical to the one performed by Odoo's own
``certificate`` module (see ``certificate.key._sign``), so no third-party
signing library is required.

The canonicalization / digest / sign logic is a port of the helpers shipped by
Odoo Enterprise in ``l10n_co_edi/xml_utils.py``.
"""
import base64
import hashlib
import logging
import random
import uuid
from copy import deepcopy
from datetime import datetime

import pytz
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import Encoding
from lxml import etree

from odoo import _
from odoo.exceptions import UserError

from ..utils.constants import (
    DEFAULT_POLICY_ID,
    DEFAULT_POLICY_NAME,
    NSD,
    POLICY_HASH_VALUE,
)

_logger = logging.getLogger(__name__)

DS_NS = "http://www.w3.org/2000/09/xmldsig#"
XADES_NS = "http://uri.etsi.org/01903/v1.3.2#"

INCLUSIVE_C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
EXCLUSIVE_C14N = "http://www.w3.org/2001/10/xml-exc-c14n#"
ENVELOPED_SIGNATURE = "http://www.w3.org/2000/09/xmldsig#enveloped-signature"
RSA_SHA256 = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
SHA256_DIGEST = "http://www.w3.org/2001/04/xmlenc#sha256"
SIGNED_PROPERTIES_TYPE = "http://uri.etsi.org/01903#SignedProperties"

EXT_NS = "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2"


def _ds(tag):
    return "{%s}%s" % (DS_NS, tag)


def _xades(tag):
    return "{%s}%s" % (XADES_NS, tag)


def _canonicalize_node(node, **kwargs):
    """Return the canonicalized (C14N) representation of ``node`` as bytes."""
    return etree.tostring(node, method="c14n", with_comments=False, **kwargs)


def _resolve_reference(uri, reference, base_uri=""):
    """Return the canonicalized bytes identified by a ``ds:Reference``.

    Ported from ``l10n_co_edi/xml_utils.py`` (Odoo Enterprise).
    """
    transform_nodes = reference.findall(".//{*}Transform")
    exc_c14n = bool(transform_nodes) and transform_nodes[0].attrib.get(
        "Algorithm"
    ) == EXCLUSIVE_C14N
    prefix_list = []
    if exc_c14n:
        inclusive_ns_node = transform_nodes[0].find(".//{*}InclusiveNamespaces")
        if (
            inclusive_ns_node is not None
            and inclusive_ns_node.attrib.get("PrefixList")
        ):
            prefix_list = inclusive_ns_node.attrib.get("PrefixList").split(" ")

    node = deepcopy(reference.getroottree().getroot())
    if uri == base_uri:
        # Base URI: whole document, without the signature (default is empty URI)
        for signature in node.findall(".//{*}Signature"):
            if signature.tail:
                if signature.getprevious() is not None:
                    signature.getprevious().tail = "".join(
                        [signature.getprevious().tail or "", signature.tail or ""]
                    )
                else:
                    signature.getparent().text = "".join(
                        [signature.getparent().text or "", signature.tail or ""]
                    )
            signature.getparent().remove(signature)
        return _canonicalize_node(
            node, exclusive=exc_c14n, inclusive_ns_prefixes=prefix_list
        )

    if uri.startswith("#"):
        results = node.xpath(
            "//*[@*[local-name() = 'Id']=$uri]", uri=uri.lstrip("#")
        )
        if len(results) == 1:
            return _canonicalize_node(
                results[0], exclusive=exc_c14n, inclusive_ns_prefixes=prefix_list
            )
        if len(results) > 1:
            raise UserError(
                _(
                    "Ambiguous reference URI %(uri)s resolved to %(count)d nodes",
                    uri=uri,
                    count=len(results),
                )
            )

    raise UserError(_("URI %(uri)s not found", uri=uri))


def _set_reference_digests(sign_node):
    """Compute and fill every ``ds:DigestValue`` inside ``ds:SignedInfo``."""
    for reference in sign_node.findall(".//{*}Reference"):
        digest_value = reference.find(".//{*}DigestValue")
        if digest_value is None:
            continue
        ref_node = _resolve_reference(reference.get("URI", ""), reference)
        digest_value.text = base64.b64encode(hashlib.sha256(ref_node).digest())


def _sign_signed_info(sign_node, private_key):
    """Canonicalize ``ds:SignedInfo`` and fill ``ds:SignatureValue``.

    The signature is computed with RSA-SHA256 (PKCS#1 v1.5), exactly as Odoo's
    ``certificate.key._sign`` does internally.
    """
    signed_info = sign_node.find(_ds("SignedInfo"))
    signature_value = sign_node.find(_ds("SignatureValue"))

    exc_c14n = (
        signed_info.find(_ds("CanonicalizationMethod")).attrib.get("Algorithm")
        == EXCLUSIVE_C14N
    )
    prefix_list = []
    if exc_c14n:
        inclusive_ns_node = signed_info.find(_ds("CanonicalizationMethod")).find(
            ".//{*}InclusiveNamespaces"
        )
        if (
            inclusive_ns_node is not None
            and inclusive_ns_node.attrib.get("PrefixList")
        ):
            prefix_list = inclusive_ns_node.attrib.get("PrefixList").split(" ")

    canonicalized = _canonicalize_node(
        signed_info, exclusive=exc_c14n, inclusive_ns_prefixes=prefix_list
    )
    signature = private_key.sign(
        canonicalized,
        padding.PKCS1v15(),
        hashes.SHA256(),
    )
    signature_value.text = base64.b64encode(signature).decode()


class XMLSigner:
    """Firma XML según estándares DIAN Colombia."""

    def __init__(self, exchange_record, public_cert, private_key):
        self.exchange_record = exchange_record
        self.public_cert = public_cert
        self.private_key = private_key

    def sign_xml(self, xml_content):
        try:
            return self._document_sign(xml_content)
        except Exception as e:
            _logger.error("Error al firmar XML: %s", str(e))
            raise UserError(_("Error al firmar el XML: %s") % str(e)) from e

    # -------------------------------------------------------------------------
    # XAdES-EPES document signature
    # -------------------------------------------------------------------------

    def _document_sign(self, xml_content):
        """Build and sign a XAdES-EPES signature inside the UBL document."""
        signature_id = "Signature%05d" % random.randint(1, 99999)
        signed_properties_id = signature_id + "-SignedProperties%05d" % random.randint(
            1, 99999
        )
        key_info_id = "KeyInfo%05d" % random.randint(1, 99999)
        reference_id = "Reference%05d" % random.randint(1, 99999)
        object_id = "Object%05d" % random.randint(1, 99999)

        root = etree.fromstring(xml_content)

        cert_der = self.public_cert.public_bytes(Encoding.DER)
        cert_der_b64 = base64.b64encode(cert_der).decode()
        cert_digest_b64 = base64.b64encode(hashlib.sha256(cert_der).digest()).decode()
        issuer_name = self.public_cert.issuer.rfc4514_string()
        serial_number = str(self.public_cert.serial_number)

        sign = etree.Element(_ds("Signature"), nsmap={"ds": DS_NS})
        sign.set("Id", signature_id)

        # --- ds:SignedInfo ---
        signed_info = etree.SubElement(sign, _ds("SignedInfo"))
        etree.SubElement(signed_info, _ds("CanonicalizationMethod")).set(
            "Algorithm", INCLUSIVE_C14N
        )
        etree.SubElement(signed_info, _ds("SignatureMethod")).set(
            "Algorithm", RSA_SHA256
        )

        # Reference to the SignedProperties
        ref_sp = etree.SubElement(signed_info, _ds("Reference"))
        ref_sp.set("URI", "#" + signed_properties_id)
        ref_sp.set("Type", SIGNED_PROPERTIES_TYPE)
        etree.SubElement(ref_sp, _ds("DigestMethod")).set("Algorithm", SHA256_DIGEST)
        etree.SubElement(ref_sp, _ds("DigestValue"))

        # Reference to the KeyInfo
        ref_ki = etree.SubElement(signed_info, _ds("Reference"))
        ref_ki.set("URI", "#" + key_info_id)
        etree.SubElement(ref_ki, _ds("DigestMethod")).set("Algorithm", SHA256_DIGEST)
        etree.SubElement(ref_ki, _ds("DigestValue"))

        # Reference to the whole document (enveloped signature)
        ref_doc = etree.SubElement(signed_info, _ds("Reference"))
        ref_doc.set("Id", reference_id)
        ref_doc.set("URI", "")
        transforms = etree.SubElement(ref_doc, _ds("Transforms"))
        etree.SubElement(transforms, _ds("Transform")).set(
            "Algorithm", ENVELOPED_SIGNATURE
        )
        etree.SubElement(ref_doc, _ds("DigestMethod")).set("Algorithm", SHA256_DIGEST)
        etree.SubElement(ref_doc, _ds("DigestValue"))

        # --- ds:SignatureValue ---
        etree.SubElement(sign, _ds("SignatureValue"))

        # --- ds:KeyInfo ---
        key_info = etree.SubElement(sign, _ds("KeyInfo"))
        key_info.set("Id", key_info_id)
        x509_data = etree.SubElement(key_info, _ds("X509Data"))
        etree.SubElement(x509_data, _ds("X509Certificate")).text = cert_der_b64

        # --- ds:Object (xades:QualifyingProperties) ---
        object_node = etree.SubElement(sign, _ds("Object"))
        object_node.set("Id", object_id)
        qualifying_properties = etree.SubElement(
            object_node, _xades("QualifyingProperties"), nsmap={"xades": XADES_NS}
        )
        qualifying_properties.set("Target", "#" + signature_id)

        signed_properties = etree.SubElement(
            qualifying_properties, _xades("SignedProperties")
        )
        signed_properties.set("Id", signed_properties_id)

        signed_signature_properties = etree.SubElement(
            signed_properties, _xades("SignedSignatureProperties")
        )

        bogota_tz = pytz.timezone("America/Bogota")
        now = datetime.now(pytz.utc).astimezone(bogota_tz)
        etree.SubElement(
            signed_signature_properties, _xades("SigningTime")
        ).text = now.isoformat(timespec="milliseconds")

        signing_certificate = etree.SubElement(
            signed_signature_properties, _xades("SigningCertificate")
        )
        signing_certificate_cert = etree.SubElement(
            signing_certificate, _xades("Cert")
        )
        cert_digest = etree.SubElement(
            signing_certificate_cert, _xades("CertDigest")
        )
        etree.SubElement(cert_digest, _ds("DigestMethod")).set(
            "Algorithm", SHA256_DIGEST
        )
        etree.SubElement(cert_digest, _ds("DigestValue")).text = cert_digest_b64

        issuer_serial = etree.SubElement(
            signing_certificate_cert, _xades("IssuerSerial")
        )
        etree.SubElement(issuer_serial, _ds("X509IssuerName")).text = issuer_name
        etree.SubElement(issuer_serial, _ds("X509SerialNumber")).text = serial_number

        signature_policy_identifier = etree.SubElement(
            signed_signature_properties, _xades("SignaturePolicyIdentifier")
        )
        signature_policy_id = etree.SubElement(
            signature_policy_identifier, _xades("SignaturePolicyId")
        )
        sig_policy_id = etree.SubElement(signature_policy_id, _xades("SigPolicyId"))
        etree.SubElement(sig_policy_id, _xades("Identifier")).text = DEFAULT_POLICY_ID
        etree.SubElement(sig_policy_id, _xades("Description")).text = DEFAULT_POLICY_NAME

        sig_policy_hash = etree.SubElement(
            signature_policy_id, _xades("SigPolicyHash")
        )
        etree.SubElement(sig_policy_hash, _ds("DigestMethod")).set(
            "Algorithm", SHA256_DIGEST
        )
        etree.SubElement(sig_policy_hash, _ds("DigestValue")).text = POLICY_HASH_VALUE

        signer_role = etree.SubElement(
            signed_signature_properties, _xades("SignerRole")
        )
        claimed_roles = etree.SubElement(signer_role, _xades("ClaimedRoles"))
        etree.SubElement(claimed_roles, _xades("ClaimedRole")).text = "supplier"

        # Place the signature inside the second UBLExtension (or at the root if
        # no placeholder is available).
        placed = False
        ubl_extensions = root.find("{%s}UBLExtensions" % EXT_NS)
        if ubl_extensions is not None:
            ubl_extension_2 = ubl_extensions.findall("{%s}UBLExtension" % EXT_NS)
            if len(ubl_extension_2) >= 2:
                ext_content = ubl_extension_2[1].find(
                    "{%s}ExtensionContent" % EXT_NS
                )
                if ext_content is not None:
                    ext_content.append(sign)
                    placed = True
        if not placed:
            root.append(sign)

        # Hash and sign
        _set_reference_digests(sign)
        _sign_signed_info(sign, self.private_key)

        return etree.tostring(
            root, xml_declaration=True, encoding="UTF-8", standalone=True
        )

    # -------------------------------------------------------------------------
    # WS-Security SOAP envelope signature
    # -------------------------------------------------------------------------

    def _envelope_sign(self, soap_envelope):
        """Sign the SOAP envelope (WS-Security) and return the serialized bytes."""
        try:
            root = self._prepare_xml_for_signing(soap_envelope)

            sign_id = "SIG-%s" % uuid.uuid1()
            key_info_id = "KI-%s" % uuid.uuid1()
            binary_security_token_id = "X509-%s" % uuid.uuid1()

            sign = etree.Element(_ds("Signature"), nsmap={"ds": DS_NS})
            sign.set("Id", sign_id)

            signed_info = etree.SubElement(sign, _ds("SignedInfo"))
            etree.SubElement(signed_info, _ds("CanonicalizationMethod")).set(
                "Algorithm", EXCLUSIVE_C14N
            )
            etree.SubElement(signed_info, _ds("SignatureMethod")).set(
                "Algorithm", RSA_SHA256
            )

            header = root.find("soap:Header", namespaces=NSD)
            security = header.find("wsse:Security", namespaces=NSD)
            security.append(sign)

            wsu_ns = (
                "http://docs.oasis-open.org/wss/2004/01/"
                "oasis-200401-wss-wssecurity-utility-1.0.xsd"
            )
            to_id = header.find("wsa:To", namespaces=NSD).attrib.get(
                "{%s}Id" % wsu_ns
            )

            ref = etree.SubElement(signed_info, _ds("Reference"))
            ref.set("URI", "#%s" % to_id)
            transforms = etree.SubElement(ref, _ds("Transforms"))
            etree.SubElement(transforms, _ds("Transform")).set(
                "Algorithm", EXCLUSIVE_C14N
            )
            etree.SubElement(ref, _ds("DigestMethod")).set("Algorithm", SHA256_DIGEST)
            etree.SubElement(ref, _ds("DigestValue"))

            etree.SubElement(sign, _ds("SignatureValue"))

            key_info = etree.SubElement(sign, _ds("KeyInfo"))
            key_info.set("Id", key_info_id)

            binary_security_token = security.find(
                "wsse:BinarySecurityToken", namespaces=NSD
            )
            binary_security_token.attrib[etree.QName(NSD["wsu"], "Id")] = (
                binary_security_token_id
            )
            binary_security_token.text = base64.b64encode(
                self.public_cert.public_bytes(Encoding.DER)
            )

            security_token_reference = etree.SubElement(
                key_info,
                etree.QName(NSD["wsse"], "SecurityTokenReference"),
                nsmap={"wsse": NSD["wsse"]},
            )
            security_token_reference.attrib[etree.QName(NSD["wsu"], "Id")] = (
                "STR-%s" % uuid.uuid1()
            )
            key_info_reference = etree.SubElement(
                security_token_reference,
                etree.QName(NSD["wsse"], "Reference"),
                nsmap={"wsse": NSD["wsse"]},
            )
            key_info_reference.attrib["URI"] = "#%s" % binary_security_token_id
            key_info_reference.attrib["ValueType"] = (
                "http://docs.oasis-open.org/wss/2004/01/"
                "oasis-200401-wss-x509-token-profile-1.0#X509v3"
            )

            _set_reference_digests(sign)
            _sign_signed_info(sign, self.private_key)

            _logger.info("Mensaje SOAP firmado correctamente")
            return etree.tostring(root).decode("utf-8")
        except Exception as e:
            _logger.error("Error al firmar el mensaje SOAP: %s", e)
            raise UserError(
                _("Error al firmar el mensaje SOAP: %s") % str(e)
            ) from e

    def _prepare_xml_for_signing(self, xml_content):
        root = etree.fromstring(xml_content)
        # Normalizar textos donde típicamente hay indentación
        for e in root.iter():
            if e.text and e.text.strip():
                e.text = e.text.strip()
            elif e.text:
                e.text = None
            e.tail = None
        return root
