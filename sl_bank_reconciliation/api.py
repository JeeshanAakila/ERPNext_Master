import json
import os

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from sl_bank_reconciliation.bank_reconciliation.matcher import BankReconciliationMatcher
from sl_bank_reconciliation.bank_reconciliation.parser import BankStatementParser
from sl_bank_reconciliation.bank_reconciliation.reconciliation import SriLankaBankReconciliation


def has_app_permission():
	"""Allow Desk access for users permitted to view SL Bank Reconciliation Exceptions or Bank Transactions."""
	return bool(
		frappe.has_permission("SL Bank Reconciliation Exception", "read")
		or frappe.has_permission("Bank Transaction", "read")
	)


@frappe.whitelist()
def get_supported_formats():
	"""Return active configurable Sri Lankan bank statement formats plus built-in presets."""
	formats = []
	if frappe.db.exists("DocType", "SL Bank Statement Format"):
		formats = frappe.get_list(
			"SL Bank Statement Format",
			filters={"is_active": 1},
			fields=[
				"bank_name",
				"header_keywords",
				"date_column",
				"description_column",
				"reference_column",
				"debit_column",
				"credit_column",
				"amount_column",
				"balance_column",
				"date_formats",
			],
			order_by="bank_name asc",
		)

	existing_names = {f["bank_name"] for f in formats}
	for bank_name in BankStatementParser.COMMON_BANKS:
		if bank_name not in existing_names:
			formats.append({"bank_name": bank_name})
	return formats


def _load_format_configs(bank_name: str | None) -> tuple[dict | None, list[dict]]:
	"""Fetch active SL Bank Statement Format configs for optional explicit or auto-detected banks."""
	if not frappe.db.exists("DocType", "SL Bank Statement Format"):
		return None, []

	custom_formats = frappe.get_all(
		"SL Bank Statement Format",
		filters={"is_active": 1},
		fields=[
			"bank_name",
			"header_keywords",
			"date_column",
			"description_column",
			"reference_column",
			"debit_column",
			"credit_column",
			"amount_column",
			"balance_column",
			"date_formats",
		],
	)
	selected = next((f for f in custom_formats if bank_name and f["bank_name"] == bank_name), None)
	return selected, custom_formats


def _get_bank_account_currency(bank_account: str, company: str) -> str:
	"""Resolve currency from linked GL Account, falling back to Company default or LKR."""
	gl_account = frappe.db.get_value("Bank Account", bank_account, "account")
	if gl_account:
		currency = frappe.db.get_value("Account", gl_account, "account_currency")
		if currency:
			return currency
	return frappe.db.get_value("Company", company, "default_currency") or "LKR"


def _find_existing_bank_transaction(bank_account: str, tx: dict) -> str | None:
	"""Return existing submitted Bank Transaction matching date, amounts, and reference/description."""
	filters = {
		"bank_account": bank_account,
		"docstatus": 1,
		"date": tx["date"],
		"deposit": flt(tx.get("deposit")),
		"withdrawal": flt(tx.get("withdrawal")),
	}
	ref = (tx.get("reference_number") or "").strip()
	desc = (tx.get("description") or "").strip()
	if ref:
		filters["reference_number"] = ref
	elif desc:
		filters["description"] = desc
		filters["reference_number"] = ["in", ["", None]]
	else:
		return None
	return frappe.db.get_value("Bank Transaction", filters, "name")


def _get_or_create_bank_transaction(company: str, bank_account: str, currency: str, tx: dict) -> tuple[str | None, bool]:
	"""Create and submit an ERPNext Bank Transaction if no identical transaction exists yet."""
	existing = _find_existing_bank_transaction(bank_account, tx)
	if existing:
		return existing, False

	bt = frappe.get_doc(
		{
			"doctype": "Bank Transaction",
			"company": company,
			"bank_account": bank_account,
			"date": tx["date"],
			"deposit": flt(tx.get("deposit")),
			"withdrawal": flt(tx.get("withdrawal")),
			"currency": currency,
			"description": tx.get("description") or "",
			"reference_number": tx.get("reference_number") or "",
		}
	)
	bt.insert()
	bt.submit()
	return bt.name, True


def _try_reconcile_bank_transaction(bt_name: str, voucher_type: str, voucher_no: str, amount: float) -> bool:
	"""Reconcile a Bank Transaction with a Payment Entry or Journal Entry using ERPNext's Bank Transaction API."""
	from erpnext.accounts.doctype.bank_transaction.bank_transaction import get_doctypes_for_bank_reconciliation

	if voucher_type not in (get_doctypes_for_bank_reconciliation() or []):
		return False
	if not frappe.has_permission(voucher_type, "write", doc=voucher_no):
		return False

	bt = frappe.get_doc("Bank Transaction", bt_name)
	if flt(bt.unallocated_amount) <= 0:
		return True

	bt.add_payment_entries([{"payment_doctype": voucher_type, "payment_name": voucher_no, "amount": amount}])
	bt.save()
	return bt.status == "Reconciled" or flt(bt.unallocated_amount) == 0


def _persist_exception(
	company: str,
	bank_account: str,
	tx: dict,
	category: str,
	reason: str,
	candidates: list,
	bt_name: str | None = None,
) -> dict:
	"""Create or reuse a Pending SL Bank Reconciliation Exception record in the database."""
	existing = frappe.db.get_value(
		"SL Bank Reconciliation Exception",
		{
			"company": company,
			"bank_account": bank_account,
			"transaction_date": tx.get("date"),
			"amount": flt(tx.get("amount")),
			"description": tx.get("description") or "",
			"status": "Pending",
		},
		"name",
	)
	if existing:
		doc = frappe.get_doc("SL Bank Reconciliation Exception", existing)
		if bt_name and not doc.bank_transaction:
			doc.db_set("bank_transaction", bt_name)
		return doc.as_dict()

	doc = frappe.get_doc(
		{
			"doctype": "SL Bank Reconciliation Exception",
			"status": "Pending",
			"company": company,
			"bank_account": bank_account,
			"bank_name": tx.get("bank") or "Generic",
			"transaction_date": tx.get("date"),
			"transaction_type": tx.get("transaction_type"),
			"deposit": flt(tx.get("deposit")),
			"withdrawal": flt(tx.get("withdrawal")),
			"amount": flt(tx.get("amount")),
			"reference_number": tx.get("reference_number") or "",
			"description": tx.get("description") or "",
			"category": category,
			"reason": reason,
			"bank_transaction": bt_name,
			"suggested_candidates_json": json.dumps(candidates or [], default=str),
		}
	)
	doc.insert()
	return doc.as_dict()


@frappe.whitelist(methods=["POST"])
def process_statement_file(
	company: str,
	bank_account: str,
	file_url: str | None = None,
	file_content: str | None = None,
	file_type: str | None = None,
	bank_name: str | None = None,
	date_tolerance_days: int = 7,
	fuzzy_threshold: float = 75.0,
	match_confidence_threshold: float = 70.0,
	create_bank_transactions: int = 1,
	auto_reconcile: int = 1,
):
	"""Parse a Sri Lankan CSV/PDF statement, match against ERPNext vouchers, and queue exceptions."""
	frappe.has_permission("SL Bank Reconciliation Exception", "create", throw=True)
	frappe.has_permission("Bank Account", "read", doc=bank_account, throw=True)

	if cint(create_bank_transactions):
		frappe.has_permission("Bank Transaction", "create", throw=True)

	if not file_url and not file_content:
		frappe.throw(_("Please upload a CSV or PDF bank statement file."))

	raw_content = file_content
	detected_type = file_type
	if file_url:
		from frappe.utils.file_manager import get_file

		_file_doc, raw_content = get_file(file_url)
		if not detected_type:
			ext = os.path.splitext(file_url.split("?", 1)[0])[1].lower().lstrip(".")
			detected_type = ext

	if not detected_type or detected_type.lower() not in ("csv", "pdf"):
		frappe.throw(_("Unsupported file type. Please upload a .csv or .pdf statement file."))

	if not raw_content or (isinstance(raw_content, bytes | bytearray) and not raw_content.strip()) or (
		isinstance(raw_content, str) and not raw_content.strip()
	):
		frappe.throw(_("The uploaded bank statement file is empty."))

	explicit_bank = None if not bank_name or bank_name == "Auto Detect" else bank_name
	format_config, custom_formats = _load_format_configs(explicit_bank)

	pipeline = SriLankaBankReconciliation(
		bank_name=explicit_bank,
		date_tolerance_days=int(date_tolerance_days),
		fuzzy_name_threshold=float(fuzzy_threshold),
		match_confidence_threshold=float(match_confidence_threshold),
		format_config=format_config,
		custom_formats=custom_formats,
	)

	try:
		candidates = pipeline.fetch_erpnext_vouchers(bank_account=bank_account, company=company)
		result = pipeline.process_statement(raw_content, file_type=detected_type.lower(), candidates=candidates)
	except ValueError as err:
		frappe.throw(_("Failed to parse statement file: {0}").format(str(err)))

	currency = _get_bank_account_currency(bank_account, company)
	created_bts = 0
	skipped_duplicates = 0
	reconciled_items = []
	persisted_exceptions = []

	for match_item in result["reconciled_transactions"]:
		tx = match_item["transaction"]
		voucher = match_item["matched_voucher"]
		bt_name = None
		is_reconciled = False

		if cint(create_bank_transactions):
			bt_name, created = _get_or_create_bank_transaction(company, bank_account, currency, tx)
			if created:
				created_bts += 1
			else:
				skipped_duplicates += 1

		if cint(auto_reconcile) and bt_name:
			try:
				is_reconciled = _try_reconcile_bank_transaction(
					bt_name, voucher["voucher_type"], voucher["voucher_no"], flt(tx["amount"])
				)
			except Exception:
				is_reconciled = False

		if cint(auto_reconcile) and bt_name and not is_reconciled:
			# e.g. unpaid Sales/Purchase Invoice matched by rules -> queue with suggested voucher
			exc_doc = _persist_exception(
				company=company,
				bank_account=bank_account,
				tx=tx,
				category="LOW_CONFIDENCE" if voucher["voucher_type"] in ("Sales Invoice", "Purchase Invoice") else "NO_MATCH_FOUND",
				reason=_("Matched {0} {1} ({2}% rule score) — link payment or create payment entry").format(
					voucher["voucher_type"], voucher["voucher_no"], round(match_item["confidence_score"], 1)
				),
				candidates=[{"candidate": voucher, "score": match_item["confidence_score"], "breakdown": match_item["score_breakdown"]}],
				bt_name=bt_name,
			)
			persisted_exceptions.append(exc_doc)
		else:
			reconciled_items.append(
				{
					"bank_transaction": bt_name,
					"reconciled": is_reconciled,
					**match_item,
				}
			)

	for exc in result["exceptions"]:
		tx = exc["transaction"]
		bt_name = None
		if cint(create_bank_transactions):
			bt_name, created = _get_or_create_bank_transaction(company, bank_account, currency, tx)
			if created:
				created_bts += 1
			else:
				skipped_duplicates += 1

		exc_doc = _persist_exception(
			company=company,
			bank_account=bank_account,
			tx=tx,
			category=exc["category"],
			reason=exc["reason"],
			candidates=exc.get("suggested_candidates", []),
			bt_name=bt_name,
		)
		persisted_exceptions.append(exc_doc)

	return {
		"total_transactions": result["total_transactions"],
		"created_bank_transactions": created_bts,
		"skipped_duplicates": skipped_duplicates,
		"reconciled_count": len(reconciled_items),
		"exceptions_count": len(persisted_exceptions),
		"reconciled_transactions": reconciled_items,
		"exceptions": persisted_exceptions,
	}


@frappe.whitelist()
def get_exceptions_queue(company: str | None = None, bank_account: str | None = None, status: str | None = "Pending"):
	"""List persisted SL Bank Reconciliation Exception items for the standalone UI."""
	frappe.has_permission("SL Bank Reconciliation Exception", "read", throw=True)
	filters = {}
	if company:
		filters["company"] = company
	if bank_account:
		filters["bank_account"] = bank_account
	if status and status != "All":
		filters["status"] = status

	rows = frappe.get_list(
		"SL Bank Reconciliation Exception",
		filters=filters,
		fields=[
			"name",
			"status",
			"company",
			"bank_account",
			"bank_name",
			"transaction_date",
			"transaction_type",
			"amount",
			"deposit",
			"withdrawal",
			"reference_number",
			"description",
			"category",
			"reason",
			"bank_transaction",
			"resolved_voucher_type",
			"resolved_voucher",
			"resolved_by",
			"resolved_at",
			"resolution_notes",
			"suggested_candidates_json",
		],
		order_by="transaction_date desc, modified desc",
		limit_page_length=200,
	)

	for row in rows:
		try:
			row["suggested_candidates"] = json.loads(row.get("suggested_candidates_json") or "[]")
		except Exception:
			row["suggested_candidates"] = []

	return rows


@frappe.whitelist()
def get_candidate_vouchers(exception_name: str):
	"""Return rule-scored candidate ERPNext vouchers for manual exception matching."""
	doc = frappe.get_doc("SL Bank Reconciliation Exception", exception_name)
	doc.check_permission("read")

	pipeline = SriLankaBankReconciliation()
	candidates = pipeline.fetch_erpnext_vouchers(bank_account=doc.bank_account, company=doc.company)
	tx = {
		"date": str(doc.transaction_date or ""),
		"description": doc.description or "",
		"reference_number": doc.reference_number or "",
		"deposit": flt(doc.deposit),
		"withdrawal": flt(doc.withdrawal),
		"amount": flt(doc.amount),
		"transaction_type": doc.transaction_type,
	}

	matcher = BankReconciliationMatcher(match_confidence_threshold=1.0)
	is_deposit = flt(doc.deposit) > 0
	scored = []
	for cand in candidates:
		vtype = cand.get("voucher_type")
		ptype = cand.get("payment_type")
		direction = cand.get("direction")
		if is_deposit and (vtype == "Purchase Invoice" or ptype == "Pay" or direction == "Withdrawal"):
			continue
		if not is_deposit and (vtype == "Sales Invoice" or ptype == "Receive" or direction == "Deposit"):
			continue
		score, breakdown = matcher._evaluate_candidate(tx, cand)
		if score > 0:
			scored.append({"candidate": cand, "score": score, "breakdown": breakdown})

	scored.sort(key=lambda item: item["score"], reverse=True)
	return scored[:15]


@frappe.whitelist(methods=["POST"])
def resolve_exception(exception_name: str, voucher_type: str, voucher_no: str, notes: str | None = None):
	"""Manually match and resolve an exception, reconciling its Bank Transaction when applicable."""
	doc = frappe.get_doc("SL Bank Reconciliation Exception", exception_name)
	doc.check_permission("write")
	frappe.has_permission(voucher_type, "read", doc=voucher_no, throw=True)

	reconciled_bt = False
	if doc.bank_transaction:
		try:
			reconciled_bt = _try_reconcile_bank_transaction(
				doc.bank_transaction, voucher_type, voucher_no, flt(doc.amount)
			)
		except Exception:
			reconciled_bt = False

	doc.status = "Resolved"
	doc.resolved_voucher_type = voucher_type
	doc.resolved_voucher = voucher_no
	doc.resolved_by = frappe.session.user
	doc.resolved_at = now_datetime()
	doc.resolution_notes = notes or (
		_("Linked and reconciled with Bank Transaction {0}").format(doc.bank_transaction)
		if reconciled_bt
		else _("Matched manually to {0} {1}").format(voucher_type, voucher_no)
	)
	doc.save()
	return {"exception": doc.as_dict(), "reconciled_bank_transaction": reconciled_bt}


@frappe.whitelist(methods=["POST"])
def ignore_exception(exception_name: str, notes: str | None = None):
	"""Mark an exception line as Ignored with audit notes."""
	doc = frappe.get_doc("SL Bank Reconciliation Exception", exception_name)
	doc.check_permission("write")
	doc.status = "Ignored"
	doc.resolved_by = frappe.session.user
	doc.resolved_at = now_datetime()
	doc.resolution_notes = notes or _("Ignored during reconciliation review")
	doc.save()
	return doc.as_dict()


@frappe.whitelist(methods=["POST"])
def create_voucher_for_exception(
	exception_name: str,
	voucher_type: str,
	party_type: str | None = None,
	party: str | None = None,
	second_account: str | None = None,
	reference_number: str | None = None,
	reference_date: str | None = None,
):
	"""Create a Payment Entry or Journal Entry for an exception's Bank Transaction via ERPNext."""
	from erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool import (
		create_journal_entry_bts,
		create_payment_entry_bts,
	)

	if voucher_type == "Payment Entry" and not (party_type and party):
		frappe.throw(_("Party Type and Party are required to create a Payment Entry."))
	if voucher_type == "Journal Entry" and not second_account:
		frappe.throw(_("Counterpart Account is required to create a Journal Entry."))
	if voucher_type not in ("Payment Entry", "Journal Entry"):
		frappe.throw(_("Supported voucher types are Payment Entry and Journal Entry."))

	doc = frappe.get_doc("SL Bank Reconciliation Exception", exception_name)
	doc.check_permission("write")

	if not doc.bank_transaction:
		currency = _get_bank_account_currency(doc.bank_account, doc.company)
		bt_name, _created = _get_or_create_bank_transaction(
			doc.company,
			doc.bank_account,
			currency,
			{
				"date": str(doc.transaction_date),
				"deposit": flt(doc.deposit),
				"withdrawal": flt(doc.withdrawal),
				"description": doc.description,
				"reference_number": doc.reference_number,
			},
		)
		doc.bank_transaction = bt_name

	posting_date = str(doc.transaction_date)
	ref_no = reference_number or doc.reference_number or (doc.description or "")[:40]
	ref_date = reference_date or posting_date

	if voucher_type == "Payment Entry":
		create_payment_entry_bts(
			bank_transaction_name=doc.bank_transaction,
			reference_number=ref_no,
			reference_date=ref_date,
			party_type=party_type,
			party=party,
			posting_date=posting_date,
			company_bank_account=doc.bank_account,
		)
	elif voucher_type == "Journal Entry":
		create_journal_entry_bts(
			bank_transaction_name=doc.bank_transaction,
			reference_number=ref_no,
			reference_date=ref_date,
			posting_date=posting_date,
			entry_type="Bank Entry",
			second_account=second_account,
			party_type=party_type,
			party=party,
		)
	else:
		frappe.throw(_("Supported voucher types are Payment Entry and Journal Entry."))

	bt_doc = frappe.get_doc("Bank Transaction", doc.bank_transaction)
	last_pe = bt_doc.payment_entries[-1] if bt_doc.payment_entries else None

	doc.status = "Resolved"
	doc.resolved_voucher_type = last_pe.payment_document if last_pe else voucher_type
	doc.resolved_voucher = last_pe.payment_entry if last_pe else None
	doc.resolved_by = frappe.session.user
	doc.resolved_at = now_datetime()
	doc.resolution_notes = _("Created and reconciled {0}").format(doc.resolved_voucher or voucher_type)
	doc.save()
	return doc.as_dict()
