# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Prorate basic wage and transport: the rules are noupdate data."""

from odoo import SUPERUSER_ID, api

RULES = {
    "salary_rule_basic": (
        "result = contract.wage",
        "result = contract.wage * payslip.l10n_co_period_days / 30.0",
    ),
    "salary_rule_aux_transport": (
        "result = contract.company_id.l10n_co_transport_assistance",
        "result = contract.company_id.l10n_co_transport_assistance * payslip.l10n_co_period_days / 30.0",
    ),
}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for xmlid, (old, new) in RULES.items():
        rule = env.ref("l10n_co_hr_payroll." + xmlid, raise_if_not_found=False)
        if not rule:
            continue
        code = [
            line.strip()
            for line in (rule.amount_python_compute or "").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        # Rules customized by the user are left untouched.
        if code == [old]:
            rule.amount_python_compute = new
