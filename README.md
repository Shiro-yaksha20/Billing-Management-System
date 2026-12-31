# Billing Management System

A Windows billing app for salons and other service businesses. Pick a customer, add services, and the bill, PDF receipt and WhatsApp message are done. It is in use at a salon.

![The dashboard: today's sales, bills, customers and money still to collect](docs/images/dashboard.webp)

[![Release](https://img.shields.io/github/v/release/Shiro-yaksha20/Billing-Management-System)](https://github.com/Shiro-yaksha20/Billing-Management-System/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)

---

## Features

| Category | Highlights |
|----------|-----------|
| **Billing** | Create itemised bills, apply flat/percent discounts, calculate GST, select payment method |
| **PDF Receipts** | Auto-generated receipts with business branding, logo and Instagram handle; a tax invoice with CGST, SGST and service codes when a GSTIN is set |
| **UPI** | A payment code with the amount filled in, on screen and on unpaid receipts |
| **Packages** | Sell prepaid visits, use them on later bills, see how many are left |
| **WhatsApp** | Send PDF receipts to customers via the Meta Cloud API |
| **Customers** | Add, edit, search, view visit history and spending summary |
| **Services** | Category-based catalog with variants, CSV bulk import/export |
| **Staff** | Manage stylists, assign to bills, commission per person |
| **Bill history** | Search, reprint, mark as paid, cancel |
| **Dashboard** | Today's sales, everything still to collect, recent transactions at a glance |
| **Reports** | Sales by day or month, busy hours, best services, sales and commission per person |
| **Day closing** | Compare the cash in the drawer with the bills |
| **Call back** | Customers not seen for a while, with a WhatsApp message ready to send |
| **Export** | Export bills to Excel, CSV or a PDF summary with date/customer filters |
| **Backups** | A backup at every start, export and import from Settings (encryption and Google Drive upload are in the code, without a screen yet) |
| **Settings** | Business details, staff, services, WhatsApp integration — all in one place |

| New bill | Bill history |
|---|---|
| ![New bill screen](docs/images/new-bill.webp) | ![Bill history screen](docs/images/bill-history.webp) |

![Reports page: sales by day, busy hours and payments](docs/images/reports.webp)

![A tax invoice made by the app, with made-up data](docs/images/invoice.webp)

The screenshots show made-up data.

---

## Architecture

The application follows a **clean layered architecture** with strict dependency rules:

```
UI (PyQt6)  →  Services  →  Repositories  →  Database models
                   ↓
             Infrastructure (PDF, WhatsApp, backups)
```

| Layer | Location | Responsibility |
|-------|----------|----------------|
| **UI** | `app/ui/` | Rendering, user input, message boxes |
| **Services** | `app/services/` | Business logic, validation, DTO conversion |
| **Repositories** | `app/repositories/` | Database queries via SQLAlchemy ORM |
| **Infrastructure** | `app/infrastructure/` | PDF generation, WhatsApp API, encryption, logging |
| **DTOs** | `app/dto/` | Immutable data transfer objects (`frozen=True` dataclasses) |
| **Models** | `app/models.py` | SQLAlchemy ORM model definitions |

Dependencies flow **downward only** — no layer imports from a layer above it.

---

## Tech Stack

- **Language:** Python 3.10+
- **GUI:** PyQt6
- **Database:** SQLite via SQLAlchemy ORM
- **PDF:** ReportLab
- **Excel:** openpyxl
- **WhatsApp:** Meta Cloud API (via `requests`)
- **Encryption:** `cryptography` (Fernet / PBKDF2)
- **Credentials:** `keyring` (Windows Credential Manager)
- **Build:** PyInstaller

---

## Quick Start

### Prerequisites

- Python 3.10 or later
- Windows 10/11 (for credential storage and PyInstaller builds)

### Installation

```bash
# Clone the repository
git clone https://github.com/Shiro-yaksha20/Billing-Management-System.git
cd Billing-Management-System

# Create a virtual environment
python -m venv venv
venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run the application
python main.py
```

### First-Time Setup

1. Launch the app and navigate to **Settings**.
2. Fill in your business name, address, phone, and optional GST/Instagram.
3. Add your **staff members** and **services** (or import services from a CSV).
4. Optionally configure **WhatsApp** under the Integrations tab.

### Where your data is

The Windows download keeps the database, receipts, backups and logs in `%LOCALAPPDATA%\SalonBillingSystem`. Run from source, they are in the project folder. Set `BILLING_DATA_DIR` to use another folder. Settings > Advanced shows the current one.

> [!WARNING]
> Versions 3.0.2 and earlier of the Windows download **lose their data when closed**. Use 3.1.0 or later.

### WhatsApp

WhatsApp delivers ordinary messages only to customers who wrote to you in the last 24 hours ([Meta's rule](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages)). To send receipts to everyone, make a message template in WhatsApp Manager with a document header and three body values (customer, business, total). Once Meta approves it, put its name under Settings > Integrations.

---

## Building from Source

```bash
pip install -r requirements.txt
pyinstaller SalonBillingSystem.spec
```

The executable will be in `dist/SalonBillingSystem/`.

Alternatively, use the build script:

```bash
scripts\build_exe.bat
```

---

## Releases

Pre-built Windows executables are available on the [Releases](https://github.com/Shiro-yaksha20/Billing-Management-System/releases) page.

Each release includes:
- **`SalonBillingSystem-vX.Y.Z.zip`** — ready-to-run Windows executable
- **Source code** (zip and tar.gz)

GitHub Actions builds a release when a new version number reaches `master`.

### Creating a New Release

```bash
# 1. Bump the version in app/__init__.py and update CHANGELOG.md
# 2. Commit and push
git add -A
git commit -m "chore: bump version to vX.Y.Z"
git push origin master
```

GitHub Actions runs the tests, builds the `.exe`, checks that it keeps its data, and publishes the release with its tag. The notes come from that version's section in `CHANGELOG.md`. A version that is already released is not released again.

---

## Project Structure

```
├── app/
│   ├── ui/                  # PyQt6 views and dialogs
│   ├── services/            # Business logic layer
│   ├── repositories/        # Data access layer
│   ├── infrastructure/      # PDF, WhatsApp, encryption, logging
│   ├── dto/                 # Immutable data transfer objects
│   ├── exceptions/          # Custom exception types
│   ├── models.py            # SQLAlchemy ORM models
│   ├── constants.py         # App-wide constants
│   ├── csv_service_importer.py
│   ├── migrate_*.py         # Database migration scripts
├── tests/
│   ├── unit/                # Isolated unit tests
│   ├── integration/         # Database integration tests
│   ├── e2e/                 # End-to-end workflow tests
├── scripts/                 # Build utilities
├── docs/                    # CSV import guide, screenshots, old notes
├── main.py                  # Application entry point
├── requirements.txt         # Production dependencies
├── requirements-dev.txt     # Development dependencies
├── pyproject.toml           # Tool configuration
└── SalonBillingSystem.spec  # PyInstaller build spec
```

---

## Testing

```bash
# Install dev dependencies
pip install -r requirements-dev.txt

# Run all tests
python -m pytest

# Run with coverage
python -m pytest --cov=app --cov-report=term-missing
```

**Current status:** 547 automated tests, run on Linux and Windows. On Windows, every push also builds the app, starts it twice and checks that its data is still there.

---

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines on how to get started.

---

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.

The ready-to-run Windows download also contains PyQt6, which is under the GPL. That download as a whole is distributed under the [GPL, version 3](licenses/GPL-3.0.txt). [More about the licences](licenses/README.txt).

---

## Acknowledgements

- [PyQt6](https://www.riverbankcomputing.com/software/pyqt/) — GUI framework
- [SQLAlchemy](https://www.sqlalchemy.org/) — ORM
- [ReportLab](https://www.reportlab.com/) — PDF generation
- [Meta WhatsApp Cloud API](https://developers.facebook.com/docs/whatsapp/cloud-api) — Messaging
