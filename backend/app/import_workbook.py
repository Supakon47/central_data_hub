"""Read-only XLSX importer for the local pilot dataset."""

import argparse
import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import openpyxl
from sqlalchemy import select

from .config import IMAGE_STORAGE_DIR
from .database import SessionLocal
from .db_upgrade import upgrade_database
from .embedded_images import extract_embedded_images
from .models import DataQualityIssue, DataSource, Record, RecordImage, SyncRun
from .normalization import (
    SHEET_LOCATION_KEY,
    clean_multiline_text,
    clean_text,
    normalise_header,
    normalise_image_url,
)
from .services.movements import detach_movements

FIELD_ALIASES = {
    "registration_no": ("เลขทะเบียน", "ทะเบียน", "เลขวัตถุ", "เลขประจำวัตถุ", "."),
    "previous_registration_no": ("เลขทะเบียนเดิม", "เลขเดิม"),
    "title_description": ("รายการ", "ชื่อ", "ชื่อวัตถุ", "ชื่อโบราณวัตถุ", "รายละเอียด"),
    "dimensions_text": ("ขนาด ซ.ม.", "ขนาด"),
    "material": ("ชนิด", "วัสดุ"),
    "period": ("อายุสมัย", "ยุคสมัย/ศิลปะ"),
    "provenance": ("ประวัติที่มา", "ประวัติ"),
    "image_url": ("รูปภาพ", "รูป", "รูปถ่าย", "image_url", "ลิงก์รูปภาพ", "URL รูปภาพ"),
    "status_data_check": ("การตรวจสอบข้อมูล",),
    "status_photographed": ("การถ่ายภาพแล้ว",),
    "status_antique": ("การลงระบบ Antique",),
    "status_storage": ("การส่งขึ้นห้องคลัง",),
}

# This value is not displayed as an artefact registration number. It is a
# source-owned, immutable row identifier used only to preserve identity when
# staff sort or move rows in an approved tab.
STABLE_ROW_ID_ALIASES = ("record_id", "Record ID", "รหัสประจำรายการ", "รหัสรายการ")
MAX_STABLE_ROW_ID_LENGTH = 220


@dataclass(frozen=True)
class TabularSheet:
    """A normalised view of one approved spreadsheet tab.

    `rows` includes the header as its first row.  This keeps Excel and Google
    Sheets on the same validation and idempotent-import path.

    The optional rules below are used by import profiles; with their defaults
    a sheet is imported exactly as before.
    """

    name: str
    rows: Iterable[list[object] | tuple[object, ...]]
    header_row_number: int = 1
    source_url: str | None = None
    embedded_image_urls_by_row: dict[int, str] = field(default_factory=dict)
    # Rows whose photo cell holds several pictures: all of them, in order (first = main image).
    embedded_gallery_by_row: dict[int, list[str]] = field(default_factory=dict)
    # Skip rows with neither a registration number nor a name (e.g. a column of
    # running numbers filled far below the data), and total rows.
    skip_unidentified_rows: bool = False
    # Stop reading after this many empty rows in a row (formatting that runs to
    # the last row of the sheet). None reads every row.
    max_consecutive_blank_rows: int | None = None
    # Location for rows that have none, when the sheet itself is a place
    # (e.g. a sheet named "นอกชั้น").
    default_location: str | None = None


# Rows whose registration cell starts with one of these are totals, not objects.
SUMMARY_ROW_PREFIXES = ("จำนวน", "รวม")


def row_is_unidentified(payload: dict) -> bool:
    return not payload["registration_no"] and not payload["title_description"]


def row_is_summary(payload: dict) -> bool:
    return bool(payload["registration_no"]) and payload["registration_no"].startswith(SUMMARY_ROW_PREFIXES)


def first_value(row: list[object], indexes: dict[str, int], aliases: tuple[str, ...], multiline: bool = False):
    for alias in aliases:
        index = indexes.get(alias)
        if index is not None and index < len(row):
            return clean_multiline_text(row[index]) if multiline else clean_text(row[index])
    return None


def stable_row_key(row: list[object], indexes: dict[str, int], row_number: int) -> tuple[str, str | None]:
    """Return an immutable source key when a sheet supplies `record_id`.

    Existing sources without the optional column retain their current
    row-based identity so this change is backwards compatible.
    """
    stable_id = first_value(row, indexes, STABLE_ROW_ID_ALIASES)
    if stable_id and len(stable_id) <= MAX_STABLE_ROW_ID_LENGTH:
        return f"id-{stable_id}", stable_id
    return f"row-{row_number}", None


EMBEDDED_GALLERY_ORIGIN = "xlsx_embedded"
# Older imports flagged cells with several pictures instead of keeping them all.
MULTIPLE_IMAGES_CODE = "MULTIPLE_EMBEDDED_IMAGES"


def sync_embedded_gallery(session, record: Record, urls: list[str]) -> None:
    """Make the record's gallery match the pictures in its photo cell.

    Only gallery rows this importer created are touched; manual uploads and
    Image Bridge pictures stay. The files are already written by the extractor.
    """
    existing = {
        image.remote_file_id: image for image in session.scalars(select(RecordImage).where(
            RecordImage.record_id == record.id,
            RecordImage.origin == EMBEDDED_GALLERY_ORIGIN,
        ))
    }
    for position, url in enumerate(urls, start=1):
        image = existing.pop(str(position), None)
        if image is None:
            image = RecordImage(record_id=record.id, origin=EMBEDDED_GALLERY_ORIGIN, remote_file_id=str(position))
            session.add(image)
        image.source_id = record.source_id
        image.source_sheet = record.source_sheet
        image.image_url = url
        image.storage_path = url.removeprefix("/media/")
        image.position = position
    for image in existing.values():
        session.delete(image)
    if urls or record.image_url:
        # Every picture is now shown, so the old "several pictures, not matched" flag no longer applies.
        for issue in session.scalars(select(DataQualityIssue).where(
            DataQualityIssue.record_id == record.id,
            DataQualityIssue.code == MULTIPLE_IMAGES_CODE,
            DataQualityIssue.is_resolved.is_(False),
        )):
            issue.is_resolved = True


def add_row_issue(session, record: Record, code: str, message: str) -> None:
    """Flag a problem on an imported row once: re-importing the same file must not repeat open issues."""
    already_open = session.scalar(select(DataQualityIssue.id).where(
        DataQualityIssue.record_id == record.id,
        DataQualityIssue.code == code,
        DataQualityIssue.is_resolved.is_(False),
    ))
    if already_open is None:
        session.add(DataQualityIssue(
            source_id=record.source_id,
            record_id=record.id,
            source_sheet=record.source_sheet,
            source_row_number=record.source_row_number,
            severity="warning",
            code=code,
            message=message,
        ))


def is_cell_image_formula(value: object) -> bool:
    """WPS Office leaves =DISPIMG("ID_...",1) as a picture cell's text; the picture is imported instead."""
    return isinstance(value, str) and value.lstrip().upper().startswith(("=DISPIMG(", "=_XLFN.DISPIMG("))


def canonical_payload(row: list[object], headers: list[str]) -> tuple[dict, dict]:
    indexes = {header: index for index, header in enumerate(headers) if header}
    raw_data = {
        headers[index] or f"column_{index + 1}": clean_multiline_text(value)
        for index, value in enumerate(row)
        if value not in (None, "") and not is_cell_image_formula(value)
    }
    payload = {
        "registration_no": first_value(row, indexes, FIELD_ALIASES["registration_no"]),
        "previous_registration_no": first_value(row, indexes, FIELD_ALIASES["previous_registration_no"]),
        "title_description": first_value(row, indexes, FIELD_ALIASES["title_description"], multiline=True),
        "dimensions_text": first_value(row, indexes, FIELD_ALIASES["dimensions_text"], multiline=True),
        "material": first_value(row, indexes, FIELD_ALIASES["material"]),
        "period": first_value(row, indexes, FIELD_ALIASES["period"], multiline=True),
        "provenance": first_value(row, indexes, FIELD_ALIASES["provenance"], multiline=True),
        "image_url": first_value(row, indexes, FIELD_ALIASES["image_url"]),
        "status_data_check": first_value(row, indexes, FIELD_ALIASES["status_data_check"]),
        "status_photographed": first_value(row, indexes, FIELD_ALIASES["status_photographed"]),
        "status_antique": first_value(row, indexes, FIELD_ALIASES["status_antique"]),
        "status_storage": first_value(row, indexes, FIELD_ALIASES["status_storage"]),
    }
    payload["image_url"] = normalise_image_url(payload["image_url"])
    return payload, raw_data


def sync_tabular_sheets(
    session,
    source: DataSource,
    sheets: Iterable[TabularSheet],
    run_message: str,
    reconcile_missing: bool = False,
) -> dict:
    """Validate and upsert approved tabular data into one source.

    The row identity is source + sheet + original row number.  Repeating an
    unchanged sync only increments `skipped`; it does not create new records.
    When `reconcile_missing` is true, rows that were previously imported from
    a successfully validated tab but no longer exist there are removed from the
    central copy. This is intentionally opt-in so an Excel import never
    deletes records merely because a workbook was imported partially.
    """
    run = SyncRun(source_id=source.id, status="running")
    session.add(run)
    session.flush()
    known_aliases = {alias for aliases in FIELD_ALIASES.values() for alias in aliases}
    removed_count = 0
    # Records that already have a cell gallery or an old "several pictures" flag: only
    # they (and rows with several pictures now) need their gallery checked, not every row.
    gallery_record_ids = set(session.scalars(select(RecordImage.record_id).where(
        RecordImage.source_id == source.id,
        RecordImage.origin == EMBEDDED_GALLERY_ORIGIN,
    )))
    gallery_record_ids |= set(session.scalars(select(DataQualityIssue.record_id).where(
        DataQualityIssue.source_id == source.id,
        DataQualityIssue.code == MULTIPLE_IMAGES_CODE,
        DataQualityIssue.is_resolved.is_(False),
    )))
    sheet_reports = []

    for sheet in sheets:
        rows = iter(sheet.rows)
        first_row = next(rows, None)
        if first_row is None:
            continue
        headers = [normalise_header(value) for value in first_row]
        if not set(headers).intersection(known_aliases):
            run.error_count += 1
            session.add(DataQualityIssue(
                source_id=source.id,
                source_sheet=sheet.name,
                severity="error",
                code="UNRECOGNISED_HEADERS",
                message="ไม่พบหัวตารางที่ระบบรู้จัก จึงข้ามชีตนี้",
            ))
            sheet_reports.append({"sheet": sheet.name, "status": "unrecognised_headers"})
            continue

        indexes = {header: index for index, header in enumerate(headers) if header}
        observed_row_keys: set[str] = set()
        seen_stable_ids: set[str] = set()
        identity_error = False
        before = (run.rows_read, run.rows_inserted, run.rows_updated, run.rows_skipped, run.error_count)
        report = {"sheet": sheet.name, "status": "imported", "unidentified_rows": 0, "summary_rows": 0,
                  "last_row": sheet.header_row_number, "stopped_early": False}
        blank_streak = 0
        for row_number, values in enumerate(rows, start=sheet.header_row_number + 1):
            row = list(values)
            if not any(value not in (None, "") for value in row):
                blank_streak += 1
                if sheet.max_consecutive_blank_rows and blank_streak >= sheet.max_consecutive_blank_rows:
                    report["stopped_early"] = True
                    break
                continue
            blank_streak = 0
            report["last_row"] = row_number
            if sheet.skip_unidentified_rows:
                payload, _ = canonical_payload(row, headers)
                if row_is_unidentified(payload):
                    report["unidentified_rows"] += 1
                    continue
                if row_is_summary(payload):
                    report["summary_rows"] += 1
                    continue
            run.rows_read += 1
            row_key, stable_id = stable_row_key(row, indexes, row_number)
            if stable_id and stable_id in seen_stable_ids:
                run.error_count += 1
                identity_error = True
                session.add(DataQualityIssue(
                    source_id=source.id,
                    source_sheet=sheet.name,
                    source_row_number=row_number,
                    severity="error",
                    code="DUPLICATE_STABLE_ROW_ID",
                    message=f"พบ record_id ซ้ำ ({stable_id}) จึงข้ามแถวนี้เพื่อไม่ให้ทับข้อมูล",
                ))
                continue
            if stable_id:
                seen_stable_ids.add(stable_id)
            payload, raw_data = canonical_payload(row, headers)
            if sheet.default_location:
                raw_data[SHEET_LOCATION_KEY] = sheet.default_location
            embedded_image_url = sheet.embedded_image_urls_by_row.get(row_number)
            if embedded_image_url:
                payload["image_url"] = embedded_image_url
                raw_data["_embedded_image_url"] = embedded_image_url
            raw_json = json.dumps(raw_data, ensure_ascii=False, sort_keys=True)
            raw_hash = hashlib.sha256(raw_json.encode("utf-8")).hexdigest()
            observed_row_keys.add(row_key)
            record = session.scalar(select(Record).where(
                Record.source_id == source.id,
                Record.source_sheet == sheet.name,
                Record.source_row_key == row_key,
            ))
            # During adoption of record_id, retain the existing central record
            # for the same row instead of creating a duplicate just because
            # its source key changed from row-12 to id-ARCH-00012.
            if record is None and stable_id:
                record = session.scalar(select(Record).where(
                    Record.source_id == source.id,
                    Record.source_sheet == sheet.name,
                    Record.source_row_key == f"row-{row_number}",
                ))
            # A central image uploaded by an administrator is retained when
            # the source sheet itself has no image URL. This lets Google Sheets
            # remain a metadata source while the system builds an image corpus
            # for later AI search.
            if record is not None and not payload["image_url"]:
                manual_image_url = clean_text((record.raw_data or {}).get("_manual_image_url"))
                if manual_image_url:
                    payload["image_url"] = manual_image_url
                    raw_data["_manual_image_url"] = manual_image_url
            if record is not None and record.raw_hash == raw_hash:
                run.rows_skipped += 1
                # The content can be unchanged even when staff sorted the
                # sheet. Keep the traceability fields current without
                # treating that as a content update.
                record.source_row_number = row_number
                record.source_row_key = row_key
                record.source_url = sheet.source_url
                gallery = sheet.embedded_gallery_by_row.get(row_number, [])
                if gallery or record.id in gallery_record_ids:
                    sync_embedded_gallery(session, record, gallery)
                continue
            if record is None:
                record = Record(
                    source_id=source.id,
                    source_sheet=sheet.name,
                    source_row_number=row_number,
                    source_row_key=row_key,
                    source_url=sheet.source_url,
                    raw_hash=raw_hash,
                    raw_data=raw_data,
                    **payload,
                )
                session.add(record)
                session.flush()
                run.rows_inserted += 1
            else:
                for field, value in payload.items():
                    setattr(record, field, value)
                record.source_row_number = row_number
                record.source_row_key = row_key
                record.source_url = sheet.source_url
                record.raw_hash = raw_hash
                record.raw_data = raw_data
                run.rows_updated += 1

            if not payload["registration_no"]:
                run.error_count += 1
                add_row_issue(session, record, "MISSING_REGISTRATION_NO", "แถวนี้ไม่มีเลขทะเบียน")
            gallery = sheet.embedded_gallery_by_row.get(row_number, [])
            if gallery or record.id in gallery_record_ids:
                sync_embedded_gallery(session, record, gallery)

        after = (run.rows_read, run.rows_inserted, run.rows_updated, run.rows_skipped, run.error_count)
        for name, start, end in zip(("rows_read", "inserted", "updated", "unchanged", "issues"), before, after,
                                    strict=True):
            report[name] = end - start
        sheet_reports.append(report)

        # A duplicate record_id makes it ambiguous which original record was
        # removed. Keep the previous central copy intact until staff fix the
        # conflicting IDs in the source sheet.
        if reconcile_missing and not identity_error:
            stale_statement = select(Record).where(
                Record.source_id == source.id,
                Record.source_sheet == sheet.name,
            )
            if observed_row_keys:
                stale_statement = stale_statement.where(Record.source_row_key.not_in(observed_row_keys))
            stale_records = session.scalars(stale_statement).all()
            for stale_record in stale_records:
                # Preserve data-quality history while allowing the imported
                # record to disappear with its source row.
                for issue in session.scalars(select(DataQualityIssue).where(
                    DataQualityIssue.record_id == stale_record.id
                )).all():
                    issue.record_id = None
                detach_movements(session, stale_record.id)
                session.delete(stale_record)
                removed_count += 1

    run.status = "completed"
    run.completed_at = datetime.now(UTC)
    run.message = (
        f"{run_message}; removed stale records: {removed_count}"
        if reconcile_missing else run_message
    )
    return {
        "run_id": run.id,
        "rows_read": run.rows_read,
        "inserted": run.rows_inserted,
        "updated": run.rows_updated,
        "skipped": run.rows_skipped,
        "deleted": removed_count,
        "errors": run.error_count,
        "sheets": sheet_reports,
    }


def import_xlsx(path: str, source_name: str = "บัญชีเดินทุ่ง (ต้นแบบ)") -> dict:
    upgrade_database()
    workbook_path = Path(path).resolve()
    if not workbook_path.is_file() or workbook_path.suffix.lower() != ".xlsx":
        raise ValueError("ระบุไฟล์ .xlsx ที่มีอยู่จริง")

    workbook = openpyxl.load_workbook(workbook_path, read_only=True, data_only=True)
    session = SessionLocal()
    try:
        source = session.scalar(select(DataSource).where(DataSource.name == source_name))
        if source is None:
            source = DataSource(
                name=source_name,
                owner_name="ยังไม่ระบุ",
                description="ข้อมูลทดลองจากไฟล์ Excel เพื่อทดสอบ Data Explorer และ Dashboard",
                connection_type="xlsx_import",
                external_id=str(workbook_path),
                classification="internal",
            )
            session.add(source)
            session.flush()

        photo_columns_by_sheet = {}
        for worksheet in workbook.worksheets:
            header_row = next(worksheet.iter_rows(values_only=True), None) or ()
            for index, value in enumerate(header_row):
                if normalise_header(value) == "รูปภาพ":
                    photo_columns_by_sheet[worksheet.title] = index
                    break
        embedded_images = extract_embedded_images(
            workbook_path, source_name, photo_columns_by_sheet, IMAGE_STORAGE_DIR
        )
        sheets = [
            TabularSheet(
                name=worksheet.title,
                rows=worksheet.iter_rows(values_only=True),
                embedded_image_urls_by_row=embedded_images.urls_by_sheet_row.get(worksheet.title, {}),
                embedded_gallery_by_row=embedded_images.galleries_by_sheet_row.get(worksheet.title, {}),
            )
            for worksheet in workbook.worksheets
        ]
        gallery_rows = sum(len(rows) for rows in embedded_images.galleries_by_sheet_row.values())
        import_message = (
            f"Imported from {workbook_path.name}; "
            f"embedded images exported: {embedded_images.exported_count}; "
            f"rows with several pictures: {gallery_rows}"
        )
        result = sync_tabular_sheets(
            session,
            source,
            sheets,
            import_message,
        )
        result["embedded_images_exported"] = embedded_images.exported_count
        result["embedded_image_gallery_rows"] = gallery_rows
        session.commit()
        return result
    except Exception as error:
        session.rollback()
        raise RuntimeError(f"การนำเข้าล้มเหลว: {error}") from error
    finally:
        session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import an XLSX file into Central Data Hub")
    parser.add_argument("path", help="absolute or relative path to .xlsx")
    parser.add_argument("--source-name", default="บัญชีเดินทุ่ง (ต้นแบบ)")
    args = parser.parse_args()
    print(json.dumps(import_xlsx(args.path, args.source_name), ensure_ascii=False, indent=2))
