# SL Bank Reconciliation

Standalone, installable ERPNext v16 plugin for Sri Lankan bank statement reconciliation.

## Features

- **Sri Lankan CSV & PDF Parsing:** Supports Commercial Bank, Sampath Bank, Hatton National Bank (HNB), Bank of Ceylon (BOC), and configurable custom Sri Lankan bank formats via **SL Bank Statement Format**.
- **Deterministic Rule + RapidFuzz Matching (No AI):** Matches bank statement lines against Sales Invoices, Purchase Invoices, and Payment Entries using:
  - Exact / rounded amount matching
  - Posting date proximity (configurable tolerance in days)
  - Reference / cheque number matching (column or extracted from narration)
  - Fuzzy party-name matching using `rapidfuzz`
- **Persistent Exceptions Queue:** Unmatched and ambiguous lines are saved as **SL Bank Reconciliation Exception** records with suggested rule-matched candidates, manual voucher matching, one-click Payment Entry / Journal Entry creation, and ignore tracking.
- **Zero Core Modifications:** Keeps all existing ERPNext modules, screens, and workspaces untouched while adding its own **SL Bank Reconciliation** workspace, sidebar, and page (`/desk/sl-bank-reconciliation`).

---

## Requirements

- Frappe / ERPNext **v16**
- Python **>= 3.12**
- Python dependencies (declared in `pyproject.toml` and installed automatically by `bench`):
  - `rapidfuzz >= 3.0.0`
  - `pdfplumber >= 0.10.0`

---

## Installation on Another ERPNext v16 Instance

1. **Get the app into your bench:**
   ```bash
   cd /path/to/frappe-bench
   bench get-app <your-git-repo-url-or-local-path>/sl_bank_reconciliation
   ```
   *(If copying locally, place the `sl_bank_reconciliation` directory under `apps/` and run `./env/bin/pip install -e apps/sl_bank_reconciliation`.)*

2. **Install the app on your site:**
   ```bash
   bench --site <your-site-name> install-app sl_bank_reconciliation
   ```

3. **Run migrations, build assets, and restart:**
   ```bash
   bench --site <your-site-name> migrate
   bench build --app sl_bank_reconciliation
   bench --site <your-site-name> clear-cache
   bench restart
   ```

Installation automatically seeds default **SL Bank Statement Format** presets (`Commercial Bank`, `Sampath Bank`, `Hatton National Bank`, `Bank of Ceylon`, and `Generic`) only if they do not already exist, without modifying or overwriting any existing ERPNext data.

---

## Configuration & Usage

1. Open **SL Bank Reconciliation** from the Apps screen, Desktop Icon, or directly at `/desk/sl-bank-reconciliation`.
2. Select **Company**, **Bank Account**, and **Sri Lankan Bank Format** (leave as `Auto Detect` or choose a specific bank format).
3. Adjust **Date Tolerance (Days)** and **RapidFuzz Name Threshold (%)** if needed.
4. Attach a `.csv` or `.pdf` bank statement and click **Parse & Match Statement**.
5. Review results:
   - **Matched Transactions:** Auto-matched lines with rule + RapidFuzz score breakdowns and linked ERPNext vouchers / `Bank Transaction` records.
   - **Exceptions Queue:** Unmatched or ambiguous lines where you can click **Match** (with suggested candidates), **Create Voucher** (Payment Entry or Journal Entry), or **Ignore**.
6. **Custom Sri Lankan Bank Formats:** Open **Bank Formats** (`/desk/sl-bank-statement-format`) to add or customize column names, header detection keywords, and accepted date formats for any additional Sri Lankan bank.

---

## Running Tests

On an ERPNext bench:
```bash
bench --site <your-site-name> run-tests --app sl_bank_reconciliation
```

Standalone Python parser/matcher unit tests (without needing a bench site):
```bash
python -m unittest sl_bank_reconciliation.bank_reconciliation.test_bank_reconciliation
```

---

## License

MIT
