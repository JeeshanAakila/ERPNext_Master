from frappe.model.document import Document


class SLBankReconciliationException(Document):
	"""Persisted unmatched or ambiguous bank statement line awaiting manual review."""

	pass
