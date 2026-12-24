# Copyright 2026 Juan Arcos
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models


class ResPartnerBank(models.Model):
    _inherit = "res.partner.bank"

    l10n_co_account_type = fields.Selection(
        [
            ("Ahorros", "Ahorros"),
            ("Corriente", "Corriente"),
        ],
        string="Tipo de cuenta (DIAN)",
        default="Ahorros",
        help="Tipo de cuenta bancaria reportado en el nodo Pago de Nómina Electrónica DIAN.",
    )
