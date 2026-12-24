# Copyright 2025 IKU Solutions - Yan Chirino <yan.chirino@iku.solutions>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import fields, models


class BaseDocumentLayout(models.TransientModel):
    _inherit = "base.document.layout"

    account_fiscal_country_id = fields.Many2one(
        comodel_name="res.country",
        related="company_id.account_fiscal_country_id",
        readonly=True,
    )
