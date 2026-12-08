frappe.provide("sl_bank_reconciliation");

sl_bank_reconciliation.open_plugin_page = function ({ company, bank_account, bank_name } = {}) {
	frappe.route_options = {
		...(company ? { company } : {}),
		...(bank_account ? { bank_account } : {}),
		...(bank_name ? { bank_name } : {}),
	};
	frappe.set_route("sl-bank-reconciliation-tool");
};

sl_bank_reconciliation.open_statement_upload_dialog = function ({
	company = "",
	bank_account = "",
	file_url = "",
	on_success = null,
} = {}) {
	frappe.call({
		method: "sl_bank_reconciliation.api.get_supported_formats",
		callback(res) {
			const names = (res.message || []).map((f) => f.bank_name).filter(Boolean);
			const bank_options = ["Auto Detect", ...names].join("\n");

			const dialog = new frappe.ui.Dialog({
				title: __("Upload Sri Lankan Bank Statement (PDF / CSV)"),
				fields: [
					{
						fieldname: "company",
						fieldtype: "Link",
						label: __("Company"),
						options: "Company",
						default: company || frappe.defaults.get_default("company"),
						reqd: 1,
						onchange() {
							dialog.set_value("bank_account", "");
						},
					},
					{
						fieldname: "bank_account",
						fieldtype: "Link",
						label: __("Bank Account"),
						options: "Bank Account",
						default: bank_account || "",
						reqd: 1,
						get_query() {
							const selected_company = dialog.get_value("company");
							if (!selected_company) {
								return { filters: { name: ["=", ""] } };
							}
							return { filters: { company: selected_company, is_company_account: 1 } };
						},
					},
					{
						fieldname: "bank_name",
						fieldtype: "Select",
						label: __("Sri Lankan Bank Format"),
						options: bank_options,
						default: "Auto Detect",
					},
					{
						fieldname: "statement_file",
						fieldtype: "Attach",
						label: __("Statement File (CSV or PDF)"),
						default: file_url || "",
						reqd: 1,
						options: {
							restrictions: {
								allowed_file_types: [".csv", ".CSV", ".pdf", ".PDF"],
							},
						},
					},
					{ fieldtype: "Section Break", label: __("Matching Settings") },
					{
						fieldname: "date_tolerance_days",
						fieldtype: "Int",
						label: __("Date Tolerance (Days)"),
						default: 7,
					},
					{
						fieldname: "fuzzy_threshold",
						fieldtype: "Float",
						label: __("RapidFuzz Name Threshold (%)"),
						default: 75,
					},
					{ fieldtype: "Column Break" },
					{
						fieldname: "create_bank_transactions",
						fieldtype: "Check",
						label: __("Create ERPNext Bank Transactions"),
						default: 1,
					},
					{
						fieldname: "auto_reconcile",
						fieldtype: "Check",
						label: __("Auto-Reconcile Matched Payment Entries"),
						default: 1,
					},
				],
				primary_action_label: __("Parse & Match Statement"),
				primary_action(values) {
					frappe.call({
						method: "sl_bank_reconciliation.api.process_statement_file",
						args: {
							company: values.company,
							bank_account: values.bank_account,
							file_url: values.statement_file,
							bank_name: values.bank_name,
							date_tolerance_days: values.date_tolerance_days,
							fuzzy_threshold: values.fuzzy_threshold,
							create_bank_transactions: values.create_bank_transactions ? 1 : 0,
							auto_reconcile: values.auto_reconcile ? 1 : 0,
						},
						freeze: true,
						freeze_message: __("Parsing Sri Lankan statement and matching ERPNext vouchers..."),
						callback(r) {
							const data = r.message || {};
							dialog.hide();

							const msg = __(
								"Processed {0} line(s): {1} Bank Transaction(s) created, {2} duplicate(s) skipped, {3} auto-reconciled, {4} queued in Exceptions.",
								[
									data.total_transactions || 0,
									data.created_bank_transactions || 0,
									data.skipped_duplicates || 0,
									data.reconciled_count || 0,
									data.exceptions_count || 0,
								]
							);
							frappe.msgprint({
								title: __("SL Bank Reconciliation Complete"),
								message: msg,
								indicator: data.exceptions_count ? "orange" : "green",
								...(data.exceptions_count
									? {
											primary_action_label: __("Review Exceptions Queue"),
											primary_action() {
												sl_bank_reconciliation.open_plugin_page({
													company: values.company,
													bank_account: values.bank_account,
													bank_name: values.bank_name,
												});
											},
									  }
									: {}),
							});

							if (typeof on_success === "function") {
								on_success(data, values);
							}
						},
					});
				},
			});
			dialog.show();
		},
	});
};
