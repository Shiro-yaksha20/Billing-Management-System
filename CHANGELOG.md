# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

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
- Final manual verification artifact (`docs/FINAL_MANUAL_VERIFICATION_REPORT.md`).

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
