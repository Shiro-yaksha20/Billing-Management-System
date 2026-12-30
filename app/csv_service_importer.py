"""
CSV Service Import Utility

Imports services from CSV file with columns:
- category
- service_name
- variant
- display_name
- price
- notes

Usage:
    from app.csv_service_importer import import_services_from_csv
    import_services_from_csv('path/to/services.csv')
"""

from __future__ import annotations

import csv
import io
import os
import shutil
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .constants import BACKUP_DIR, MAX_IMPORT_ERRORS
from .infrastructure.logging import logger
from .repositories.service_repository import ServiceRepository


def import_services_from_csv(
    csv_file_path: str,
    service_repo: ServiceRepository,
    clear_existing: bool = False,
    deactivate_existing: bool = False,
) -> dict:
    """Import services from CSV file."""
    results = {
        "success": False,
        "imported": 0,
        "skipped": 0,
        "updated": 0,
        "errors": [],
        "cleared": 0,
        "deactivated": 0,
    }

    if not Path(csv_file_path).exists():
        results["errors"].append(f"File not found: {csv_file_path}")
        return results

    # Read the whole file before touching the price list: a bad file must change nothing.
    try:
        rows = _read_rows(csv_file_path, results)
    except (OSError, UnicodeError, csv.Error) as exc:
        results["errors"].append(f"Could not read the file: {exc}")
        logger.error("CSV import failed: %s", exc, exc_info=True)
        return results
    if len(results["errors"]) > MAX_IMPORT_ERRORS:
        results["errors"].insert(0, "Import aborted: too many errors")
        return results
    if not rows:
        if not results["errors"]:
            results["errors"].append("The file has no services in it.")
        return results

    try:
        with service_repo.session_context() as db:
            if clear_existing:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_file = str(BACKUP_DIR / f"backup_services_{timestamp}.csv")
                if not export_services_to_csv(backup_file, service_repo, active_only=False):
                    results["errors"].append("Backup failed prior to clearing existing services")
                    return results
                results["cleared"] = service_repo.delete_all(db=db)
                logger.warning("DELETED %s existing services - backup at %s", results["cleared"], backup_file)
            elif deactivate_existing:
                results["deactivated"] = service_repo.deactivate_all(db=db)
                logger.info("Deactivated %s existing services.", results["deactivated"])

            for row in rows:
                if service_repo.upsert_from_import(**row, active=True, db=db):
                    results["updated"] += 1
                else:
                    results["imported"] += 1
                db.flush()

        results["success"] = len(results["errors"]) == 0
        logger.info(
            "CSV import completed: %s imported, %s updated, %s skipped",
            results["imported"],
            results["updated"],
            results["skipped"],
        )
    except Exception as exc:
        results.update(imported=0, updated=0, cleared=0, deactivated=0)
        results["errors"].append(f"Fatal error: {str(exc)}")
        logger.error("CSV import failed: %s", exc, exc_info=True)

    return results


def _read_rows(csv_file_path: str, results: dict) -> list[dict]:
    """Return the usable rows, and note the others in results."""
    raw = Path(csv_file_path).read_bytes()
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw.decode("cp1252")  # what Excel's plain "CSV" writes on Windows
    first_line = content.split("\n", 1)[0]
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO(content, newline=""), delimiter=delimiter)

    required_cols = {"category", "service_name", "display_name", "price"}
    reader.fieldnames = [(name or "").strip().lower() for name in reader.fieldnames or []]
    missing = required_cols - set(reader.fieldnames)
    if missing:
        results["errors"].append(f"Missing required columns: {', '.join(sorted(missing))}")
        return []

    rows = []
    for row_num, row in enumerate(reader, start=2):
        values = {name: (row.get(name) or "").strip() for name in (*required_cols, "variant", "notes")}
        error = None
        price = None
        if not values["display_name"] or not values["service_name"]:
            error = f"Row {row_num}: Missing service_name/display_name"
        elif values["price"]:
            try:
                price = Decimal(values["price"].replace(",", "").lstrip("\u20b9$ ").strip())
            except InvalidOperation:
                price = Decimal("-1")
            if not price.is_finite() or price < 0:
                error = f"Row {row_num}: Invalid price '{values['price']}'"
        if error:
            results["errors"].append(error)
            results["skipped"] += 1
            continue
        rows.append(
            {
                "display_name": values["display_name"],
                "name": values["service_name"],
                "category": values["category"] or None,
                "variant": values["variant"] or None,
                "price": price,
                "notes": values["notes"] or None,
            }
        )
    return rows


def export_services_to_csv(
    csv_file_path: str,
    service_repo: ServiceRepository,
    active_only: bool = False,
) -> bool:
    """Export all services to CSV file."""
    try:
        output_path = Path(csv_file_path)
        if output_path.exists():
            logger.warning("Overwriting existing file: %s", csv_file_path)
        if not output_path.parent.exists():
            output_path.parent.mkdir(parents=True, exist_ok=True)
        if not os.access(output_path.parent, os.W_OK):
            raise PermissionError(f"Cannot write to directory: {output_path.parent}")

        services = list(service_repo.list_for_export(active_only=active_only))
        service_count = len(services)

        temp_file = str(output_path) + ".tmp"
        try:
            with open(temp_file, "w", newline="", encoding="utf-8-sig") as file_handle:
                writer = csv.writer(file_handle)
                writer.writerow(
                    ["category", "service_name", "variant", "display_name", "price", "notes"]
                )
                for service in services:
                    writer.writerow(
                        [
                            service.category or "",
                            service.name,
                            service.variant or "",
                            service.display_name or service.name,
                            str(service.price) if service.price is not None else "",
                            service.notes or "",
                        ]
                    )
            shutil.move(temp_file, output_path)
            logger.info("Exported %s services to %s", service_count, csv_file_path)
            return True
        finally:
            if os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                except Exception:
                    pass

    except Exception as exc:
        logger.error("Export failed: %s", exc, exc_info=True)
        return False
