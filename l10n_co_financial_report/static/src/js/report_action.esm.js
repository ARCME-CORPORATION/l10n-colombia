/** @odoo-module **/

// Copyright 2026 Juan Arcos
// License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import "@account_financial_report/js/report_action.esm";
import {ReportAction} from "@web/webclient/actions/reports/report_action";
import {patch} from "@web/core/utils/patch";

const STATEMENT_REPORTS = new Set([
    "l10n_co_financial_report.statement_bs",
    "l10n_co_financial_report.statement_pl",
    "l10n_co_financial_report.statement_equity",
]);

patch(ReportAction.prototype, {
    setup() {
        super.setup(...arguments);
        // Reuse OCA's Export button and preserve its existing reports.
        this.isAccountFinancialReport ||= STATEMENT_REPORTS.has(this.props.report_name);
    },

    _get_xlsx_name(name) {
        if (STATEMENT_REPORTS.has(name)) {
            return "l10n_co_financial_report.statement_xlsx";
        }
        return super._get_xlsx_name(...arguments);
    },
});
