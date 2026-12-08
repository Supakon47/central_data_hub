"""Pictures embedded in workbooks: WPS Office cell images (=DISPIMG), several pictures in one cell, galleries."""

import zipfile
from pathlib import Path

from sqlalchemy import select

from app.embedded_images import extract_embedded_images
from app.import_workbook import TabularSheet, canonical_payload, sync_tabular_sheets
from app.models import DataQualityIssue, DataSource, Record, RecordImage

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
DRAWING_MAIN = "http://schemas.openxmlformats.org/drawingml/2006/main"


def picture(label: str) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + label.encode()


def _cell(reference: str, image_id: str) -> str:
    formula = f'_xlfn.DISPIMG("{image_id}",1)'
    return f'<c r="{reference}" t="str"><f>{formula}</f><v>={formula[6:]}</v></c>'


def _workbook(
    path: Path,
    media: dict[str, bytes],
    cells: list[str] = (),
    cell_pictures: dict[str, str] | None = None,
    floating: list[tuple[int, int, str]] = (),
) -> Path:
    """A minimal workbook with one sheet "F2-4".

    ``cell_pictures`` maps a WPS picture id to a media file (pictures placed in cells);
    ``floating`` lists ``(column, zero-based row, media file)`` pictures drawn over cells.
    """
    cell_pictures = cell_pictures or {}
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
                             f'xmlns:xdr="{XDR}" xmlns:a="{DRAWING_MAIN}" xmlns:r="{REL}">' + "".join(
                                 f'<etc:cellImage><xdr:pic><xdr:nvPicPr><xdr:cNvPr id="{index}" name="{name}"/>'
                                 f'</xdr:nvPicPr><xdr:blipFill><a:blip r:embed="rId{index}"/></xdr:blipFill>'
                                 '</xdr:pic></etc:cellImage>'
                                 for index, name in enumerate(cell_pictures, start=1)
                             ) + "</etc:cellImages>",
        "xl/_rels/cellimages.xml.rels": f'<Relationships xmlns="{PKG}">' + "".join(
            f'<Relationship Id="rId{index}" Type="{REL}/image" Target="media/{target}"/>'
            for index, target in enumerate(cell_pictures.values(), start=1)
        ) + "</Relationships>",
    }
    if floating:
        files["xl/worksheets/_rels/sheet1.xml.rels"] = (
            f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" Type="{REL}/drawing" '
            'Target="../drawings/drawing1.xml"/></Relationships>'
        )
        drawing_open = f'<xdr:wsDr xmlns:xdr="{XDR}" xmlns:a="{DRAWING_MAIN}" xmlns:r="{REL}">'
        files["xl/drawings/drawing1.xml"] = drawing_open + "".join(
            f'<xdr:oneCellAnchor><xdr:from><xdr:col>{column}</xdr:col><xdr:colOff>0</xdr:colOff>'
            f'<xdr:row>{row}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
            f'<xdr:pic><xdr:blipFill><a:blip r:embed="rId{index}"/></xdr:blipFill></xdr:pic></xdr:oneCellAnchor>'
            for index, (column, row, _) in enumerate(floating, start=1)
        ) + "</xdr:wsDr>"
        files["xl/drawings/_rels/drawing1.xml.rels"] = f'<Relationships xmlns="{PKG}">' + "".join(
            f'<Relationship Id="rId{index}" Type="{REL}/image" Target="../media/{target}"/>'
            for index, (_, _, target) in enumerate(floating, start=1)
        ) + "</Relationships>"
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
        for name, content in media.items():
            archive.writestr(f"xl/media/{name}", content)
    return path


def test_wps_cell_image_is_exported_for_its_row(tmp_path):
    workbook = _workbook(tmp_path / "wood-2.xlsx", {"image1.png": picture("a")},
                         cells=[_cell("J2", "ID_A")], cell_pictures={"ID_A": "image1.png"})

    result = extract_embedded_images(workbook, "ไม้ 2", {"F2-4": 9}, tmp_path / "images")

    url = result.urls_by_sheet_row["F2-4"][2]
    assert url.startswith("/media/") and url.endswith("/row-2.png")
    assert result.exported_count == 1
    assert not result.galleries_by_sheet_row.get("F2-4")
    assert next((tmp_path / "images").rglob("row-2.png")).read_bytes() == picture("a")


def test_wps_cell_image_outside_photo_column_or_unknown_is_ignored(tmp_path):
    workbook = _workbook(tmp_path / "wood-2.xlsx", {"image1.png": picture("a")},
                         cells=[_cell("C2", "ID_A"), _cell("J2", "ID_MISSING")],
                         cell_pictures={"ID_A": "image1.png"})

    result = extract_embedded_images(workbook, "ไม้ 2", {"F2-4": 9}, tmp_path / "images")

    assert result.exported_count == 0
    assert not result.urls_by_sheet_row.get("F2-4")


def test_every_picture_in_one_cell_is_kept_in_order(tmp_path):
    # A picture placed in the cell, then two drawn over it: three sides of one object.
    workbook = _workbook(
        tmp_path / "wood-2.xlsx",
        {"front.png": picture("front"), "side.png": picture("side"), "back.png": picture("back")},
        cells=[_cell("J2", "ID_FRONT")], cell_pictures={"ID_FRONT": "front.png"},
        floating=[(9, 1, "side.png"), (9, 1, "back.png"), (3, 1, "side.png")],
    )

    result = extract_embedded_images(workbook, "ไม้ 2", {"F2-4": 9}, tmp_path / "images")

    gallery = result.galleries_by_sheet_row["F2-4"][2]
    assert [url.rsplit("/", 1)[1] for url in gallery] == ["row-2.png", "row-2-2.png", "row-2-3.png"]
    assert result.urls_by_sheet_row["F2-4"][2] == gallery[0]
    contents = [next((tmp_path / "images").rglob(url.rsplit("/", 1)[1])).read_bytes() for url in gallery]
    assert contents == [picture("front"), picture("side"), picture("back")]
    assert result.exported_count == 3


def test_the_same_picture_twice_in_a_cell_is_kept_once(tmp_path):
    workbook = _workbook(
        tmp_path / "wood-2.xlsx",
        {"a.png": picture("same"), "b.png": picture("same")},
        floating=[(9, 1, "a.png"), (9, 1, "b.png")],
    )

    result = extract_embedded_images(workbook, "ไม้ 2", {"F2-4": 9}, tmp_path / "images")

    assert result.urls_by_sheet_row["F2-4"][2].endswith("/row-2.png")
    assert not result.galleries_by_sheet_row.get("F2-4")
    assert result.exported_count == 1


def test_dispimg_text_is_not_kept_as_record_data():
    _, raw_data = canonical_payload(
        ["99/139/2526", '=DISPIMG("ID_A",1)', "พระพุทธรูป"],
        ["เลขวัตถุ", "รูปภาพ", "ชื่อ"],
    )

    assert raw_data == {"เลขวัตถุ": "99/139/2526", "ชื่อ": "พระพุทธรูป"}


ROWS = [["เลขทะเบียน", "ชื่อ", "รูปภาพ"], ["99/1/2564", "พระพุทธรูป", None], [None, "ตะเกียง", None]]


def _import(session, source, gallery_by_row=None, image_urls=None):
    sheet = TabularSheet(
        name="F2-4",
        rows=[list(row) for row in ROWS],
        embedded_image_urls_by_row=image_urls or {},
        embedded_gallery_by_row=gallery_by_row or {},
    )
    sync_tabular_sheets(session, source, [sheet], "test import")
    session.commit()


def _source(session):
    source = DataSource(name="ห้องทดลอง", connection_type="xlsx_import", classification="internal")
    session.add(source)
    session.flush()
    return source


def test_importing_again_does_not_repeat_open_row_issues(session):
    source = _source(session)
    for _ in range(2):
        _import(session, source)

    codes = sorted(session.scalars(select(DataQualityIssue.code)))
    assert codes == ["MISSING_REGISTRATION_NO"]


def test_a_cell_gallery_follows_the_workbook(session):
    source = _source(session)
    urls = ["/media/s/k/row-2.png", "/media/s/k/row-2-2.png", "/media/s/k/row-2-3.png"]
    _import(session, source, {2: urls}, {2: urls[0]})
    record = session.scalar(select(Record).where(Record.source_row_number == 2))
    # A manual upload is not the importer's to remove.
    session.add(RecordImage(record_id=record.id, image_url="/media/manual/x.png", origin="manual", position=9))
    session.commit()

    def gallery():
        return list(session.scalars(select(RecordImage.image_url).where(RecordImage.record_id == record.id)
                                    .order_by(RecordImage.position)))

    assert gallery() == [*urls, "/media/manual/x.png"]
    assert record.image_url == urls[0]

    _import(session, source, {2: urls}, {2: urls[0]})  # unchanged: nothing duplicated
    assert gallery() == [*urls, "/media/manual/x.png"]

    _import(session, source, {}, {2: urls[0]})  # the cell now holds one picture
    assert gallery() == ["/media/manual/x.png"]


def test_an_old_several_pictures_flag_is_closed_once_the_pictures_are_shown(session):
    source = _source(session)
    _import(session, source)
    record = session.scalar(select(Record).where(Record.source_row_number == 2))
    session.add(DataQualityIssue(source_id=source.id, record_id=record.id, source_sheet="F2-4",
                                 source_row_number=2, severity="warning", code="MULTIPLE_EMBEDDED_IMAGES",
                                 message="old flag", is_resolved=False))
    session.commit()

    urls = ["/media/s/k/row-2.png", "/media/s/k/row-2-2.png"]
    _import(session, source, {2: urls}, {2: urls[0]})

    flag = session.scalar(select(DataQualityIssue).where(DataQualityIssue.code == "MULTIPLE_EMBEDDED_IMAGES"))
    assert flag.is_resolved is True


def test_the_record_list_sends_every_picture(session, client):
    source = _source(session)
    urls = ["/media/s/k/row-2.png", "/media/s/k/row-2-2.png"]
    _import(session, source, {2: urls}, {2: urls[0]})

    items = {item["registration_no"]: item for item in client.get("/api/records").json()["items"]}

    assert items["99/1/2564"]["image_urls"] == urls
    assert items[None]["image_urls"] == []
