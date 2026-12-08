"""Pictures embedded in workbooks: WPS Office cell images (=DISPIMG) alongside the existing readers."""

import zipfile
from pathlib import Path

from sqlalchemy import select

from app.embedded_images import extract_embedded_images
from app.import_workbook import TabularSheet, canonical_payload, sync_tabular_sheets
from app.models import DataQualityIssue, DataSource

PNG = b"\x89PNG\r\n\x1a\nfake-picture"
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"


def _cell(reference: str, image_id: str) -> str:
    formula = f'_xlfn.DISPIMG("{image_id}",1)'
    return f'<c r="{reference}" t="str"><f>{formula}</f><v>={formula[6:]}</v></c>'


def _wps_workbook(path: Path, cells: list[str], pictures: dict[str, str]) -> Path:
    """A minimal workbook saved the way WPS Office stores pictures placed in cells."""
    cell_images = "".join(
        f'<etc:cellImage><xdr:pic><xdr:nvPicPr><xdr:cNvPr id="{index}" name="{name}"/></xdr:nvPicPr>'
        f'<xdr:blipFill><a:blip r:embed="rId{index}"/></xdr:blipFill></xdr:pic></etc:cellImage>'
        for index, name in enumerate(pictures, start=1)
    )
    picture_rels = "".join(
        f'<Relationship Id="rId{index}" Type="{REL}/image" Target="media/{target}"/>'
        for index, target in enumerate(pictures.values(), start=1)
    )
    files = {
        "xl/workbook.xml": f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>'
                           '<sheet name="F2-4" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{PKG}">'
                                      f'<Relationship Id="rId1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/>'
                                      '<Relationship Id="rId2" Type="http://www.wps.cn/officeDocument/2020/cellImage" '
                                      'Target="cellimages.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{MAIN}"><sheetData>'
                                    f'<row r="2">{"".join(cells)}</row></sheetData></worksheet>',
        "xl/cellimages.xml": '<etc:cellImages xmlns:etc="http://www.wps.cn/officeDocument/2017/etCustomData" '
                             'xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
                             'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                             f'xmlns:r="{REL}">{cell_images}</etc:cellImages>',
        "xl/_rels/cellimages.xml.rels": f'<Relationships xmlns="{PKG}">{picture_rels}</Relationships>',
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
        for target in set(pictures.values()):
            archive.writestr(f"xl/media/{target}", PNG)
    return path


def test_wps_cell_image_is_exported_for_its_row(tmp_path):
    workbook = _wps_workbook(tmp_path / "wood-2.xlsx", [_cell("J2", "ID_A")], {"ID_A": "image1.png"})

    result = extract_embedded_images(workbook, "ไม้ 2", {"F2-4": 9}, tmp_path / "images")

    url = result.urls_by_sheet_row["F2-4"][2]
    assert url.startswith("/media/") and url.endswith("/row-2.png")
    assert result.exported_count == 1
    assert next((tmp_path / "images").rglob("row-2.png")).read_bytes() == PNG


def test_wps_cell_image_outside_photo_column_or_unknown_is_ignored(tmp_path):
    workbook = _wps_workbook(
        tmp_path / "wood-2.xlsx",
        [_cell("C2", "ID_A"), _cell("J2", "ID_MISSING")],
        {"ID_A": "image1.png"},
    )

    result = extract_embedded_images(workbook, "ไม้ 2", {"F2-4": 9}, tmp_path / "images")

    assert result.exported_count == 0
    assert not result.urls_by_sheet_row.get("F2-4")


def test_dispimg_text_is_not_kept_as_record_data():
    _, raw_data = canonical_payload(
        ["99/139/2526", '=DISPIMG("ID_A",1)', "พระพุทธรูป"],
        ["เลขวัตถุ", "รูปภาพ", "ชื่อ"],
    )

    assert raw_data == {"เลขวัตถุ": "99/139/2526", "ชื่อ": "พระพุทธรูป"}


def test_importing_again_does_not_repeat_open_row_issues(session):
    source = DataSource(name="ห้องทดลอง", connection_type="xlsx_import", classification="internal")
    session.add(source)
    session.flush()
    rows = [["เลขทะเบียน", "ชื่อ", "รูปภาพ"], ["99/1/2564", "พระพุทธรูป", None], [None, "ตะเกียง", None]]

    for _ in range(2):
        sheet = TabularSheet(name="F2-4", rows=[list(row) for row in rows], duplicate_embedded_image_rows={2})
        sync_tabular_sheets(session, source, [sheet], "test import")
        session.commit()

    codes = sorted(session.scalars(select(DataQualityIssue.code)))
    assert codes == ["MISSING_REGISTRATION_NO", "MULTIPLE_EMBEDDED_IMAGES"]
