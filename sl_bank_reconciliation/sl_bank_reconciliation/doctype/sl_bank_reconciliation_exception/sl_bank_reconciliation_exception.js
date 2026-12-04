frappe.ui.form.on("SL Bank Reconciliation Exception", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.status !== "Pending") {
			return;
		}
		frm.add_custom_button(__("Match & Resolve"), () => {
			const dialog = new frappe.ui.Dialog({
				title: __("Match Exception to Voucher"),
				fields: [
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
						get_query() {
							return { filters: { company: frm.doc.company, docstatus: 1 } };
						},
					},
					{
						fieldname: "notes",
						fieldtype: "Small Text",
						label: __("Resolution Notes"),
					},
				],
				primary_action_label: __("Resolve"),
				primary_action(values) {
					frappe.call({
						method: "sl_bank_reconciliation.api.resolve_exception",
						args: {
							exception_name: frm.doc.name,
							voucher_type: values.voucher_type,
							voucher_no: values.voucher_no,
							notes: values.notes,
						},
						callback() {
							dialog.hide();
							frm.reload_doc();
						},
					});
				},
			});
			dialog.show();
		});

		frm.add_custom_button(__("Ignore Line"), () => {
			frappe.prompt(
				{ fieldname: "notes", fieldtype: "Small Text", label: __("Ignore Reason"), reqd: 1 },
				(values) => {
					frappe.call({
						method: "sl_bank_reconciliation.api.ignore_exception",
						args: { exception_name: frm.doc.name, notes: values.notes },
						callback() {
							frm.reload_doc();
						},
					});
				},
				__("Ignore Exception")
			);
		});
	},
});
