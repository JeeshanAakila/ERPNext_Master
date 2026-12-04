import sys
import types
import unittest
from unittest.mock import MagicMock, patch

try:
	import frappe as _real_frappe  # noqa: F401
	HAS_REAL_FRAPPE = True
except ImportError:
	HAS_REAL_FRAPPE = False


def _install_local_stubs():
	"""Install lightweight in-memory Frappe and RapidFuzz stubs when running outside a bench."""
	docs_db = {"Bank Transaction": {}, "SL Bank Reconciliation Exception": {}, "SL Bank Statement Format": {}}
	counters = {"BT": 0, "EXC": 0}

	class ValidationError(Exception):
		pass

	frappe = types.ModuleType("frappe")
	frappe._ = lambda s: s
	frappe.ValidationError = ValidationError
	frappe.session = types.SimpleNamespace(user="accounts@example.com")
	frappe.throw = lambda msg, title=None: (_ for _ in ()).throw(ValidationError(msg))
	frappe.whitelist = lambda *a, **kw: (lambda fn: fn)
	frappe.has_permission = MagicMock(return_value=True)

	def db_exists(dt, name=None):
		if dt == "DocType":
			return True
		return name in docs_db.get(dt, {})

	def db_get_value(dt, filters, field):
		if dt == "Bank Account" and field == "account":
			return "ComBank GL - H"
		if dt == "Account" and field == "account_currency":
			return "LKR"
		if dt == "Company" and field == "default_currency":
			return "LKR"
		if dt in docs_db and isinstance(filters, dict):
			for name, d in docs_db[dt].items():
				if all(d.get(k) == v for k, v in filters.items() if not isinstance(v, list)):
					return name
		return None

	frappe.db = types.SimpleNamespace(exists=db_exists, get_value=db_get_value)

	class FakeDoc(dict):
		def __getattr__(self, k):
			try:
				return self[k]
			except KeyError:
				raise AttributeError(k)

		def __setattr__(self, k, v):
			self[k] = v

		def check_permission(self, *a):
			return True

		def as_dict(self):
			return dict(self)

		def db_set(self, k, v):
			self[k] = v

		def add_payment_entries(self, entries):
			self.setdefault("payment_entries", []).extend(entries)
			self["unallocated_amount"] = 0.0
			self["status"] = "Reconciled"

		def insert(self, ignore_permissions=False):
			dt = self["doctype"]
			if dt == "SL Bank Statement Format":
				self["name"] = self["bank_name"]
			elif dt == "Bank Transaction":
				counters["BT"] += 1
				self["name"] = f"ACC-BTN-{counters['BT']:04d}"
				self["docstatus"] = 1
				self["unallocated_amount"] = float(self.get("deposit") or self.get("withdrawal") or 0)
			elif dt == "SL Bank Reconciliation Exception":
				counters["EXC"] += 1
				self["name"] = f"SL-EXC-2026-{counters['EXC']:05d}"
			docs_db.setdefault(dt, {})[self["name"]] = self
			return self

		def submit(self):
			self["docstatus"] = 1
			return self

		def save(self):
			docs_db.setdefault(self["doctype"], {})[self["name"]] = self
			return self

	frappe.get_doc = lambda a, b=None: FakeDoc(a) if isinstance(a, dict) else docs_db[a][b]
	frappe.get_all = lambda dt, **kw: list(docs_db.get(dt, {}).values())
	frappe.get_list = lambda dt, **kw: [
		d
		for d in docs_db.get(dt, {}).values()
		if all(d.get(k) == v for k, v in (kw.get("filters") or {}).items())
	]

	utils_mod = types.ModuleType("frappe.utils")
	utils_mod.cint = lambda v: int(v or 0)
	utils_mod.flt = lambda v, p=None: float(v or 0.0)
	utils_mod.now_datetime = lambda: "2026-12-03 10:15:00"

	fm_mod = types.ModuleType("frappe.utils.file_manager")
	fm_mod.get_file = lambda url: (
		None,
		b"Txn Date,Particulars,Cheque No,Debit,Credit\n"
		b"10/05/2026,DEP TRF - PERERA AND SONS PVT LTD,,0.00,45000.00\n"
		b"14/05/2026,BANK CHARGES - SMS ALERT FEE,,250.00,0.00\n",
	)

	rapidfuzz_mod = types.ModuleType("rapidfuzz")
	rapidfuzz_mod.fuzz = types.SimpleNamespace(
		token_sort_ratio=lambda a, b: 92.0 if "perera" in a and "perera" in b else 15.0,
		partial_ratio=lambda a, b: 92.0 if "perera" in a and "perera" in b else 15.0,
		WRatio=lambda a, b: 92.0 if "perera" in a and "perera" in b else 15.0,
	)

	sys.modules.update(
		{
			"frappe": frappe,
			"frappe.utils": utils_mod,
			"frappe.utils.file_manager": fm_mod,
			"frappe.model": types.ModuleType("frappe.model"),
			"frappe.model.document": types.SimpleNamespace(Document=type("Document", (), {})),
			"rapidfuzz": rapidfuzz_mod,
			"erpnext": types.ModuleType("erpnext"),
			"erpnext.accounts": types.ModuleType("erpnext.accounts"),
			"erpnext.accounts.doctype": types.ModuleType("erpnext.accounts.doctype"),
			"erpnext.accounts.doctype.bank_transaction": types.ModuleType(
				"erpnext.accounts.doctype.bank_transaction"
			),
			"erpnext.accounts.doctype.bank_transaction.bank_transaction": types.SimpleNamespace(
				get_doctypes_for_bank_reconciliation=lambda: [
					"Payment Entry",
					"Journal Entry",
					"Sales Invoice",
				]
			),
			"erpnext.accounts.doctype.bank_reconciliation_tool": types.ModuleType(
				"erpnext.accounts.doctype.bank_reconciliation_tool"
			),
			"erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool": types.SimpleNamespace(
				create_payment_entry_bts=MagicMock(),
				create_journal_entry_bts=MagicMock(),
			),
		}
	)
	return docs_db


if not HAS_REAL_FRAPPE:
	_DOCS_DB = _install_local_stubs()
else:
	_DOCS_DB = None

import sl_bank_reconciliation.api as sl_api
import sl_bank_reconciliation.install as sl_install


class TestSLBankReconciliationPlugin(unittest.TestCase):
	def test_default_formats_seed_and_preserve_custom_edits(self):
		if HAS_REAL_FRAPPE:
			import frappe

			sl_install.after_install()
			self.assertTrue(frappe.db.exists("SL Bank Statement Format", "Commercial Bank"))
			self.assertTrue(frappe.db.exists("SL Bank Statement Format", "Hatton National Bank"))
			return

		sl_install.after_install()
		self.assertEqual(len(_DOCS_DB["SL Bank Statement Format"]), 5)
		_DOCS_DB["SL Bank Statement Format"]["Commercial Bank"]["date_column"] = "Custom Date"
		sl_install.after_migrate()
		self.assertEqual(_DOCS_DB["SL Bank Statement Format"]["Commercial Bank"]["date_column"], "Custom Date")

	def test_supported_formats_returns_presets(self):
		if HAS_REAL_FRAPPE:
			formats = sl_api.get_supported_formats()
			names = {f["bank_name"] for f in formats}
			self.assertIn("Commercial Bank", names)
			return

		sl_install.after_install()
		names = {f["bank_name"] for f in sl_api.get_supported_formats()}
		self.assertIn("Commercial Bank", names)
		self.assertIn("Generic", names)

	def test_process_statement_and_resolve_exception(self):
		if HAS_REAL_FRAPPE:
			# Verify parser + matcher + queue pipeline with mocked ERPNext candidate vouchers
			sample_csv = (
				"Txn Date,Particulars,Cheque No,Debit,Credit\n"
				"10/05/2026,DEP TRF - PERERA AND SONS PVT LTD,,0.00,45000.00\n"
				"14/05/2026,BANK CHARGES - SMS ALERT FEE,,250.00,0.00\n"
			)
			pipeline = sl_api.SriLankaBankReconciliation(bank_name="Commercial Bank")
			res = pipeline.process_statement(
				sample_csv,
				file_type="csv",
				candidates=[
					{
						"voucher_type": "Payment Entry",
						"voucher_no": "ACC-PAY-TEST",
						"party_name": "Perera & Sons (Private) Limited",
						"party_type": "Customer",
						"payment_type": "Receive",
						"posting_date": "2026-05-09",
						"amount": 45000.0,
						"reference_no": "",
					}
				],
			)
			self.assertEqual(res["total_transactions"], 2)
			self.assertEqual(res["reconciled_count"], 1)
			self.assertEqual(res["exceptions_count"], 1)
			return

		sl_install.after_install()
		with patch.object(
			sl_api.SriLankaBankReconciliation,
			"fetch_erpnext_vouchers",
			return_value=[
				{
					"voucher_type": "Payment Entry",
					"voucher_no": "ACC-PAY-001",
					"party_name": "Perera & Sons (Private) Limited",
					"party_type": "Customer",
					"payment_type": "Receive",
					"posting_date": "2026-05-09",
					"amount": 45000.0,
					"reference_no": "",
				}
			],
		):
			res = sl_api.process_statement_file(
				company="Hashnate",
				bank_account="ComBank - H",
				file_url="/private/files/combank.csv",
			)
			self.assertEqual(res["total_transactions"], 2)
			self.assertEqual(res["reconciled_count"], 1)
			self.assertEqual(res["exceptions_count"], 1)
			self.assertEqual(res["created_bank_transactions"], 2)

			exc_name = res["exceptions"][0]["name"]
			resolved = sl_api.resolve_exception(exc_name, "Journal Entry", "ACC-JV-001", notes="Bank fee")
			self.assertEqual(resolved["exception"]["status"], "Resolved")
			self.assertTrue(resolved["reconciled_bank_transaction"])

	def test_dry_run_without_bank_transactions_keeps_matches(self):
		if HAS_REAL_FRAPPE:
			return
		sl_install.after_install()
		with patch.object(
			sl_api.SriLankaBankReconciliation,
			"fetch_erpnext_vouchers",
			return_value=[
				{
					"voucher_type": "Payment Entry",
					"voucher_no": "ACC-PAY-DRY-001",
					"party_name": "Perera & Sons (Private) Limited",
					"party_type": "Customer",
					"payment_type": "Receive",
					"posting_date": "2026-05-09",
					"amount": 45000.0,
					"reference_no": "",
				}
			],
		):
			res = sl_api.process_statement_file(
				company="Hashnate",
				bank_account="ComBank - H",
				file_url="/private/files/combank.csv",
				create_bank_transactions=0,
				auto_reconcile=1,
			)
			self.assertEqual(res["created_bank_transactions"], 0)
			self.assertEqual(res["reconciled_count"], 1)
			self.assertEqual(res["exceptions_count"], 1)

	def test_create_voucher_for_exception_requires_required_fields(self):
		if HAS_REAL_FRAPPE:
			return
		import frappe

		with self.assertRaises(frappe.ValidationError):
			sl_api.create_voucher_for_exception("SL-EXC-2026-00001", "Journal Entry")
		with self.assertRaises(frappe.ValidationError):
			sl_api.create_voucher_for_exception("SL-EXC-2026-00001", "Payment Entry", party_type="Customer")

	def test_pdf_falls_back_to_text_lines_when_tables_are_non_transactional(self):
		from sl_bank_reconciliation.bank_reconciliation.parser import BankStatementParser

		fake_page = MagicMock()
		fake_page.extract_tables.return_value = [[["Account Summary", "Value"], ["Account No", "123456"]]]
		fake_page.extract_text.return_value = (
			"Commercial Bank of Ceylon\n"
			"2026-05-12  CHQ 839201  PAYMENT TO ABC TRADERS  15,000.00  DR  120,400.00"
		)
		fake_pdf = MagicMock()
		fake_pdf.__enter__.return_value = types.SimpleNamespace(pages=[fake_page])
		fake_pdf.__exit__.return_value = False

		fake_pdfplumber = types.SimpleNamespace(open=MagicMock(return_value=fake_pdf))
		with patch.dict(sys.modules, {"pdfplumber": fake_pdfplumber}):
			parser = BankStatementParser()
			txs = parser.parse(b"%PDF-1.4 fake", file_type="pdf")
			self.assertEqual(len(txs), 1)
			self.assertEqual(txs[0]["withdrawal"], 15000.0)
			self.assertEqual(txs[0]["reference_number"], "839201")


if __name__ == "__main__":
	unittest.main(verbosity=2)
