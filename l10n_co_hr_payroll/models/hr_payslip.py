# Copyright 2026 Juan Arcos
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .dates import days_360


class HrPayslip(models.Model):
    _inherit = "hr.payslip"

    # Category codes owned by this localization (see data/hr_salary_rule_data.xml)
    L10N_CO_CATEGORY_IBC = ("BASIC", "SALARIAL")
    L10N_CO_CATEGORY_DEVENGO = ("BASIC", "SALARIAL", "NO_SALARIAL")
    L10N_CO_CATEGORY_DEDUCTION = ("DEDUCTION",)
    L10N_CO_CATEGORY_NET = ("NET",)
    L10N_CO_CATEGORY_EMPLOYER_SS = ("EMPLOYER_SS",)
    L10N_CO_CATEGORY_PARAFISCAL = ("PARAFISCAL",)
    L10N_CO_CATEGORY_PROVISION = ("PROVISION",)

    # A duplicated payslip is a new one: it was never refunded.
    refunded_id = fields.Many2one(copy=False)
    currency_id = fields.Many2one(
        "res.currency",
        related="company_id.currency_id",
        readonly=True,
    )
    l10n_co_ibc = fields.Monetary(
        string="IBC",
        currency_field="currency_id",
        compute="_compute_l10n_co_columns",
        help="Ingreso Base de Cotización: salario + otros devengados "
        "salariales (horas extras, comisiones, etc.). No incluye el auxilio "
        "de transporte.",
    )
    l10n_co_total_devengado = fields.Monetary(
        string="Total Devengado",
        currency_field="currency_id",
        compute="_compute_l10n_co_columns",
    )
    l10n_co_total_deducciones = fields.Monetary(
        string="Total Deducciones",
        currency_field="currency_id",
        compute="_compute_l10n_co_columns",
    )
    l10n_co_neto = fields.Monetary(
        string="Neto a Pagar",
        currency_field="currency_id",
        compute="_compute_l10n_co_columns",
    )
    l10n_co_employer_cost = fields.Monetary(
        string="Costo Total para el Empleador",
        currency_field="currency_id",
        compute="_compute_l10n_co_columns",
        help="Total que representa la nómina para el empleador: neto a pagar "
        "más aportes a la seguridad social, parafiscales y provisiones de "
        "prestaciones sociales.",
    )
    l10n_co_worked_days = fields.Integer(
        string="Días trabajados (manual)",
        default=0,
        help="Si es mayor que 0, reemplaza los días liquidados del recibo. "
        "En 0 se calculan del periodo y el contrato en meses de 30 días.",
    )
    l10n_co_period_days = fields.Integer(
        string="Días liquidados",
        compute="_compute_l10n_co_period_days",
        help="Proporción del salario mensual que paga este recibo: días / 30.",
    )

    def _l10n_co_contract(self):
        self.ensure_one()
        return self.contract_id or self.employee_id.contract_id

    @api.depends(
        "date_from",
        "date_to",
        "contract_id.date_start",
        "contract_id.date_end",
        "l10n_co_worked_days",
    )
    def _compute_l10n_co_period_days(self):
        for slip in self:
            days = slip.l10n_co_worked_days
            if days <= 0 and slip.date_from and slip.date_to:
                contract = slip._l10n_co_contract()
                start = max(slip.date_from, contract.date_start or slip.date_from)
                end = min(slip.date_to, contract.date_end or slip.date_to)
                days = min(days_360(start, end), 30)
            slip.l10n_co_period_days = days

    # ------------------------------------------------------------------
    # Monthly consolidation (DIAN receives one document per month)
    # ------------------------------------------------------------------

    def _l10n_co_month_slips(self):
        """Every payslip of the employee ending in the same month."""
        self.ensure_one()
        start = self.date_to.replace(day=1)
        return self.search([
            ("employee_id", "=", self.employee_id.id),
            ("company_id", "=", self.company_id.id),
            ("date_to", ">=", start),
            ("date_to", "<", start + relativedelta(months=1)),
        ])

    def _l10n_co_payable_month_slips(self):
        """Month payslips that pay something: no cancellations nor refunds."""
        return self._l10n_co_month_slips().filtered(
            lambda s: s.state != "cancel"
            and not s.credit_note
            and s.refunded_id.state != "done"
        )

    def _l10n_co_is_month_closing(self):
        """True for the payslip that reports the month."""
        self.ensure_one()
        contract = self._l10n_co_contract()
        if contract.schedule_pay != "semi-monthly":
            return True
        return self.date_to.day > 15 or bool(
            contract.date_end and contract.date_end <= self.date_to
        )

    def _l10n_co_monthly_values(self):
        """Consolidated figures of the month closed by this payslip."""
        self.ensure_one()
        contract = self._l10n_co_contract()
        slips = self._l10n_co_payable_month_slips()
        done = slips.filtered(lambda s: s.state == "done")
        if self not in done:
            raise UserError(_("Confirme el recibo antes de reportar el mes."))
        if contract.schedule_pay == "semi-monthly":
            if slips - done:
                raise UserError(_("Hay recibos del mes sin confirmar."))
            middle = self.date_to.replace(day=15)
            started = not contract.date_start or contract.date_start <= middle
            if started and min(done.mapped("date_from")) > middle:
                raise UserError(_("Falta el recibo de la primera quincena."))
        date_from = min(done.mapped("date_from"))
        date_to = max(done.mapped("date_to"))
        start = contract.date_start or date_from
        end = contract.date_end
        if (end and end < date_from) or start > date_to:
            raise UserError(_("El contrato no coincide con el periodo del recibo."))
        retirement = end if end and end <= date_to else False
        company = self.company_id
        return {
            "slips": done,
            "lines": done.line_ids,
            "date_from": date_from,
            "date_to": date_to,
            "date_start": start,
            "date_end": retirement,
            "worked_days": min(sum(done.mapped("l10n_co_period_days")), 30),
            "tenure_days": days_360(start, retirement or date_to),
            "health_rate": company.l10n_co_health_employee_percentage,
            "pension_rate": company.l10n_co_pension_employee_percentage,
        }

    def _l10n_co_category_total(self, codes):
        self.ensure_one()
        return sum(
            self.line_ids.filtered(
                lambda line: line.category_id.code in codes
            ).mapped("total")
        )

    @api.depends(
        "line_ids",
        "line_ids.total",
        "line_ids.category_id",
        "line_ids.category_id.code",
    )
    def _compute_l10n_co_columns(self):
        for slip in self:
            slip.l10n_co_ibc = slip._l10n_co_category_total(
                self.L10N_CO_CATEGORY_IBC
            )
            slip.l10n_co_total_devengado = slip._l10n_co_category_total(
                self.L10N_CO_CATEGORY_DEVENGO
            )
            slip.l10n_co_total_deducciones = -(
                slip._l10n_co_category_total(self.L10N_CO_CATEGORY_DEDUCTION)
            )
            slip.l10n_co_neto = slip._l10n_co_category_total(
                self.L10N_CO_CATEGORY_NET
            )
            slip.l10n_co_employer_cost = slip._l10n_co_category_total(
                self.L10N_CO_CATEGORY_NET
                + self.L10N_CO_CATEGORY_EMPLOYER_SS
                + self.L10N_CO_CATEGORY_PARAFISCAL
                + self.L10N_CO_CATEGORY_PROVISION
            )