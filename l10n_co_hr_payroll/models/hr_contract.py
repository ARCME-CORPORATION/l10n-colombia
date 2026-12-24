# Copyright 2026 Juan Arcos
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import api, fields, models


class HrContract(models.Model):
    _inherit = "hr.contract"

    schedule_pay = fields.Selection(
        default=lambda self: self.env.company.l10n_co_schedule_pay or "monthly"
    )
    l10n_co_auxiliary_transport = fields.Boolean(
        string="Derecho a auxilio de transporte",
        default=True,
        help="El auxilio de transporte se causa si el trabajador devenga hasta "
        "2 SMMLV. No constituye salario ni hace parte del IBC.",
    )
    l10n_co_arl_risk_class = fields.Selection(
        [
            ("I", "Clase I"),
            ("II", "Clase II"),
            ("III", "Clase III"),
            ("IV", "Clase IV"),
            ("V", "Clase V"),
        ],
        string="Clase de riesgo ARL",
        help="Clase de riesgo del trabajador para el aporte de riesgos "
        "laborales (ARL).",
    )
    l10n_co_arl_rate = fields.Float(
        string="% ARL",
        digits="Payroll Rate",
        compute="_compute_l10n_co_arl_rate",
        store=True,
        readonly=True,
        help="Tarifa de riesgos laborales (ARL) según la clase de riesgo: "
        "I=0,522%, II=1,044%, III=2,436%, IV=4,350%, V=6,960%.",
    )
    l10n_co_worker_type = fields.Selection(
        [
            ("01", "01 - Dependiente"),
            ("02", "02 - Servicio doméstico"),
            ("04", "04 - Madre comunitaria"),
            ("12", "12 - Aprendices del SENA en etapa lectiva"),
            ("18", "18 - Funcionarios públicos sin tope máximo de IBC"),
            ("19", "19 - Aprendices del SENA en etapa productiva"),
            ("21", "21 - Estudiantes de postgrado en salud"),
            ("22", "22 - Profesor de establecimiento particular"),
            ("23", "23 - Estudiantes aportes solo riesgos laborales"),
            (
                "30",
                "30 - Dependiente entidades o universidades públicas régimen especial",
            ),
            ("31", "31 - Cooperados o precooperativas de trabajo asociado"),
            ("47", "47 - Trabajador dependiente entidad beneficiaria SGP"),
            ("51", "51 - Trabajador de tiempo parcial"),
            ("56", "56 - Prepensionado con aporte voluntario a salud"),
            ("58", "58 - Estudiantes de prácticas laborales sector público"),
        ],
        string="Tipo de trabajador (PILA/DIAN)",
        default="01",
    )
    l10n_co_worker_subtype = fields.Selection(
        [
            ("00", "00 - No Aplica"),
            ("01", "01 - Dependiente pensionado por vejez activo"),
        ],
        string="Subtipo de trabajador (DIAN)",
        default="00",
    )
    l10n_co_contract_type = fields.Selection(
        [
            ("1", "1 - Término Fijo"),
            ("2", "2 - Término Indefinido"),
            ("3", "3 - Obra o Labor"),
            ("4", "4 - Aprendizaje"),
            ("5", "5 - Prácticas o Pasantías"),
        ],
        string="Tipo de contrato (DIAN)",
        default="2",
    )
    l10n_co_high_risk_pension = fields.Boolean(
        string="Pensión de alto riesgo",
        default=False,
    )
    l10n_co_integral_salary = fields.Boolean(
        string="Salario integral",
        default=False,
    )
    l10n_co_payment_method = fields.Selection(
        [
            ("10", "10 - Efectivo"),
            ("42", "42 - Consignación bancaria"),
            ("45", "45 - Transferencia crédito bancaria"),
            ("47", "47 - Transferencia débito bancaria"),
            ("20", "20 - Cheque"),
            ("48", "48 - Tarjeta crédito"),
            ("49", "49 - Tarjeta débito"),
            ("71", "71 - Bonos"),
            ("72", "72 - Vales"),
            ("1", "1 - Instrumento no definido"),
        ],
        string="Medio de pago nómina (DIAN)",
    )

    @api.depends("l10n_co_arl_risk_class")
    def _compute_l10n_co_arl_rate(self):
        arl_rates = {
            "I": 0.522,
            "II": 1.044,
            "III": 2.436,
            "IV": 4.350,
            "V": 6.960,
        }
        for contract in self:
            contract.l10n_co_arl_rate = arl_rates.get(
                contract.l10n_co_arl_risk_class
            ) or 0.0