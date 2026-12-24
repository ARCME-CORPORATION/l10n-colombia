# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from datetime import date

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from ..models.dates import days_360


@tagged("post_install", "-at_install")
class TestL10nCoPeriodicity(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref("base.main_company")
        cls.company.l10n_co_schedule_pay = "semi-monthly"
        cls.employee = cls.env["hr.employee"].create(
            {"name": "Quincenal", "company_id": cls.company.id}
        )
        journal = cls.env["account.journal"].create(
            {"name": "Nomina Q", "code": "NOMQ", "type": "general"}
        )
        cls.contract = cls.env["hr.contract"].create(
            {
                "name": "Contrato Q",
                "employee_id": cls.employee.id,
                "wage": 3000000,
                "date_start": "2026-01-01",
                "state": "open",
                "struct_id": cls.env.ref(
                    "l10n_co_hr_payroll.structure_colombia_monthly"
                ).id,
                "journal_id": journal.id,
            }
        )

    def _slip(self, date_from, date_to, done=True):
        slip = self.env["hr.payslip"].create(
            {
                "name": "Q",
                "employee_id": self.employee.id,
                "contract_id": self.contract.id,
                "struct_id": self.contract.struct_id.id,
                "date_from": date_from,
                "date_to": date_to,
            }
        )
        slip.compute_sheet()
        if done:
            slip.write({"state": "done"})
        return slip

    def _total(self, lines, code):
        return sum(lines.filtered(lambda line: line.code == code).mapped("total"))

    def test_days_360(self):
        cases = [
            (date(2026, 1, 1), date(2026, 1, 31), 30),
            (date(2026, 1, 16), date(2026, 1, 31), 15),
            (date(2026, 2, 16), date(2026, 2, 28), 15),
            (date(2025, 1, 1), date(2026, 12, 31), 720),
        ]
        for start, end, expected in cases:
            self.assertEqual(days_360(start, end), expected)

    def test_contract_uses_company_schedule(self):
        self.assertEqual(self.contract.schedule_pay, "semi-monthly")

    def test_two_halves_add_up_to_the_month(self):
        first = self._slip("2026-03-01", "2026-03-15")
        second = self._slip("2026-03-16", "2026-03-31")
        self.assertEqual(self._total(first.line_ids, "BASIC"), 1500000)
        self.assertFalse(first._l10n_co_is_month_closing())
        self.assertTrue(second._l10n_co_is_month_closing())
        month = second._l10n_co_monthly_values()
        self.assertEqual(month["worked_days"], 30)
        self.assertEqual(self._total(month["lines"], "BASIC"), 3000000)
        self.assertAlmostEqual(
            self._total(month["lines"], "HEALTH_EMP_DEDUCTION"), -120000, delta=0.01
        )

    def test_missing_or_unconfirmed_first_half(self):
        second = self._slip("2026-04-16", "2026-04-30")
        with self.assertRaises(UserError):
            second._l10n_co_monthly_values()
        self._slip("2026-04-01", "2026-04-15", done=False)
        with self.assertRaises(UserError):
            second._l10n_co_monthly_values()

    def test_contract_ending_mid_month(self):
        self.contract.date_end = "2026-05-10"
        slip = self._slip("2026-05-01", "2026-05-15")
        self.assertTrue(slip._l10n_co_is_month_closing())
        month = slip._l10n_co_monthly_values()
        self.assertEqual(month["worked_days"], 10)
        self.assertEqual(self._total(month["lines"], "BASIC"), 1000000)
