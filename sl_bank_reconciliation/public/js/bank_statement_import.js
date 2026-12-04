frappe.ui.form.on("Bank Statement Import", {
	refresh(frm) {
		frm.add_custom_button(__("Import SL PDF / CSV (Plugin)"), () => {
			const file_url = (frm.doc.import_file || "").toLowerCase();
			const is_pdf_or_csv = file_url.endsWith(".pdf") || file_url.endsWith(".csv");
			sl_bank_reconciliation.open_statement_upload_dialog({
				company: frm.doc.company,
				bank_account: frm.doc.bank_account,
				file_url: is_pdf_or_csv ? frm.doc.import_file : "",
				on_success() {
					frappe.set_route("Form", "Bank Reconciliation Tool", "Bank Reconciliation Tool");
				},
			});
		});
	},
});
