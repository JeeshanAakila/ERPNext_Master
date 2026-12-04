app_name = "sl_bank_reconciliation"
app_title = "SL Bank Reconciliation"
app_publisher = "Hashnate"
app_description = "Standalone Sri Lankan Bank Reconciliation Plugin for ERPNext v16"
app_email = "dev@hashnate.local"
app_license = "mit"

required_apps = ["erpnext"]

add_to_apps_screen = [
	{
		"name": "sl_bank_reconciliation",
		"logo": "/assets/sl_bank_reconciliation/logo.svg",
		"title": "SL Bank Reconciliation",
		"route": "/desk/sl-bank-reconciliation",
		"has_permission": "sl_bank_reconciliation.api.has_app_permission",
	}
]

after_install = "sl_bank_reconciliation.install.after_install"
after_migrate = "sl_bank_reconciliation.install.after_migrate"

doctype_js = {
	"Bank Reconciliation Tool": [
		"public/js/sl_bank_reconciliation_bridge.js",
		"public/js/bank_reconciliation_tool.js",
	],
	"Bank Statement Import": [
		"public/js/sl_bank_reconciliation_bridge.js",
		"public/js/bank_statement_import.js",
	],
}
