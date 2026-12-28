# WholesaleStock Pro V1.2 — Medicine Wholesale Management

A local, pack-based inventory and trading ledger built with Python's standard library, SQLite, and a responsive browser interface. There is no Streamlit, pandas, package installation or external API requirement.

## Windows 10/11: quickest way to run

1. Extract this entire ZIP to a normal writable folder, e.g. Documents\WholesaleStockPro.
2. Install **64-bit Python 3.11** from python.org if not already installed. Keep your other Python versions.
3. Double-click **Start_Wholesale.bat**. A browser should open at http://127.0.0.1:8765. If not, type that address in Chrome or Edge. Keep the console open.
4. Open **Company & backups**, enter company details and VAT registration status, then save.
5. Add verified customer accounts, configure product selling prices, receive stock, and create invoices.
6. Close the console to stop the app; reopen it next time using the same launcher.

No VS Code, PyCharm, package installation, login to a cloud service, or internet access is required after Python is installed. You can also run `py -3.11 app.py` from CMD. On Linux/macOS use `python3 app.py`.

## Data and catalogue

The included data/medicines.csv contains 1,958 rows from Stock_Ordering_20260214135004988.csv with only Drug Name, Pack and Order Code retained. Three exact duplicate name/pack/code keys are deduplicated, yielding 1,955 products. Supplier information is not imported; supplier/source and delivery reference are manually entered on new receipts for traceability. Prices and physical stock are NOT assumed from the original ordering export. Enter actual inventory cost excluding recoverable VAT; where VAT or other costs are not recoverable, confirm the correct inventory cost basis with your accountant. The catalogue begins with zero packs, no selling prices, no invoices and no customers. Quantities always mean **whole packs**; cost and selling prices are in GBP per pack, excluding VAT.

The database is distinct from the old Medicine Stock Manager (no automatic import of old balances). On Windows it is saved in:
`%LOCALAPPDATA%\WholesaleStockPro\wholesale.sqlite3`
On other systems: `~/.wholesalestockpro/wholesale.sqlite3`.
It persists across app upgrades as long as you use the same Windows account/database path. For a custom path use `py -3.11 app.py --db "C:\path\wholesale.sqlite3"`.

## V1.2 update — trade accounts, monthly statements and reports

### Create the customer account first
1. Customer accounts > Register trade customer. Enter the legal name, trading name if different, business type, billing address and UK postcode. Incorporated Ltd/LLP accounts require an eight-character company number and registered office address; confirm the details independently on Companies House. Sole traders etc. do not need a company number. VAT registration number is optional when applicable; the form does not register anyone with Companies House/HMRC.
2. Enter contact name, telephone and/or email, accounts/statement email, delivery address/postcode if different, and payment terms.
3. Record applicable pharmacy premises/wholesale/other authorisation, licence reference, evidence reference, reviewer, date checked and next review due. Verify the business, delivery destination, entitlement to receive the relevant products and any restrictions using the applicable registers/SOP. Mark verified only after completing the checks. The app does not independently validate licences or decide lawful supply. On-hold, incomplete, unverified and overdue-review accounts cannot create new invoices.
4. The ID CUST-00001 etc. is unique and permanent. Different branches may share a postcode, so select the correct account. Search by account number, postcode (with or without spaces), legal/trading name or contact. Click Create invoice on the verified account, or search within the invoice editor. Confirm and clear the draft if switching customers.
5. Existing V1.1 customers and their historical invoices are retained, but complete the new account and verification fields before further invoicing.

### Monthly statements
- Customer accounts > Monthly statement. Choose a calendar month (defaults to the preceding month). Current month is to-date, and future months are blocked. The statement includes the opening balance from all prior documents/payments, each original invoice number and gross amount, linked credit-note numbers and original invoice references, payments, cash refunds, running balance, closing balance and account amount outstanding or customer credit.
- Formula: opening balance + gross invoices - gross credits - payments received + refunds paid = closing account balance. Credit notes are not cash refunds. Later credits/payments affect the month they are recorded, not an earlier closed calendar month's report.
- Download PDF or use Print / Save PDF. The PDF is a paginated A4 statement and excludes purchase cost/profit/internal authorisation notes. The direct PDF uses standard West European font encoding; use the browser print option for names/addresses in other scripts. The statement is not a VAT invoice, and the total account outstanding is not necessarily all overdue (payment allocation and aged debt are not implemented). Due dates are invoice-specific. 
- Email draft + PDF downloads an .eml file (unsent draft) pre-addressed to the account's statements email, or business email if no accounts email. It includes the PDF as an attachment. Open it using your mail client, check the recipient and attachment and send manually. Some clients open EML as a message rather than an editable draft; in that case create an email and attach the separately downloaded statement PDF. No mail credentials or background email sending are implemented.
- Statements are generated from existing invoice/credit/payment ledger transactions as of the selected period. They are read-only reports, not separately issued or locked statutory accounts; save sent copies yourself.

### Month-end customer/product sales
- Monthly customer sales > choose the month, all customers or one account; search by product/customer/account/postcode. The report is built from saved invoice and credit lines, retaining original receipt costs.
- Each customer/medicine row shows sold packs, credited packs, physical returns, sales and credits ex VAT, net sales, VAT, gross inc VAT, actual net COGS and gross profit/loss, margin. Summary cards reconcile to filtered rows. Download filtered CSV by month. Gross profit is before overheads, income tax, losses on stock disposal and other business costs.
- Sales and credit notes are reported in their own issue month. Physical returns reverse original cost into quarantine; commercial credits without return reverse revenue only. Customer cash payments affect the statement, not sales revenue.
- Monthly figures are derived from the SQLite database; they are not re-entered or duplicated. Existing product/lot profit reports are still available.

### Upgrade
Before upgrading, back up the database from Company & backups and close V1.1. Extract V1.2 into a new folder and start using the same PC/Windows account. New customer fields are added automatically, preserving existing customer IDs, balances, invoices, payments, stock and costs. Existing customers need the expanded account details and current approval before new sales. Legacy customer statements can be generated, but add a correct postcode/email before sending. 
Official reference links: https://www.gov.uk/get-information-about-a-company ; https://mhrainspectorate.blog.gov.uk/2021/07/26/too-good-to-be-true-how-to-play-your-part-in-protecting-the-uk-medicines-supply-chain/?_rt_nonce=b74d92458e ; https://www.gov.uk/guidance/apply-for-manufacturer-or-wholesaler-of-medicines-licences ; https://www.pharmacyregulation.org/registers . 

## V1.1 update — confidential cost and margin control

- **Create invoice** now shows actual cost per pack for the selected receipt lot, shared catalogue price, line promotion, net selling price, line gross profit/loss, margin, and the combined invoice trading margin. VAT is excluded from profit. Cost comes from the server's original receipt record, not a user-entered invoice field.
- **Edit discount / loss** permits a one-off percentage discount on an individual invoice line (including short-dated clearance) without changing the shared product selling price or catalogue promotion. The existing expiry alert setting marks short-dated stock; expiry/quarantine blocks still apply.
- Below-cost lines are highlighted and finalisation is blocked unless the operator explicitly confirms each loss and enters an internal reason. The server independently checks actual cost and records the reason in the audit log. This is an operator confirmation, not a separately authorised manager workflow. Break-even is distinguished from profit.
- The finalised **Customer copy** uses a separate allowlisted customer-document endpoint. Purchase cost, COGS, margin, internal loss reasons and audit data are excluded. Print / Save PDF uses only the customer copy. Internal views do not print as customer invoices. This does not create a customer login/portal; never share the staff application URL, database or internal CSV.
- Open a saved invoice and click **Internal profit details** to review original batch-level cost and gross trading profit. Under **Product profitability**, switch between **By medicine** and **By batch / cost lot**, and export either report for the selected dates. The original receipt cost is preserved despite future selling/cost price changes. Credit notes use the original invoice amounts, including line-specific discounts.
- Different VAT rates remain configurable per product in Medicine catalogue > Edit price (0%, 5%, 20%); confirm applicable treatment and registration, as described below.
- Existing V1.0 data is retained. Before upgrading, download a database backup, close V1.0, extract V1.1 in a new folder and use Start_Wholesale.bat on the same PC and Windows user account. The app adds one backward-compatible database column for internal loss reasons. Do not downgrade while trading, as the older app does not enforce the new loss control.
- The same database path is used. No new package installations are required.

## Daily workflow

### Receipt and batch stock
- Receive delivery: choose medicine, batch number, expiry, pack count, actual cost per pack, supplier/source and delivery reference.
- Each receipt is its own lot, even if batch/expiry are identical; differing delivery prices never overwrite old lot costs.
- Check quarantine if stock awaits inspection. In Batch inventory, authorised staff can hold, release or dispose of quantities with a reason, and export a traceable stock ledger.
- Invoices can only sell available packs from lots expiring **after today**. Expiring-today items are conservatively blocked. Earliest expiry lots appear first in the invoice picker; the operator chooses the actual lot. Do not use this app as a substitute for physical checks, storage monitoring or SOPs.

### Selling prices and promotions
- Medicine catalogue → Edit price. Enter standard selling price **excluding VAT**, promotion percentage, appropriate VAT rate and reorder threshold.
- An invoice uses the current price and discount. A price change while a basket is open is rejected until the basket is recreated. Old invoice lines remain unchanged.
- To stop a promotion, set promotion back to 0%. Discounts are applied before VAT. Rates supported are 0%, 5%, 20%; exemption/out-of-scope accounting and complex VAT schemes are not separately modelled.

### Customer accounts and invoices
- Create a customer once using their business details. Unique account numbers are CUST-00001 etc. Search existing accounts before creating another to avoid duplicates; approve only after real qualification checks.
- Create invoice → select customer → search stock lot → quantity → Add line; repeat for multiple medicines. Confirm finalisation. The stock deduction and numbered invoice commit atomically.
- Each document has a unique sequential ID with INV- or CN- prefix. Invoice and credit note share one number sequence, so invoice numbers may have gaps when credits are issued. Issued records are not editable or deletable through the app.
- Print / Save PDF opens Windows/browser printing. Choose Microsoft Print to PDF or Save as PDF. Invoice shows list price ex VAT, discount, unit gross (rounded illustration), net, VAT and gross line amounts, VAT-rate breakdown and total inc VAT.
- Account statement lists invoices, credit notes, payments and refunds. Positive balance means customer owes money; negative means customer has credit. Payment terms are displayed, but payment allocation against individual invoices and aged debt analysis are not implemented.

### Returns and credits
- Open original invoice in Invoices & credits → Create credit note.
- Enter quantity from the original line, whether goods physically returned, and reason. Over-crediting is blocked. Original price/discount/VAT are used, including penny rounding. A credit note reduces that same account balance.
- Physical returns enter quarantine, never automatically saleable. Qualified staff must inspect and document a release or disposal in Batch inventory according to approved procedures. Credit-only entries leave inventory unchanged.
- Record cash refunds separately in customer statement → Record payment/refund. Credit notes do not automatically transfer money.

### Product profitability
- Net revenue = invoiced subtotal ex VAT minus credited subtotal ex VAT.
- Net cost of goods = actual receipt-lot purchase cost of sold packs minus original cost for physical returns. Credits without physical returns do not reverse COGS.
- Gross trading profit = net revenue minus net COGS; negative means gross trading loss. Gross margin = profit / net revenue.
- Example: 10 packs purchased at £6 each; sell 2 at £10 with 10% promotion. Revenue £18, VAT £3.60, total £21.60, COGS £12, gross profit £6. Later cost £8 and price £7: each sale loses £1 before overheads. Previous sales are unchanged.
- Reporting dates filter document issue dates, not original receipt dates; later credits impact the period issued. Quarantine and disposals are tracked in stock movements but disposal cost/write-offs, overhead, input VAT, delivery fees, tax and statutory accounting are not part of gross trading profit. Export and reconcile with bookkeeping.

## Backups and restore

Use Company & backups → Download database backup (SQLite's backup API makes a consistent snapshot when the server is running). Keep a daily securely stored backup. To restore, stop all app copies, backup current database, remove any stale -wal/-shm files **only after clean shutdown**, then copy the chosen backup to the original wholesale.sqlite3 location. Test backup in a separate directory first with --db. Never replace a newer database without checking and reconciling transactions. CSV exports are useful for analysis but are not a complete database backup; currency values export in GBP.

## Same Wi-Fi, without a dedicated Windows server

Choose one existing computer already running the app; close the local instance and double-click **Start_Shared_WiFi.bat** instead. Set a session password (12+ characters). Username is staff. The main computer needs Python; other computers need only a browser. Find the IPv4 address from ipconfig (e.g. 192.168.1.20) and browse to http://192.168.1.20:8765 on each PC. The host must stay on and the app open. If Windows Firewall blocks access, configure an inbound TCP 8765 rule limited to your trusted private local subnet/network profile, with IT approval. No port forwarding. Each workstation reads/writes the single host database, not its own copy; refresh to see other users' changes. Concurrent overselling is transactionally prevented.

**LAN mode is a pilot**, with one shared password and unencrypted HTTP; not appropriate for production use on an untrusted or guest network. Use individual staff accounts, HTTPS, role permissions and independently protected audit storage before real multi-user deployment. No patient-identifiable records should be entered.

## Optional EXE

The launcher above is recommended after your previous PyInstaller problems. It needs no pandas/Streamlit/compiler. If desired, use Build_Windows_EXE.bat on Windows with internet. It uses a Python 3.11 build environment and binary PyInstaller wheels. The result is a one-directory EXE; keep the entire dist\WholesaleStockPro directory together. No precompiled executable is included. The optional EXE build itself has not been verified on actual Windows. Windows console launchers are provided.

## Testing and limits

Double-click Test_Application.bat to run the automated test suite. The delivered V1.2 passed 23 automated Python tests and JavaScript syntax and rendering smoke checks in a lightweight DOM stub, and a multi-page generated statement PDF was opened and text-checked. The available environment did not have a functioning Chromium executable, so a full real-browser and Windows smoke test remains outstanding. Tests cover catalogue import/deduplication, separate costs, frozen historical prices, promotion/VAT math, returns, over-credit prevention, quarantine, stale prices, overselling, accounts, backup and HTTP requests.

This is an operational prototype, not a validated GDP system or an accounting/tax filing system. It does not validate supplier/customer licences, support individual staff logins, serialisation, recalls workflow beyond batch search/quarantine, controlled-drug registers, expiry-month rules, temperature logging, full audit security, advanced accounting or Making Tax Digital submission. The application does not provide legal or tax advice. Confirm VAT treatment and registration, lawful supply, WDA(H) and GDP requirements with your responsible person and professional advisers before trading. See official GOV.UK guidance:
- https://www.gov.uk/guidance/apply-for-manufacturer-or-wholesaler-of-medicines-licences
- https://www.gov.uk/vat-rates
- https://www.gov.uk/charge-reclaim-record-vat
