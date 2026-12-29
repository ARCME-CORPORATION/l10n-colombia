# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Recompute the stored digits, wrong for numbers of 10 digits or more."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    partners = (
        env["res.partner"]
        .with_context(active_test=False)
        .search([("vat", "!=", False), ("country_id.code", "=", "CO")])
    )
    field = partners._fields["l10n_co_verification_digit"]
    env.add_to_compute(field, partners)
    env.flush_all()
    _logger.info("Verification digit recomputed on %d contacts.", len(partners))
