# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

## [3.2.0] - 2026-12-31

### Added
- **Reports page**: paid sales by day or month, busy hours, payment methods, best services and sales per staff member, for any period. "Save as Excel" writes it all to one file.
- **Day closing**: count the drawer at the end of the day and see at once if cash is short or over. An unpaid bill counts on the day its money came in.
- **Staff commission**: set a percentage for each person. It is counted on paid bills, after discount and before tax. A bill keeps the rate of its own day.
- **Packages**: sell prepaid visits, such as 10 haircuts, with or without an end date. The New Bill page shows what is left and offers to use a visit. Cancelling a bill gives its visits back.
- **UPI code** with the amount filled in, on the New Bill page and on unpaid receipts. Set your UPI ID in Settings. The app cannot see whether the money arrived.
- **GST receipts**: with a GSTIN and tax on the bill, the receipt is a tax invoice with taxable value, CGST and SGST, service codes and a place to sign.
- **Call back**: customers not seen for 60 days, or any number you choose, with a WhatsApp message ready to send.

### Changed
- **New receipt design** on A4 paper: the salon and the bill number at the top, columns that line up, darker text, and the total as the largest figure. An unpaid bill says "Amount due". A long bill repeats its headings on the next page.
- Tidier screens: headings stand above their columns, labels are level with their fields, dates read 31 Dec 2026, and unpaid or cancelled bills stand out. The salon's name is at the top of the menu, and the dashboard shows the last 15 bills.
- New Bill says what is still missing, and the discount box has room for large amounts.
- "Mark as Paid" asks how the customer paid.
- Amounts below zero have the minus sign in front.

### Fixed
- After importing a backup from an older version, the app could show errors until it was restarted.
- Prices and durations in Settings > Services were sorted as text, so 100 came before 20.

## [3.1.0] - 2026-12-31

### Fixed
- **The Windows download lost all bills, customers and settings when it was closed.** It kept its database in a temporary folder that Windows removes. Data now lives in `%LOCALAPPDATA%\SalonBillingSystem`, and a build that loses data fails the tests. If you used an earlier download and it closed badly at some point, look for `billing.db` inside `%TEMP%\_MEI...` folders and bring it in with Settings > Advanced > Import Backup.
- Importing a backup replaced the database with any file, even a photo. The file is now checked first, and a copy of the current data is kept.
- A price list with a mistake could switch off every service. Nothing changes now unless the file can be read. Files saved by Excel (with its hidden mark, or in the Windows character set) and prices such as `1,200` work.
- Startup backups pushed out the ones made by hand. A backup is now taken safely while the app is in use. No unencrypted copy stays behind when encryption fails.
- Discount, tax and total are rounded to two decimals, so the printed parts add up to the total.
- Receipts: the rupee sign prints on every computer, `&` and `<` in names work, tax such as 2.5% is no longer shown as 2%, a variant is not printed twice, and the made-up address and phone number are gone. The logo, tagline and review link from Settings are now printed.
- Leaving a half-finished bill and coming back changed the staff member and the tax. A failed customer search left the previous name on screen. Changing the discount type did not update the total. Two variants of one service looked the same.
- The dashboard's "Still to collect" forgot unpaid bills from earlier days.
- WhatsApp: Indian numbers that start with 91, and numbers with a leading 0 or another country code, went to the wrong number. A mistake in the message template closed the app. Customers' numbers are no longer written to the log.
- Unexpected errors closed the app without a word. They are now shown and logged.
- Databases from the first version get all missing columns.
- Excel exports have amounts as numbers, and a second sheet with one row per bill. Names that look like formulas stay text.
- Customers can be found by phone number however it is typed.

### Added
- Mark a bill as paid, and cancel a bill, from Bill History.
- WhatsApp approved templates. WhatsApp delivers other messages only within 24 hours of the customer's last message.
- "Test Connection" asks WhatsApp whether the token works.
- `BILLING_DATA_DIR` sets another data folder.

## [3.0.2] - 2026-05-26

### Changed
- Redesigned the receipt PDF with a professional salon layout.

## [3.0.1] - 2026-05-19

### Changed
- Default currency fallback now uses the rupee symbol (`\u20B9`) across UI, PDF, and WhatsApp messaging.
- PDF summary export shows up to 50 bills and includes a truncation note when needed.
- Bill status column now uses a plain string value (`Paid`/`Pending`) with a TODO for cancellation support.
- Development requirements now include base app dependencies via `requirements.txt`.

### Fixed
- WhatsApp phone normalization now strips separators and avoids double-prepending the country code.
- Settings migration avoids overwriting values already stored under the new key.
- Backup reason parsing now handles both full and short filename formats.
- Billing form reset now clears customer fields and resets the customer status indicator.
- CSV service import now uses the repository session context helper for batch operations.
- `app/models.py` comment encoding now avoids non-UTF-8 characters for tooling compatibility.

### Added
- Expanded unit, integration, and e2e test coverage for converters, settings migrations, billing flows, exports, and helpers.
- Test data updates recorded for the current test suite.

## [2.1.1] - 2026-04-18

### Added
- Bill status synchronization migration (`app/migrate_bill_status_sync.py`) and startup execution hook.
- Final manual verification artifact (`docs/archive/FINAL_MANUAL_VERIFICATION_REPORT.md`).

### Changed
- Moved bill timestamp defaults to UTC-aware model defaults and UTC-aware bill creation in service flow.
- Updated daily dashboard statistics query to convert local day boundaries to UTC before filtering.
- Added synchronized payment-status update path in `BillRepository` and cancellation operation in `BillingService`.
- Extended semantic button hierarchy styling and object-name usage across major views/dialogs.
- Added dashboard stat-card elevation using drop-shadow effects.

### Fixed
- Remaining Windows-only PDF print/open path in bill history now has cross-platform fallbacks.

## [2.1.0] - 2026-04-16

### Added
- Centralized UI theme module (`app/ui/theme.py`) and startup stylesheet application.
- Shared UI helper utilities (`format_money`, `open_pdf`, `confirm_action`, `send_whatsapp_receipt`).
- SQL wildcard escaping utility for safe repository `LIKE/ILIKE` search filters.
- SQL-aggregated dashboard daily stats query in `BillRepository`.
- Shared `bill_to_dto` converter in `app/dto/converters.py`.

### Changed
- Replaced dialog-based page navigation with embedded stacked `QWidget` pages in `MainWindow`.
- Rebranded key settings and labels from salon-specific terms to business terms with compatibility migration.
- Made currency symbol configurable across UI, PDF, and WhatsApp message templates.
- Added HTTP timeouts to WhatsApp API calls.
- Added SQLite `check_same_thread=False` for thread-compatible DB access.
- Added DB indexes for customer and bill hot columns.
- Switched logging to rotating file handlers and lazy logger initialization.
- Aligned bill preview generation with the same PDF pipeline as final receipts.
- Added input validators and service-layer phone normalization/validation.
- Added configurable bill number prefix format (`<PREFIX>-<YEAR>-<SEQ>`).
- Secured cloud token handling with keyring-first storage and safe fallback behavior.

### Fixed
- Address/path resolution reliability by switching core runtime paths to absolute project-root-based values.
- Duplicate WhatsApp and PDF-open logic across views by consolidating shared helper usage.

## [2.0.0] - 2026-02-17

### Added
- **Clean architecture** — full separation into UI, Service, Repository, Infrastructure, and DTO layers.
- **Repository layer** — `BaseRepository` with generic CRUD; dedicated repositories for Bill, Customer, Staff, Service, and Settings.
- **DTO layer** — immutable frozen dataclasses: `BillData`, `CustomerData`, `StaffData`, `ServiceData`, `ReceiptData`, `BackupInfo`, `RestoreResult`, `DashboardStats`.
- **Custom exceptions** — `ValidationError`, `CustomerNotFoundError`, `StaffNotFoundError`, `DiscountExceedsSubtotalError`, `NegativeTotalError`, `InsufficientDataError`.
- **Dashboard** — today's sales, pending bills, recent transactions, and quick actions.
- **Bill history view** — search and filter past bills by number, customer, date, and payment status.
- **Customer selection dialog** — searchable customer picker for billing.
- **Log viewer dialog** — view application logs from the UI.
- **Encrypted backups** — AES encryption with Fernet and PBKDF2 key derivation (480,000 iterations).
- **Google Drive backup** — upload/download backups via Google Drive API.
- **CSV service import/export** — bulk import services with category, variant, display name, and price; automatic pre-import backups.
- **Database migrations** — safe schema upgrades for service and bill tables.
- **Comprehensive test suite** — 174 unit tests with ~100% coverage on non-UI code.
- `CONTRIBUTING.md` with development guidelines.
- `LICENSE` (MIT).

### Changed
- **PDF generation** refactored to receive `ReceiptData` DTO instead of querying the database directly — infrastructure layer no longer bypasses the repository.
- **All monetary fields** use `Decimal` consistently (fixed `CustomerSummary.total_spent` from `float`).
- **All modules** include `from __future__ import annotations`.
- **All model classes** have docstrings.
- **Migration scripts** catch `OperationalError` instead of bare `except Exception: pass`.
- `SalonBillingSystem.spec` updated with all new modules.
- `.gitignore` expanded to cover `.vs/`, `env/`, `htmlcov/`, `releases/`, and OS artifacts.
- `README.md` fully rewritten with architecture, features, setup, and release instructions.

### Removed
- Legacy monolithic modules: `gui_main.py`, `gui_billing.py`, `gui_customers.py`, `gui_settings.py`, `gui_export.py`, `app/database.py`, `app/pdf_generator.py`, `app/whatsapp_client.py`, `app/utils.py`, `app/backup_service.py`, `app/settings_service.py`, `app/export_service.py`.
- Unrelated .NET project (`ConsoleApp1/`, `ConsoleApp1.sln`).
- Stale planning documents moved to `docs/archive/`.

## [1.1.0] - 2024-11-25

### Added
- Automated Windows EXE builds with GitHub Actions.
- PyInstaller configuration for building a Windows executable.
- A `CHANGELOG.md` file to track changes.
- A single source of truth for the application version in `app/__init__.py`.

### Changed
- Minor code hardening and polishing, including improved error handling around file I/O and HTTP requests.
- Updated `README.md` with sections on releases, versioning, and building from source.
