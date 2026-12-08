import frappe

DEFAULT_BANK_FORMATS = [
	{
		"bank_name": "Commercial Bank",
		"is_active": 1,
		"header_keywords": "commercial bank, combank",
		"date_column": "Txn Date, Date",
		"description_column": "Particulars, Description",
		"reference_column": "Cheque No, Ref No",
		"debit_column": "Debit, Withdrawal",
		"credit_column": "Credit, Deposit",
		"amount_column": "Amount",
		"balance_column": "Balance",
		"date_formats": "%d/%m/%Y, %d-%m-%Y, %Y-%m-%d",
	},
	{
		"bank_name": "Sampath Bank",
		"is_active": 1,
		"header_keywords": "sampath",
		"date_column": "Transaction Date, Txn Date, Date",
		"description_column": "Description, Particulars, Narration",
		"reference_column": "Cheque No, Chq No, Reference",
		"debit_column": "Debit, Debit Amount, Withdrawal",
		"credit_column": "Credit, Credit Amount, Deposit",
		"amount_column": "Amount",
		"balance_column": "Balance",
		"date_formats": "%d/%m/%Y, %d-%m-%Y, %Y-%m-%d",
	},
	{
		"bank_name": "Hatton National Bank",
		"is_active": 1,
		"header_keywords": "hatton national bank, hnb",
		"date_column": "Txn Date, Value Date, Date",
		"description_column": "Particulars, Description, Details",
		"reference_column": "Ref No, Cheque No, Trans Ref",
		"debit_column": "Debit, Withdrawal",
		"credit_column": "Credit, Deposit",
		"amount_column": "Amount",
		"balance_column": "Balance",
		"date_formats": "%d-%m-%Y, %d/%m/%Y, %Y-%m-%d",
	},
	{
		"bank_name": "Bank of Ceylon",
		"is_active": 1,
		"header_keywords": "bank of ceylon, boc",
		"date_column": "Post Date, Txn Date, Date",
		"description_column": "Narration, Particulars, Description",
		"reference_column": "Reference, Cheque No, Txn ID",
		"debit_column": "Debit, DR, Payments",
		"credit_column": "Credit, CR, Receipts",
		"amount_column": "Amount",
		"balance_column": "Balance, Account Balance",
		"date_formats": "%d/%m/%Y, %d-%m-%Y, %Y-%m-%d",
	},
	{
		"bank_name": "Generic",
		"is_active": 1,
		"header_keywords": "",
		"date_column": "Date, Txn Date, Transaction Date",
		"description_column": "Description, Particulars, Narration, Remarks",
		"reference_column": "Reference Number, Reference, Ref No, Cheque No",
		"debit_column": "Withdrawal, Debit, DR",
		"credit_column": "Deposit, Credit, CR",
		"amount_column": "Amount, Txn Amount",
		"balance_column": "Balance",
		"date_formats": "%d/%m/%Y, %d-%m-%Y, %Y-%m-%d, %d-%b-%Y",
	},
]


def after_install():
	"""Seed default Sri Lankan bank statement format presets without overwriting existing config."""
	seed_default_bank_formats()


def after_migrate():
	"""Ensure default format presets and page links stay synced after migrations."""
	if frappe.db.exists("Page", "sl-bank-reconciliation"):
		frappe.delete_doc("Page", "sl-bank-reconciliation", ignore_permissions=True)
	if frappe.db.exists("Workspace", "SL Bank Reconciliation"):
		ws = frappe.get_doc("Workspace", "SL Bank Reconciliation")
		changed = False
		for sc in ws.shortcuts or []:
			if sc.type == "Page" and sc.link_to == "sl-bank-reconciliation":
				sc.link_to = "sl-bank-reconciliation-tool"
				changed = True
		if changed:
			ws.save(ignore_permissions=True)
	seed_default_bank_formats()


def seed_default_bank_formats():
	"""Insert missing default SL Bank Statement Format presets safely."""
	if not frappe.db.exists("DocType", "SL Bank Statement Format"):
		return

	for fmt in DEFAULT_BANK_FORMATS:
		if not frappe.db.exists("SL Bank Statement Format", fmt["bank_name"]):
			doc = frappe.get_doc({"doctype": "SL Bank Statement Format", **fmt})
			doc.insert(ignore_permissions=True)
