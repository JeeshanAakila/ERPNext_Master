frappe.ui.form.on("Bank Reconciliation Tool", {
	refresh(frm) {
		frm.add_custom_button(
			__("Upload SL Statement (PDF / CSV)"),
			() => {
				sl_bank_reconciliation.open_statement_upload_dialog({
					company: frm.doc.company,
					bank_account: frm.doc.bank_account,
					on_success(_data, values) {
						if (!frm.doc.company && values.company) {
							frm.set_value("company", values.company);
						}
						if (!frm.doc.bank_account && values.bank_account) {
							frm.set_value("bank_account", values.bank_account);
						}
						if (frm.doc.company && frm.doc.bank_account) {
							frm.trigger("make_reconciliation_tool");
						}
					},
				});
			},
			__("SL Bank Reconciliation")
		);

		frm.add_custom_button(
			__("Open SL Exceptions Queue"),
			() => {
				sl_bank_reconciliation.open_plugin_page({
					company: frm.doc.company,
					bank_account: frm.doc.bank_account,
				});
			},
			__("SL Bank Reconciliation")
		);
	},
});
