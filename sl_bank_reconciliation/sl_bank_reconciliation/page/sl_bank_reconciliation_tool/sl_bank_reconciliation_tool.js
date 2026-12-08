frappe.pages["sl-bank-reconciliation-tool"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("SL Bank Reconciliation"),
		single_column: true,
	});

	wrapper.sl_app = new SLBankReconciliationApp(page);
};

frappe.pages["sl-bank-reconciliation-tool"].on_page_show = function (wrapper) {
	wrapper.sl_app?.apply_route_options();
};

class SLBankReconciliationApp {
	constructor(page) {
		this.page = page;
		this.last_run = null;
		this.exceptions = [];
		this.active_tab = "exceptions";

		this.setup_actions();
		this.render_layout();
		this.setup_controls();
		this.load_supported_formats();
		this.apply_route_options();
		this.refresh_exceptions();
	}

	apply_route_options() {
		const opts = frappe.route_options;
		if (!opts) return;
		frappe.route_options = null;

		const set_company = opts.company
			? Promise.resolve(this.field_group.set_value("company", opts.company))
			: Promise.resolve();
		set_company.then(() => {
			if (opts.bank_account) {
				this.field_group.set_value("bank_account", opts.bank_account);
			}
			if (opts.bank_name) {
				this.field_group.set_value("bank_name", opts.bank_name);
			}
			this.refresh_exceptions();
		});
	}

	setup_actions() {
		this.page.set_primary_action(__("Parse & Match Statement"), () => this.run_statement_processing());
		this.page.set_secondary_action(__("Refresh Queue"), () => this.refresh_exceptions());
		this.page.add_inner_button(__("Bank Formats"), () =>
			frappe.set_route("List", "SL Bank Statement Format")
		);
		this.page.add_inner_button(__("ERPNext Bank Reconciliation"), () => {
			const values = this.field_group?.get_values?.() || {};
			frappe.route_options = {
				...(values.company ? { company: values.company } : {}),
				...(values.bank_account ? { bank_account: values.bank_account } : {}),
			};
			frappe.set_route("Form", "Bank Reconciliation Tool", "Bank Reconciliation Tool");
		});
	}

	render_layout() {
		this.$root = $(`
			<div class="sl-br-container">
				<div class="sl-br-card">
					<div class="sl-br-controls"></div>
				</div>
				<div class="sl-br-summary"></div>
				<div class="sl-br-card">
					<div class="sl-br-tabs">
						<button type="button" class="sl-br-tab active" data-tab="exceptions">${__("Exceptions Queue")}</button>
						<button type="button" class="sl-br-tab" data-tab="matched">${__("Matched Transactions (Last Run)")}</button>
					</div>
					<div class="sl-br-panel" data-panel="exceptions"></div>
					<div class="sl-br-panel hide" data-panel="matched"></div>
				</div>
			</div>
		`).appendTo(this.page.main);

		this.$root.on("click", ".sl-br-tab", (e) => {
			const tab = $(e.currentTarget).attr("data-tab");
			this.switch_tab(tab);
		});
	}

	switch_tab(tab) {
		this.active_tab = tab;
		this.$root.find(".sl-br-tab").removeClass("active");
		this.$root.find(`.sl-br-tab[data-tab="${tab}"]`).addClass("active");
		this.$root.find(".sl-br-panel").addClass("hide");
		this.$root.find(`.sl-br-panel[data-panel="${tab}"]`).removeClass("hide");
	}

	setup_controls() {
		const me = this;
		this.field_group = new frappe.ui.FieldGroup({
			fields: [
				{
					fieldname: "company",
					fieldtype: "Link",
					label: __("Company"),
					options: "Company",
					default: frappe.defaults.get_default("company"),
					reqd: 1,
					onchange() {
						me.field_group.set_value("bank_account", "");
						me.refresh_exceptions();
					},
				},
				{
					fieldname: "bank_account",
					fieldtype: "Link",
					label: __("Bank Account"),
					options: "Bank Account",
					reqd: 1,
					get_query() {
						const company = me.field_group.get_value("company");
						if (!company) {
							return { filters: { name: ["=", ""] } };
						}
						return { filters: { company, is_company_account: 1 } };
					},
					onchange() {
						me.refresh_exceptions();
					},
				},
				{
					fieldname: "bank_name",
					fieldtype: "Select",
					label: __("Sri Lankan Bank Format"),
					options: "Auto Detect",
					default: "Auto Detect",
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "statement_file",
					fieldtype: "Attach",
					label: __("Statement File (CSV or PDF)"),
					options: {
						restrictions: {
							allowed_file_types: [".csv", ".CSV", ".pdf", ".PDF"],
						},
					},
				},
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
					fieldname: "queue_status",
					fieldtype: "Select",
					label: __("Queue Status Filter"),
					options: "Pending\nResolved\nIgnored\nAll",
					default: "Pending",
					onchange() {
						me.refresh_exceptions();
					},
				},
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
			body: this.$root.find(".sl-br-controls"),
		});
		this.field_group.make();
	}

	load_supported_formats() {
		frappe.call({
			method: "sl_bank_reconciliation.api.get_supported_formats",
			callback: (r) => {
				const names = (r.message || []).map((f) => f.bank_name).filter(Boolean);
				const options = ["Auto Detect", ...names].join("\n");
				const field = this.field_group.get_field("bank_name");
				if (field) {
					field.df.options = options;
					field.refresh();
				}
			},
		});
	}

	run_statement_processing() {
		const values = this.field_group.get_values();
		if (!values) return;
		if (!values.statement_file) {
			frappe.msgprint(__("Please attach a CSV or PDF bank statement file first."));
			return;
		}

		frappe.call({
			method: "sl_bank_reconciliation.api.process_statement_file",
			freeze: true,
			freeze_message: __("Parsing statement and running rule + RapidFuzz matching..."),
			args: {
				company: values.company,
				bank_account: values.bank_account,
				file_url: values.statement_file,
				bank_name: values.bank_name,
				date_tolerance_days: values.date_tolerance_days,
				fuzzy_threshold: values.fuzzy_threshold,
				create_bank_transactions: values.create_bank_transactions,
				auto_reconcile: values.auto_reconcile,
			},
			callback: (r) => {
				this.last_run = r.message;
				this.render_matched_panel();
				this.refresh_exceptions();
				frappe.show_alert({
					message: __("Parsed {0} lines: {1} matched, {2} queued for review.", [
						r.message.total_transactions,
						r.message.reconciled_count,
						r.message.exceptions_count,
					]),
					indicator: r.message.exceptions_count ? "orange" : "green",
				});
			},
		});
	}

	refresh_exceptions() {
		const company = this.field_group?.get_value("company") || "";
		const bank_account = this.field_group?.get_value("bank_account") || "";
		const status = this.field_group?.get_value("queue_status") || "Pending";

		frappe.call({
			method: "sl_bank_reconciliation.api.get_exceptions_queue",
			args: { company, bank_account, status },
			callback: (r) => {
				this.exceptions = r.message || [];
				this.render_summary();
				this.render_exceptions_panel();
			},
		});
	}

	render_summary() {
		const parsed = this.last_run ? this.last_run.total_transactions : 0;
		const matched = this.last_run ? this.last_run.reconciled_count : 0;
		const pending = this.exceptions.filter((e) => e.status === "Pending").length;
		const resolved = this.exceptions.filter((e) => e.status !== "Pending").length;

		const cards = [
			{ label: __("Last Run Parsed"), value: parsed, datatype: "Int" },
			{ label: __("Auto-Matched (Last Run)"), value: matched, datatype: "Int" },
			{ label: __("Exceptions Shown (Pending)"), value: pending, datatype: "Int" },
			{ label: __("Resolved / Ignored Shown"), value: resolved, datatype: "Int" },
		];

		const $summary = $('<div class="report-summary" style="margin: 0 0 16px 0;"></div>');
		cards.forEach((c) => $summary.append(frappe.utils.build_summary_item(c)));
		this.$root.find(".sl-br-summary").empty().append($summary);
	}

	render_matched_panel() {
		const $panel = this.$root.find('[data-panel="matched"]');
		const items = this.last_run?.reconciled_transactions || [];
		if (!items.length) {
			$panel.html(`<div class="sl-br-empty">${__("Upload and parse a statement to view auto-matched lines.")}</div>`);
			return;
		}

		const esc = (v) => frappe.utils.escape_html(String(v ?? ""));
		const rows = items
			.map((item) => {
				const tx = item.transaction || {};
				const v = item.matched_voucher || {};
				const b = item.score_breakdown || {};
				const amt = tx.deposit > 0 ? `+${format_currency(tx.deposit)}` : `-${format_currency(tx.withdrawal)}`;
				const voucher_link = v.voucher_type && v.voucher_no ? frappe.utils.get_form_link(v.voucher_type, v.voucher_no, true) : "";
				const bt_link = item.bank_transaction ? frappe.utils.get_form_link("Bank Transaction", item.bank_transaction, true) : "-";
				return `<tr>
					<td>${esc(tx.date)}</td>
					<td>${esc(tx.description)}</td>
					<td>${amt}</td>
					<td>${voucher_link} (${esc(v.party_name || "")})</td>
					<td>${bt_link}</td>
					<td>
						<span class="indicator-pill green">${esc(Number(item.confidence_score || 0).toFixed(1))}%</span>
						<div class="text-muted small">Amt ${esc(b.amount_score)} | Ref ${esc(b.reference_score)} | Date ${esc(b.date_score)} | Fuzzy ${esc(b.fuzzy_name_score)}</div>
					</td>
				</tr>`;
			})
			.join("");

		$panel.html(`
			<div class="sl-br-table-wrap">
				<table class="table table-bordered">
					<thead>
						<tr>
							<th>${__("Date")}</th>
							<th>${__("Bank Description")}</th>
							<th>${__("Amount")}</th>
							<th>${__("Matched Voucher")}</th>
							<th>${__("Bank Transaction")}</th>
							<th>${__("Rule + RapidFuzz Score")}</th>
						</tr>
					</thead>
					<tbody>${rows}</tbody>
				</table>
			</div>
		`);
	}

	render_exceptions_panel() {
		const $panel = this.$root.find('[data-panel="exceptions"]');
		if (!this.exceptions.length) {
			$panel.html(`<div class="sl-br-empty">${__("No exceptions match the current filters.")}</div>`);
			return;
		}

		const esc = (v) => frappe.utils.escape_html(String(v ?? ""));
		const status_color = { Pending: "orange", Resolved: "green", Ignored: "gray" };

		const rows = this.exceptions
			.map((exc) => {
				const amt = exc.deposit > 0 ? `+${format_currency(exc.deposit)}` : `-${format_currency(exc.withdrawal || exc.amount)}`;
				const exc_link = frappe.utils.get_form_link("SL Bank Reconciliation Exception", exc.name, true);
				const bt_link = exc.bank_transaction ? frappe.utils.get_form_link("Bank Transaction", exc.bank_transaction, true) : "-";
				const resolved_link =
					exc.resolved_voucher_type && exc.resolved_voucher
						? frappe.utils.get_form_link(exc.resolved_voucher_type, exc.resolved_voucher, true)
						: "-";

				const actions =
					exc.status === "Pending"
						? `<div class="sl-br-actions">
								<button class="btn btn-xs btn-primary sl-act-match" data-name="${esc(exc.name)}">${__("Match")}</button>
								<button class="btn btn-xs btn-default sl-act-create" data-name="${esc(exc.name)}">${__("Create Voucher")}</button>
								<button class="btn btn-xs btn-default sl-act-ignore" data-name="${esc(exc.name)}">${__("Ignore")}</button>
							</div>`
						: resolved_link;

				return `<tr>
					<td>${exc_link}<div class="text-muted small">${esc(exc.transaction_date)}</div></td>
					<td>${esc(exc.description)}<div class="text-muted small">${esc(exc.reference_number || "")}</div></td>
					<td>${amt}</td>
					<td><span class="indicator-pill ${status_color[exc.status] || "gray"}">${esc(exc.status)}</span></td>
					<td>${esc(exc.category)}<div class="text-muted small">${esc(exc.reason)}</div></td>
					<td>${bt_link}</td>
					<td>${actions}</td>
				</tr>`;
			})
			.join("");

		$panel.html(`
			<div class="sl-br-table-wrap">
				<table class="table table-bordered">
					<thead>
						<tr>
							<th>${__("Exception / Date")}</th>
							<th>${__("Description & Ref")}</th>
							<th>${__("Amount")}</th>
							<th>${__("Status")}</th>
							<th>${__("Category & Reason")}</th>
							<th>${__("Bank Transaction")}</th>
							<th>${__("Actions / Resolution")}</th>
						</tr>
					</thead>
					<tbody>${rows}</tbody>
				</table>
			</div>
		`);

		$panel.find(".sl-act-match").on("click", (e) => this.open_match_dialog($(e.currentTarget).attr("data-name")));
		$panel.find(".sl-act-create").on("click", (e) => this.open_create_voucher_dialog($(e.currentTarget).attr("data-name")));
		$panel.find(".sl-act-ignore").on("click", (e) => this.prompt_ignore($(e.currentTarget).attr("data-name")));
	}

	open_match_dialog(exception_name) {
		const exc = this.exceptions.find((row) => row.name === exception_name);
		if (!exc) return;

		frappe.call({
			method: "sl_bank_reconciliation.api.get_candidate_vouchers",
			args: { exception_name },
			callback: (r) => {
				const candidates = r.message && r.message.length ? r.message : exc.suggested_candidates || [];
				const esc = (v) => frappe.utils.escape_html(String(v ?? ""));
				const suggestions_html = candidates.length
					? candidates
							.slice(0, 5)
							.map((item) => {
								const c = item.candidate || item;
								return `<button type="button" class="btn btn-xs btn-default sl-br-candidate-btn"
									data-vtype="${esc(c.voucher_type)}" data-vno="${esc(c.voucher_no)}">
									${esc(c.voucher_type)} ${esc(c.voucher_no)} - ${esc(c.party_name || "")} (${esc(Number(item.score || 0).toFixed(0))}%)
								</button>`;
							})
							.join("")
					: `<span class="text-muted">${__("No close rule candidates found. Choose a voucher manually below.")}</span>`;

				const dialog = new frappe.ui.Dialog({
					title: __("Match Exception {0}", [exception_name]),
					fields: [
						{ fieldname: "suggestions", fieldtype: "HTML", options: `<div class="mb-3"><strong>${__("Suggested Rule Matches:")}</strong><br>${suggestions_html}</div>` },
						{
							fieldname: "voucher_type",
							fieldtype: "Select",
							label: __("Voucher Type"),
							options: "Payment Entry\nJournal Entry\nSales Invoice\nPurchase Invoice",
							default: "Payment Entry",
							reqd: 1,
						},
						{
							fieldname: "voucher_no",
							fieldtype: "Dynamic Link",
							label: __("Voucher"),
							options: "voucher_type",
							reqd: 1,
							get_query: () => ({ filters: { company: exc.company, docstatus: 1 } }),
						},
						{ fieldname: "notes", fieldtype: "Small Text", label: __("Resolution Notes") },
					],
					primary_action_label: __("Match & Resolve"),
					primary_action: (values) => {
						frappe.call({
							method: "sl_bank_reconciliation.api.resolve_exception",
							args: {
								exception_name,
								voucher_type: values.voucher_type,
								voucher_no: values.voucher_no,
								notes: values.notes,
							},
							callback: () => {
								dialog.hide();
								this.refresh_exceptions();
							},
						});
					},
				});

				dialog.$wrapper.on("click", ".sl-br-candidate-btn", (ev) => {
					const $btn = $(ev.currentTarget);
					dialog.set_value("voucher_type", $btn.attr("data-vtype"));
					dialog.set_value("voucher_no", $btn.attr("data-vno"));
				});
				dialog.show();
			},
		});
	}

	open_create_voucher_dialog(exception_name) {
		const exc = this.exceptions.find((row) => row.name === exception_name);
		if (!exc) return;

		const is_bank_charge = exc.category === "BANK_CHARGE_OR_TAX";
		const dialog = new frappe.ui.Dialog({
			title: __("Create & Reconcile Voucher for {0}", [exception_name]),
			fields: [
				{
					fieldname: "voucher_type",
					fieldtype: "Select",
					label: __("Voucher Type"),
					options: "Payment Entry\nJournal Entry",
					default: is_bank_charge ? "Journal Entry" : "Payment Entry",
					reqd: 1,
				},
				{
					fieldname: "party_type",
					fieldtype: "Select",
					label: __("Party Type"),
					options: "\nCustomer\nSupplier\nEmployee",
					default: exc.deposit > 0 ? "Customer" : "Supplier",
					depends_on: "eval:doc.voucher_type=='Payment Entry'",
				},
				{
					fieldname: "party",
					fieldtype: "Dynamic Link",
					label: __("Party"),
					options: "party_type",
					depends_on: "eval:doc.voucher_type=='Payment Entry'",
				},
				{
					fieldname: "second_account",
					fieldtype: "Link",
					label: __("Counterpart Account (e.g. Bank Charges)"),
					options: "Account",
					depends_on: "eval:doc.voucher_type=='Journal Entry'",
					get_query: () => ({ filters: { company: exc.company, is_group: 0 } }),
				},
				{
					fieldname: "reference_number",
					fieldtype: "Data",
					label: __("Reference Number"),
					default: exc.reference_number || "",
				},
			],
			primary_action_label: __("Create & Reconcile"),
			primary_action: (values) => {
				if (values.voucher_type === "Payment Entry" && (!values.party_type || !values.party)) {
					frappe.msgprint(__("Please select both Party Type and Party for a Payment Entry."));
					return;
				}
				if (values.voucher_type === "Journal Entry" && !values.second_account) {
					frappe.msgprint(__("Please select a Counterpart Account for a Journal Entry."));
					return;
				}
				frappe.call({
					method: "sl_bank_reconciliation.api.create_voucher_for_exception",
					args: {
						exception_name,
						voucher_type: values.voucher_type,
						party_type: values.party_type,
						party: values.party,
						second_account: values.second_account,
						reference_number: values.reference_number,
					},
					callback: () => {
						dialog.hide();
						this.refresh_exceptions();
					},
				});
			},
		});
		dialog.show();
	}

	prompt_ignore(exception_name) {
		frappe.prompt(
			{ fieldname: "notes", fieldtype: "Small Text", label: __("Reason for Ignoring"), reqd: 1 },
			(values) => {
				frappe.call({
					method: "sl_bank_reconciliation.api.ignore_exception",
					args: { exception_name, notes: values.notes },
					callback: () => this.refresh_exceptions(),
				});
			},
			__("Ignore Exception")
		);
	}
}
