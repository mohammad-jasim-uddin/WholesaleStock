# WholesaleStock Pro V1.2 verification summary

23 Python unittest cases passed. Existing V1.1 tests remain covered, with fixtures now registering complete verified trade accounts.
New cases cover:
- UK postcode normalisation, unique account ID despite shared postcode, business profile checks, hold/qualification blocks.
- Monthly statements reconcile opening balance, original numbered invoices, linked credit notes, payments and refunds, with running/closing balances matching the account ledger.
- Monthly customer/product reports reconcile original cost and gross profit across two different customers and batches, including physical return.
- Customer document excludes confidential internal fields; customer statement PDF is generated from the public account-period data and the .eml draft includes that exact PDF.
- Additive migration preserves old IDs, invoice numbers, amounts and balances; legacy profiles require completion before new sales.

JavaScript syntax checked. Lightweight DOM smoke checks exercised all eleven screen renderers, customer account/postcode lookup, statement references/customer totals and monthly report. Multipage A4 statement PDF opened with Poppler and its extracted text verified against test transactions; page layout inspected.
No Windows PC or actual Chromium executable was available for full browser and Windows launch tests. The mail client open/draft/send action requires manual testing. No real sample customers, transactions or demo statements shipped. No additional Python packages required for the application.
