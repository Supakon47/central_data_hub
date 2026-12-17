"""Record search filters and the curated material/period/object groups behind them.

Source values are never altered: spelling variants are only tolerated while
matching and displaying.
"""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import Select, and_, func, not_, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from ..models import Record

UNSPECIFIED = "ไม่ระบุ"
# The statuses that count as done for each follow-up list. A record is followed up only when
# its status is written down and is not one of these: a blank status says nothing about the work,
# and counting blanks made every list hold nearly every record.
ATTENTION_STATUS_FIELDS = {
    "data_check": (Record.status_data_check, ("ตรวจสอบแล้ว",)),
    "photographed": (Record.status_photographed, ("ถ่ายภาพแล้ว",)),
    "antique": (Record.status_antique, ("ลงระบบแล้ว",)),
    # The register writes "ส่งขึ้นห้องคลัง" for done; the edit form offers "ส่งขึ้นห้องคลังแล้ว".
    "storage": (Record.status_storage, ("ส่งขึ้นห้องคลังแล้ว", "ส่งขึ้นห้องคลัง")),
}

MATERIAL_DISPLAY_ALIASES = {
    "หิo": "หิน",
    "หิิน": "หิน",
    "เหล็็ก": "เหล็ก",
    "สำริิด": "สำริด",
    "สําริด": "สำริด",
    "ดิินเผา": "ดินเผา",
    "ดิีบุก โลหะ": "ดีบุก โลหะ",
    "โลหะ ไม้้": "โลหะไม้",
    "ดินเผา เคลือบ": "ดินเผาเคลือบ",
    "โลหะ ไม้": "โลหะไม้",
    "เหล็ก ไม้": "เหล็กไม้",
    "ปูน ปลาสเตอร์": "ปูนปลาสเตอร์",
    "หิน ทรายแดง": "หินทรายแดง",
    "หินทราย แดง": "หินทรายแดง",
    "ทอง เหลือง": "ทองเหลือง",
    "โลหะ งา": "โลหะงา",
}

PERIOD_DISPLAY_ALIASES = {
    "ก่อน ประวัติ ศาสตร์": "ก่อนประวัติศาสตร์",
    "ก่อน ประวัติศาสตร์": "ก่อนประวัติศาสตร์",
    "ก่อนประวัติ ศาสตร์": "ก่อนประวัติศาสตร์",
    "รัตน โกสินทร์": "รัตนโกสินทร์",
    "พุทธศตวรรษ ที่": "พุทธศตวรรษที่",
    "เขมร ในประเทศไทย": "เขมรในประเทศไทย",
    "เลียนแบบ ศิลปะเขมรในประเทศไทย": "เลียนแบบศิลปะเขมรในประเทศไทย",
    "พุทธศตรรษที่": "พุทธศตวรรษที่",
    "พุทธศตวรษที่": "พุทธศตวรรษที่",
    "พุทธศตววรษที่": "พุทธศตวรรษที่",
    "พุทธสตวรรษที่": "พุทธศตวรรษที่",
    "ล้านา": "ล้านนา",
}

# These groups are deliberately short, curated choices for discovery.  The
# source values remain untouched; a group can therefore include several
# spellings or composite materials without creating an overwhelming dropdown.
MATERIAL_FILTER_GROUPS = (
    ("metal", "โลหะ (ทุกชนิด)", ("โลหะ", "สำริด", "เงิน", "ทอง", "เหล็ก", "ตะกั่ว", "นิเกิล", "ดีบุก", "ทองเหลือง", "ทองแดง")),
    ("bronze", "สำริด", ("สำริด",)),
    ("silver", "เงิน", ("เงิน",)),
    ("gold", "ทอง/ทองคำ", ("ทองคำ", "ทอง ")),
    ("copper", "ทองแดง", ("ทองแดง",)),
    ("brass", "ทองเหลือง", ("ทองเหลือง",)),
    ("iron", "เหล็ก", ("เหล็ก",)),
    ("lead-tin", "ตะกั่ว/ดีบุก", ("ตะกั่ว", "ดีบุก")),
    ("terracotta", "ดินเผา", ("ดินเผา",)),
    ("ceramic", "เครื่องเคลือบ/กระเบื้อง", ("เคลือบ", "กระเบื้อง", "พอร์ซเลน", "เซรามิก")),
    ("stone", "หิน (ทุกชนิด)", ("หิน",)),
    ("wood", "ไม้", ("ไม้",)),
    ("textile", "ผ้า/สิ่งทอ", ("ผ้า", "ไหม", "ด้าย")),
    ("plaster", "ปูน", ("ปูน",)),
    ("glass", "แก้ว/กระจก", ("แก้ว", "กระจก")),
    ("paper", "กระดาษ", ("กระดาษ",)),
    ("leather", "หนัง", ("หนัง",)),
    ("organic", "งา/กระดูก/เขา/เปลือกหอย", ("งา", "กระดูก", "เขา", "เปลือกหอย", "อินทรีย์")),
    ("lacquer", "รัก/ลงรักปิดทอง", ("รัก",)),
    ("modern", "พลาสติก/วัสดุสมัยใหม่", ("พลาสติก", "เรซิน")),
)

PERIOD_FILTER_GROUPS = (
    ("prehistory", "ก่อนประวัติศาสตร์", ("ก่อนประวัติ",)),
    ("dvaravati", "ทวารวดี", ("ทวารวดี",)),
    ("srivijaya", "ศรีวิชัย", ("ศรีวิชัย",)),
    ("lopburi", "ลพบุรี", ("ลพบุรี",)),
    ("sukhothai", "สุโขทัย", ("สุโขทัย",)),
    ("lanna", "ล้านนา", ("ล้านนา",)),
    ("ayutthaya", "อยุธยา", ("อยุธยา",)),
    ("thonburi", "ธนบุรี", ("ธนบุรี",)),
    ("rattanakosin", "รัตนโกสินทร์", ("รัตนโกสินทร์",)),
    ("china", "จีน", ("จีน",)),
    ("japan", "ญี่ปุ่น", ("ญี่ปุ่น",)),
    ("foreign", "ต่างประเทศ", ("ต่างประเทศ",)),
)

# Object groups match the START of the title ("รายการ"), where sources write the
# object's name; matching anywhere in the description would put "เหรียญ…กา…"
# under kettles. Short or ambiguous words are written out in full ("ซอด้วง",
# not "ซอ", which would catch "ซองพลู"). Drafted from every title in the hub
# (December 2026). A record can be in more than one group, e.g. "หมวกสาน".
OBJECT_FILTER_GROUPS = (
    ("votive", "พระพิมพ์/พระเครื่อง/เครื่องราง", (
        "พระพิมพ์", "แผงพระพิมพ์", "พระเครื่อง", "พระผง", "พระกริ่ง", "เครื่องราง", "ตะกรุด")),
    ("money", "เงินตรา/เหรียญ/ธนบัตร", (
        "เหรียญ", "ธนบัตร", "เงินพดด้วง", "พดด้วง", "เงินโบราณ", "เงินท้อก", "เงินท็อก", "เงินเจียง", "เงินฮ้อย",
        "เงินลาด", "เงินผักชี", "เสมาเงิน", "เบี้ย", "หอยเบี้ย", "โสฬส", "ใบสำคัญรับเงิน")),
    ("sculpture_part", "เศียร/ชิ้นส่วนประติมากรรม", (
        "เศียร", "ศีรษะ", "ชิ้นส่วนท่อนองค์", "ท่อนองค์", "ท่่อนองค์", "ฐานพระ", "พระหัตถ์", "ประติมากรรม",
        "ชิ้นส่วนพระ", "ชิ้ิ้นส่วนพระ", "ส่วนองค์", "ชิ้นส่วนประติมากรรม", "พระรัศมี", "ฐานประติมากรรม", "พระบาท",
        "พระกร", "เท้าพร้อมฐาน", "ภาพสลัก", "ชิ้นส่วนภาพสลัก")),
    ("buddha", "พระพุทธรูป", (
        "พระพุทธรูป", "พระมารวิชัย", "พระสมาธิ", "พระยืน", "พระนาคปรก", "พระปาง", "พระทรงเครื่อง", "พระบุเงิน",
        "พระลีลา", "พระไสยาสน์", "พระนอน", "พระนั่ง", "พระประทานอภัย", "พระห้ามญาติ", "พระอุ้มบาตร", "พระรำพึง",
        "พระถวายเนตร", "ชิ้นส่วนพระพุทธรูป", "ส่วนองค์พระพุทธรูป")),
    ("textile", "ผ้า/เครื่องแต่งกาย", (
        "ผ้า", "ตัวอย่างลายผ้า", "งานผ้า", "ซิ่น", "เสื้อ", "หมวก", "เครื่องแบบ", "กางเกง", "รองเท้า", "ย่าม",
        "กระเป๋า", "ธง", "หมอน", "เสื่อ")),
    ("vessel", "ภาชนะ", (
        "ขัน", "พาน", "ตลับ", "ถาด", "ภาชนะ", "ชิ้นส่วนภาชนะ", "ฝาภาชนะ", "ผอบ", "เต้าปูน", "กาน้ำ", "หม้อ",
        "ถ้วย", "ชาม", "จาน", "หีบ", "กล่อง", "โถ", "กระปุก", "กระโถน", "ที่กรวดน้ำ", "คนโท", "บาตร", "ฝาบาตร",
        "ตะบันหมาก", "เชี่ยนหมาก", "อ่าง", "แจกัน", "ตะลุ่ม", "ไห", "ครก", "ขวด", "กระบวย", "ฝาชี", "ซองพลู",
        "ซองบุหรี่")),
    ("jewelry", "เครื่องประดับ", (
        "กำไล", "ชิ้นส่วนกำไล", "ลูกปัด", "ห่วงสำริด", "ห่วงคอ", "ห่วงประดับ", "ห่วงโลหะ", "เครื่องประดับ",
        "แหวน", "เข็มขัด", "กระดุม", "สร้อย", "ต่างหู", "ตุ้มหู", "ปิ่น", "จี้", "สังวาล")),
    ("performance", "หนังใหญ่/หนังตะลุง/หุ่น/หัวโขน", (
        "หนังใหญ่", "แบบร่างหนังใหญ่", "หนังตะลุง", "หุ่น", "เป็นตุ๊กตาหุ่น", "ตุ๊กตา", "หน้ากาก", "หัวโขน",
        "ชฎา")),
    ("weapon", "อาวุธ/เครื่องรบ", (
        "ดาบ", "ใบดาบ", "ฝักดาบ", "ปืน", "ชิ้นส่วนปืน", "ชื่ิ้นส่วนปืน", "ซองปืน", "หอก", "ใบหอก", "มีด", "ใบมีด",
        "ปลอกมีด", "ด้ามมีด", "กระสุน", "ลูกกระสุน", "ลูกระเบิด", "เกราะ", "กริช", "ง้าว", "ทวน", "โล่", "กระบี่",
        "หน้าไม้", "ธนู")),
    ("deity", "เทวรูป/พระสาวก/รูปเคารพ", (
        "เทวรูป", "เทวสตรี", "เทวดา", "เทพ", "พระสาวก", "พระสังกัจจายน์", "พระมหากัจจายน", "พระสีวลี", "พระมาลัย",
        "พระพรหม", "พระนารายณ์", "พระอิศวร", "พระศิวะ", "พระวิษณุ", "พระอินทร์", "พระคเณศ", "พระพิฆเนศ",
        "พระโพธิสัตว์", "พระอวโลกิเตศวร", "นางปรัชญาปารมิตา", "ศิวลึงค์", "ฐานโยนี", "ฐานรูปเคารพ", "นางกวัก",
        "ครุฑ", "ฤาษี", "ทวารบาล", "โคนนทิ", "พระศรีอริยเมตไตรย", "พระยาวัสวดีมาร", "พระอุมา", "รูปเคารพ")),
    ("stone_tool", "เครื่องมือหิน", (
        "เครื่องมือหิน", "เครื่องมือสะเก็ดหิน", "โกลนเครื่องมือหิน", "ขวาน", "หัวขวาน", "หินบด", "แท่นหินบด",
        "ลูกหินบด", "แท่นบดยา")),
    ("stamp", "แสตมป์/ไปรษณียากร", ("แสตมป์", "ชุดตราไปรษณียากร", "ไปรษณียากร", "ไปรษณียบัตร", "ฤชากร")),
    ("architecture", "ชิ้นส่วนสถาปัตยกรรม", (
        "ชิ้นส่วนประดับ", "ทับหลัง", "ชิ้นส่วนทับหลัง", "เสา", "ชิ้นส่วนเสา", "บัวหัวเสา", "กลีบขนุน",
        "ชิ้นส่วนสถาปัตยกรรม", "กระจัง", "คันทวย", "นาคปัก", "ช่อฟ้า", "บรรพแถลง", "ใบเสมา", "ชิ้นส่วนหน้าบัน",
        "หน้าบัน", "ใบระกา", "ซุ้ม", "บานประตู", "บานหน้าต่าง", "บราลี", "ปูนปั้น", "แผ่นไม้จำหลัก", "อิฐ",
        "กระเบื้อง")),
    ("basketry", "เครื่องจักสาน", (
        "ตะกร้า", "กระบุง", "หมวกสาน", "กล่องข้าว", "กระจาด", "ข้อง", "ตะข้อง", "กระด้ง", "กระติบ", "ตุ้มดักปลา",
        "ตุ้มปลาไหล", "พัดสาน", "กระเป๋าสาน")),
    ("ritual", "เครื่องใช้ในพิธี/เครื่องบูชา", (
        "คันฉ่อง", "กระดิ่ง", "กระพรวน", "ตะเกียง", "โคม", "พัดรอง", "พัดยศ", "พัด", "เชิงเทียน", "ระฆัง",
        "ตู้พระธรรม", "ฉัตร", "กระถางธูป", "สัปคับ", "ตาลปัตร", "วัชระ")),
    ("tool", "เครื่องมือเครื่องใช้", (
        "กล้อง", "กล้องยาสูบ", "กล้องสูบฝิ่น", "ไม้แกะสลัก", "แม่พิมพ์", "ทัพพี", "ช้อน", "กระสวย", "ที่เจาะ",
        "กรรไกร", "สิ่ว", "กุญแจ", "คีม", "กบไสไม้", "กบบัว", "กบบังใบ", "กบราง", "เครื่องมือเหล็ก",
        "ชิ้นส่วนเครื่องมือ")),
    ("weight", "ลูกชั่ง/ตุ้มน้ำหนัก", ("ลูกชั่ง", "ลูกเป้ง", "ตาชั่ง", "ตราชั่ง")),
    ("natural", "ตัวอย่างธรรมชาติ/ฟอสซิล", (
        "เปลือกหอย", "ฟอสซิล", "ไม้กลายเป็นหิน", "เขาสัตว์", "เขาคุด", "งาช้าง", "กรามช้าง", "กระดูก", "ก้อนหิน",
        "ตะกรัน", "แร่")),
    ("badge", "เข็มกลัด/ดวงตรา/ตราประทับ", ("เข็มกลัด", "ตราประทับ", "ดวงตรา", "เครื่องหมาย", "เครื่องราช", "โล่ห์")),
    ("metal_piece", "ชิ้นส่วนโลหะ/แท่งโลหะ", (
        "ชิ้นส่วนโลหะ", "แท่งเหล็ก", "แผ่นโลหะ", "แท่งโลหะ", "ก้อนโลหะ", "ก้อนตะกั่ว")),
    ("manuscript", "คัมภีร์/สมุดไทย/เอกสาร/ภาพ", (
        "คัมภีร์", "ป้ายฉลากคัมภีร์", "สมุดไทย", "สมุดข่อย", "หนังสือ", "เอกสาร", "จารึก", "ภาพจิตรกรรม", "พระบฏ",
        "ภาพถ่าย", "แผนที่")),
    ("music", "เครื่องดนตรี/แผ่นเสียง", (
        "ฆ้อง", "กลอง", "ซอด้วง", "ซออู้", "ซอสามสาย", "ปี่", "ขลุ่ย", "โหวด", "กรับ", "พิณ", "แคน", "ตะโพน",
        "จะเข้", "รำมะนา", "โทน", "ระนาด", "ฉิ่ง", "บัณเฑาะว์", "เปิงมาง", "แตร", "กระจับปี่", "มโหระทึก",
        "เครื่องดนตรี", "แผ่นเสียง")),
    ("vehicle", "เรือ/ราชยาน/ยานพาหนะ", (
        "ชิ้นส่วนเรือ", "เรือ", "ชิ้นส่วนประดับราชยาน", "ชิ้นส่วนราชยาน", "ห่วงคานหาม", "เกวียน", "ล้อเกวียน",
        "เสลี่ยง", "แคร่")),
    ("cards", "ไพ่/รูปยาซิกาแร็ต/ว่าว", ("ไพ่", "รูปยา", "ว่าว")),
    ("furniture", "เครื่องเรือน", ("เก้าอี้", "โต๊ะ", "ตู้", "ม้านั่ง", "เตียง", "ฐานไม้")),
    ("animal_figure", "รูปสัตว์", ("สิงห์", "ช้าง", "เต่า", "นก", "หงส์", "ม้าแกะสลัก", "กวาง", "ลิงไม้", "กิเลน", "มังกร")),
    ("model", "เจดีย์/ปราสาท/สิ่งจำลอง", ("เจดีย์จำลอง", "ปราสาทจำลอง", "เรือจำลอง", "บ้านจำลอง")),
)
# Leading characters skipped before an object group's prefix is compared.
OBJECT_TITLE_LEADING = " \t\r\n"
# Sources write "ำ" either as one character or as "ํ" + "า" (e.g. "กําไล").
SARA_AM_SPELLINGS = ("ำ", "ํา")


def object_group_prefixes(terms: tuple[str, ...]) -> tuple[str, ...]:
    """Every spelling of each term's prefix, lower-cased, without duplicates."""
    prefixes = []
    for term in terms:
        for spelling in SARA_AM_SPELLINGS:
            prefixes.append(term.replace(SARA_AM_SPELLINGS[0], spelling).casefold())
    return tuple(dict.fromkeys(prefixes))


OBJECT_GROUP_PREFIXES = {value: object_group_prefixes(terms) for value, _, terms in OBJECT_FILTER_GROUPS}
ALL_OBJECT_PREFIXES = tuple(dict.fromkeys(p for prefixes in OBJECT_GROUP_PREFIXES.values() for p in prefixes))


def object_groups_of(title: str | None) -> list[str]:
    """The object groups a title belongs to: "none" when blank, "other" when no group fits."""
    text = (title or "").lstrip(OBJECT_TITLE_LEADING).casefold()
    if not text.strip():
        return ["none"]
    groups = [value for value, prefixes in OBJECT_GROUP_PREFIXES.items() if text.startswith(prefixes)]
    return groups or ["other"]


def object_group_condition(group_value: str):
    """Database predicate matching ``object_groups_of`` for one group."""
    title = func.lower(func.ltrim(Record.title_description, OBJECT_TITLE_LEADING))
    if group_value == "none":
        return or_(Record.title_description.is_(None), func.trim(Record.title_description, OBJECT_TITLE_LEADING) == "")
    if group_value == "other":
        return and_(
            Record.title_description.is_not(None),
            func.trim(Record.title_description, OBJECT_TITLE_LEADING) != "",
            not_(or_(*(title.startswith(prefix, autoescape=True) for prefix in ALL_OBJECT_PREFIXES))),
        )
    prefixes = OBJECT_GROUP_PREFIXES.get(group_value)
    if prefixes is None:
        raise HTTPException(status_code=422, detail="กลุ่มวัตถุไม่ถูกต้อง")
    return or_(*(title.startswith(prefix, autoescape=True) for prefix in prefixes))


def object_group_options(session: Session) -> list[dict]:
    """Object groups with record counts, in the order staff are most likely to need."""
    counts: Counter[str] = Counter()
    for title in session.scalars(select(Record.title_description)):
        counts.update(object_groups_of(title))
    items = [
        {"value": value, "label": label, "count": counts[value]}
        for value, label, _ in OBJECT_FILTER_GROUPS
        if counts[value]
    ]
    if counts["other"]:
        items.append({"value": "other", "label": "อื่น ๆ", "count": counts["other"]})
    if counts["none"]:
        items.append({"value": "none", "label": "ไม่ระบุรายการ", "count": counts["none"]})
    return items


# Thai vowel and tone marks that some sources type twice in a row.
REPEATED_THAI_MARK = r"([ิีึืุู็่้๊๋ั])\1+"
# Characters dropped before an exact material or period comparison, in order.
COMPACT_REMOVED_CHARACTERS = (" ", "\n", "\r", "\t", "​", "﻿", " ")
# Common material misspellings corrected before an exact comparison, in order.
COMPACT_MATERIAL_FIXES = (("หิo", "หิน"), ("เหล็็ก", "เหล็ก"), ("หิิน", "หิน"))
SOURCE_YEAR = re.compile(r"/(\d{4})(?:\D|$)")


@dataclass(frozen=True)
class RecordFilters:
    """Every way the Explorer can narrow the record list."""

    q: str | None = None
    source_id: int | None = None
    source_sheet: str | None = None
    material: str | None = None
    period: str | None = None
    material_group: str | None = None
    period_group: str | None = None
    object_group: str | None = None
    status_data_check: str | None = None
    status_photographed: str | None = None
    status_antique: str | None = None
    status_storage: str | None = None
    registration_year: str | None = None
    attention: str | None = None
    has_description: bool | None = None
    has_image: bool | None = None


def normalise_filter_display(value: str, aliases: dict[str, str]) -> str:
    """Clean values only for matching and display; never alter source data."""
    value = unicodedata.normalize("NFKC", value)
    value = value.replace("​", "").replace("﻿", "").replace(" ", " ")
    value = re.sub(REPEATED_THAI_MARK, r"\1", value)
    value = re.sub(r"\s+", " ", value).strip()
    value = re.sub(r"\s*-\s*", " - ", value)
    for variant, replacement in aliases.items():
        value = value.replace(variant, replacement)
    return value


def group_matches(value: str, terms: tuple[str, ...]) -> bool:
    comparable = f"{value.casefold()} "
    return any(term.casefold() in comparable for term in terms)


def group_option_items(session: Session, column, groups, aliases, empty_label: str) -> list[dict]:
    """Return concise discovery groups with counts, instead of every raw value."""
    counts: Counter[str] = Counter()
    for raw_value in session.scalars(select(column)).all():
        if not raw_value or not raw_value.strip():
            counts["none"] += 1
            continue
        value = normalise_filter_display(raw_value, aliases)
        matched = False
        for group_value, _, terms in groups:
            if group_matches(value, terms):
                counts[group_value] += 1
                matched = True
        if not matched:
            counts["other"] += 1

    items = []
    if counts["none"]:
        items.append({"value": "none", "label": empty_label, "count": counts["none"]})
    items.extend(
        {"value": value, "label": label, "count": counts[value]}
        for value, label, _ in groups
        if counts[value]
    )
    if counts["other"]:
        items.append({"value": "other", "label": "อื่น ๆ", "count": counts["other"]})
    return items


def group_filter_condition(column, group_value: str, groups, aliases: dict[str, str]):
    """Build a tolerant database predicate for one curated filter group."""
    group_by_value = {value: terms for value, _, terms in groups}
    if group_value == "none":
        return or_(column.is_(None), column == "")

    all_terms = tuple(term for _, _, terms in groups for term in terms)
    if group_value == "other":
        patterns = [column.ilike(f"%{term}%") for term in all_terms]
        return and_(column.is_not(None), column != "", not_(or_(*patterns)))

    terms = group_by_value.get(group_value)
    if terms is None:
        raise HTTPException(status_code=422, detail="กลุ่มตัวกรองไม่ถูกต้อง")
    tolerant_terms = list(terms)
    for variant, replacement in aliases.items():
        if any(term in replacement for term in terms):
            tolerant_terms.append(variant)
    return or_(*(column.ilike(f"%{term}%") for term in tolerant_terms))


def compact_value_condition(column: InstrumentedAttribute, value: str):
    """Match a material or period exactly, ignoring spacing and doubled Thai marks."""
    compact_column = column
    for character in COMPACT_REMOVED_CHARACTERS:
        compact_column = func.replace(compact_column, character, "")
    if column.key == "material":
        for variant, replacement in COMPACT_MATERIAL_FIXES:
            compact_column = func.replace(compact_column, variant, replacement)
    compact_column = func.regexp_replace(compact_column, REPEATED_THAI_MARK, r"\1", "g")
    compact_value = re.sub(REPEATED_THAI_MARK, r"\1", re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)))
    return compact_column == compact_value


def is_blank(column):
    return or_(column.is_(None), column == "")


def is_filled(column):
    return and_(column.is_not(None), column != "")


def search_terms(text: str | None) -> list[str]:
    """Split a search box entry into words; repeated words count once."""
    return list(dict.fromkeys((text or "").split()))


def apply_record_filters(statement: Select, filters: RecordFilters) -> Select:
    """Narrow a record query by every filter that was supplied."""
    # Each word must appear somewhere in the record, so "พระพุทธรูป ทองคำ" finds
    # gold Buddha images even when the two words sit in different fields.
    for term in search_terms(filters.q):
        pattern = f"%{term}%"
        statement = statement.where(or_(
            Record.registration_no.ilike(pattern),
            Record.previous_registration_no.ilike(pattern),
            Record.title_description.ilike(pattern),
            Record.material.ilike(pattern),
            Record.period.ilike(pattern),
            Record.provenance.ilike(pattern),
        ))
    for column, value in [
        (Record.source_id, filters.source_id),
        (Record.source_sheet, filters.source_sheet),
        (Record.status_data_check, filters.status_data_check),
        (Record.status_photographed, filters.status_photographed),
        (Record.status_antique, filters.status_antique),
        (Record.status_storage, filters.status_storage),
    ]:
        if value == UNSPECIFIED:
            statement = statement.where(is_blank(column))
        elif value is not None:
            statement = statement.where(column == value)
    if filters.material_group:
        statement = statement.where(group_filter_condition(
            Record.material, filters.material_group, MATERIAL_FILTER_GROUPS, MATERIAL_DISPLAY_ALIASES,
        ))
    if filters.period_group:
        statement = statement.where(group_filter_condition(
            Record.period, filters.period_group, PERIOD_FILTER_GROUPS, PERIOD_DISPLAY_ALIASES,
        ))
    if filters.object_group:
        statement = statement.where(object_group_condition(filters.object_group))
    for column, value in [(Record.material, filters.material), (Record.period, filters.period)]:
        if value is not None:
            statement = statement.where(compact_value_condition(column, value))
    if filters.attention:
        status_field, completed_statuses = ATTENTION_STATUS_FIELDS[filters.attention]
        statement = statement.where(is_filled(status_field), func.trim(status_field).not_in(completed_statuses))
    if filters.has_description is not None:
        check = is_filled if filters.has_description else is_blank
        statement = statement.where(check(Record.title_description))
    if filters.has_image is not None:
        check = is_filled if filters.has_image else is_blank
        statement = statement.where(check(Record.image_url))
    if filters.registration_year:
        statement = statement.where(Record.registration_no.ilike(f"%/{filters.registration_year}%"))
    return statement


def filter_options(session: Session) -> dict:
    """Choices and counts for the Explorer's grouped filters."""
    registration_year_counts: Counter[str] = Counter()
    current_buddhist_year = datetime.now().year + 543
    registration_numbers = session.scalars(select(Record.registration_no).where(is_filled(Record.registration_no)))
    for registration_no in registration_numbers:
        match = SOURCE_YEAR.search(registration_no or "")
        if match and 2400 <= int(match.group(1)) <= current_buddhist_year:
            registration_year_counts[match.group(1)] += 1

    return {
        "material_groups": group_option_items(
            session, Record.material, MATERIAL_FILTER_GROUPS, MATERIAL_DISPLAY_ALIASES, "ไม่ระบุชนิด",
        ),
        "period_groups": group_option_items(
            session, Record.period, PERIOD_FILTER_GROUPS, PERIOD_DISPLAY_ALIASES, "ไม่ระบุ",
        ),
        "object_groups": object_group_options(session),
        "registration_years": [
            {"label": year, "count": count}
            for year, count in sorted(registration_year_counts.items(), reverse=True)
        ],
    }
