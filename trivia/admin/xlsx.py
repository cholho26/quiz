"""Small, dependency-free OOXML reader and writer for quiz spreadsheets."""
from __future__ import annotations

import posixpath
import re
import threading
import zipfile
from io import BytesIO
from xml.etree import ElementTree as ET

MAX_UPLOAD = 2 * 1024 * 1024
MAX_FILES = 50
MAX_UNCOMPRESSED = 20 * 1024 * 1024
MAX_ROWS = 200
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
_XML_NAMESPACE_LOCK = threading.Lock()


def _tag(namespace, name):
    return f"{{{namespace}}}{name}"


def _column_number(reference):
    letters = re.match(r"([A-Za-z]+)", reference or "")
    if not letters:
        return 0
    result = 0
    for char in letters.group(1).upper():
        result = result * 26 + ord(char) - 64
    return result - 1


def _xml(root):
    namespace = root.tag[1:].split("}", 1)[0] if root.tag.startswith("{") else ""
    with _XML_NAMESPACE_LOCK:
        ET.register_namespace("", namespace)
        ET.register_namespace("r", REL)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def write_workbook(sheets: dict[str, list[list[str]]]) -> bytes:
    if not isinstance(sheets, dict) or not sheets:
        raise ValueError("워크북에는 시트가 하나 이상 필요합니다")
    if len(sheets) > 20:
        raise ValueError("시트는 20개 이하여야 합니다")
    names = list(sheets)
    if any(not isinstance(name, str) or not name or len(name) > 31 or re.search(r"[\\/*?:\[\]]", name) for name in names):
        raise ValueError("시트 이름이 올바르지 않습니다")
    content_types = ET.Element(_tag(CT, "Types"))
    ET.SubElement(content_types, _tag(CT, "Default"), {"Extension": "rels", "ContentType": "application/vnd.openxmlformats-package.relationships+xml"})
    ET.SubElement(content_types, _tag(CT, "Default"), {"Extension": "xml", "ContentType": "application/xml"})
    ET.SubElement(content_types, _tag(CT, "Override"), {"PartName": "/xl/workbook.xml", "ContentType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"})
    ET.SubElement(content_types, _tag(CT, "Override"), {"PartName": "/xl/styles.xml", "ContentType": "application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"})
    for i in range(1, len(names) + 1):
        ET.SubElement(content_types, _tag(CT, "Override"), {"PartName": f"/xl/worksheets/sheet{i}.xml", "ContentType": "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"})
    root_rels = ET.Element(_tag(PKG_REL, "Relationships"))
    ET.SubElement(root_rels, _tag(PKG_REL, "Relationship"), {"Id": "rId1", "Type": REL + "/officeDocument", "Target": "xl/workbook.xml"})
    workbook = ET.Element(_tag(MAIN, "workbook"))
    sheet_list = ET.SubElement(workbook, _tag(MAIN, "sheets"))
    workbook_rels = ET.Element(_tag(PKG_REL, "Relationships"))
    for i, name in enumerate(names, 1):
        ET.SubElement(sheet_list, _tag(MAIN, "sheet"), {"name": name, "sheetId": str(i), _tag(REL, "id"): f"rId{i}"})
        ET.SubElement(workbook_rels, _tag(PKG_REL, "Relationship"), {"Id": f"rId{i}", "Type": REL + "/worksheet", "Target": f"worksheets/sheet{i}.xml"})
    ET.SubElement(workbook_rels, _tag(PKG_REL, "Relationship"), {"Id": f"rId{len(names)+1}", "Type": REL + "/styles", "Target": "styles.xml"})
    styles = ET.Element(_tag(MAIN, "styleSheet"))
    fonts = ET.SubElement(styles, _tag(MAIN, "fonts"), {"count": "2"})
    ET.SubElement(fonts, _tag(MAIN, "font")); bold = ET.SubElement(fonts, _tag(MAIN, "font")); ET.SubElement(bold, _tag(MAIN, "b"))
    fills = ET.SubElement(styles, _tag(MAIN, "fills"), {"count": "1"})
    fill = ET.SubElement(fills, _tag(MAIN, "fill")); ET.SubElement(fill, _tag(MAIN, "patternFill"), {"patternType": "none"})
    borders = ET.SubElement(styles, _tag(MAIN, "borders"), {"count": "1"})
    border = ET.SubElement(borders, _tag(MAIN, "border"))
    for side in ("left", "right", "top", "bottom", "diagonal"): ET.SubElement(border, _tag(MAIN, side))
    xfs = ET.SubElement(styles, _tag(MAIN, "cellStyleXfs"), {"count": "1"}); ET.SubElement(xfs, _tag(MAIN, "xf"), {"numFmtId": "0", "fontId": "0", "fillId": "0", "borderId": "0"})
    cell_xfs = ET.SubElement(styles, _tag(MAIN, "cellXfs"), {"count": "2"})
    ET.SubElement(cell_xfs, _tag(MAIN, "xf"), {"numFmtId": "0", "fontId": "0", "fillId": "0", "borderId": "0", "xfId": "0"})
    ET.SubElement(cell_xfs, _tag(MAIN, "xf"), {"numFmtId": "0", "fontId": "1", "fillId": "0", "borderId": "0", "xfId": "0", "applyFont": "1"})
    cell_styles = ET.SubElement(styles, _tag(MAIN, "cellStyles"), {"count": "1"}); ET.SubElement(cell_styles, _tag(MAIN, "cellStyle"), {"name": "Normal", "xfId": "0", "builtinId": "0"})
    files = {
        "[Content_Types].xml": _xml(content_types), "_rels/.rels": _xml(root_rels),
        "xl/workbook.xml": _xml(workbook), "xl/_rels/workbook.xml.rels": _xml(workbook_rels),
        "xl/styles.xml": _xml(styles),
    }
    for index, name in enumerate(names, 1):
        rows = sheets[name]
        if not isinstance(rows, list):
            raise ValueError("시트 행은 목록이어야 합니다")
        ws = ET.Element(_tag(MAIN, "worksheet"))
        views = ET.SubElement(ws, _tag(MAIN, "sheetViews"))
        view = ET.SubElement(views, _tag(MAIN, "sheetView"), {"workbookViewId": "0"})
        ET.SubElement(view, _tag(MAIN, "pane"), {"ySplit": "1", "topLeftCell": "A2", "activePane": "bottomLeft", "state": "frozen"})
        cols = ET.SubElement(ws, _tag(MAIN, "cols"))
        for column, width in ((1, 24), (2, 48), (8, 36), (9, 24), (10, 36), (11, 48), (15, 48), (19, 48)):
            ET.SubElement(cols, _tag(MAIN, "col"), {"min": str(column), "max": str(column), "width": str(width), "customWidth": "1"})
        data = ET.SubElement(ws, _tag(MAIN, "sheetData"))
        for row_no, row in enumerate(rows, 1):
            if not isinstance(row, (list, tuple)):
                raise ValueError("각 행은 목록이어야 합니다")
            row_el = ET.SubElement(data, _tag(MAIN, "row"), {"r": str(row_no)})
            for col_no, value in enumerate(row, 1):
                if value is None: value = ""
                if not isinstance(value, str):
                    value = str(value)
                col, n = "", col_no
                while n:
                    n, rem = divmod(n - 1, 26); col = chr(65 + rem) + col
                cell = ET.SubElement(row_el, _tag(MAIN, "c"), {"r": f"{col}{row_no}", "t": "inlineStr", **({"s": "1"} if row_no == 1 else {})})
                inline = ET.SubElement(cell, _tag(MAIN, "is")); ET.SubElement(inline, _tag(MAIN, "t"), {_tag("http://www.w3.org/XML/1998/namespace", "space"): "preserve"}).text = value
        files[f"xl/worksheets/sheet{index}.xml"] = _xml(ws)
    output = BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items(): archive.writestr(name, content)
    return output.getvalue()


def read_workbook(data: bytes) -> dict[str, list[list[str]]]:
    if not isinstance(data, (bytes, bytearray)) or len(data) > MAX_UPLOAD:
        raise ValueError("업로드 파일은 2MB 이하여야 합니다")
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError("올바른 xlsx 파일이 아닙니다") from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_FILES: raise ValueError("압축 파일은 50개 항목 이하여야 합니다")
        if sum(info.file_size for info in infos) > MAX_UNCOMPRESSED: raise ValueError("압축 해제 용량은 20MB 이하여야 합니다")
        parts = {}
        for info in infos:
            if info.is_dir(): continue
            content = archive.read(info)
            if info.filename.lower().endswith((".xml", ".rels")):
                xml_markers = content.replace(b"\x00", b"").upper()
                if b"<!DOCTYPE" in xml_markers or b"<!ENTITY" in xml_markers:
                    raise ValueError("DOCTYPE 또는 ENTITY가 포함된 XML은 사용할 수 없습니다")
            parts[info.filename] = content
    try:
        workbook = ET.fromstring(parts["xl/workbook.xml"])
        rels = ET.fromstring(parts["xl/_rels/workbook.xml.rels"])
    except (KeyError, ET.ParseError) as exc:
        raise ValueError("워크북 구조를 읽을 수 없습니다") from exc
    targets = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels.findall(_tag(PKG_REL, "Relationship"))}
    shared = []
    if "xl/sharedStrings.xml" in parts:
        try:
            root = ET.fromstring(parts["xl/sharedStrings.xml"])
            shared = ["".join(text.text or "" for text in item.iter(_tag(MAIN, "t"))) for item in root.findall(_tag(MAIN, "si"))]
        except ET.ParseError as exc: raise ValueError("공유 문자열을 읽을 수 없습니다") from exc
    result, total_rows = {}, 0
    for sheet in workbook.findall(f"{_tag(MAIN, 'sheets')}/{_tag(MAIN, 'sheet')}"):
        name, rel_id = sheet.attrib.get("name"), sheet.attrib.get(_tag(REL, "id"))
        target = targets.get(rel_id)
        if not name or not target: continue
        if target.startswith("/"):
            path = posixpath.normpath(target.lstrip("/"))
        else:
            path = posixpath.normpath(posixpath.join("xl", target))
        if path.startswith("../") or path not in parts: raise ValueError("워크시트 경로가 올바르지 않습니다")
        try: ws = ET.fromstring(parts[path])
        except ET.ParseError as exc: raise ValueError("워크시트를 읽을 수 없습니다") from exc
        rows = []
        next_row_number = 1
        for row in ws.findall(f"{_tag(MAIN, 'sheetData')}/{_tag(MAIN, 'row')}"):
            try: row_number = int(row.attrib.get("r", next_row_number))
            except ValueError: row_number = next_row_number
            if row_number < next_row_number: row_number = next_row_number
            if row_number > MAX_ROWS + 1: raise ValueError("문항 행은 머리글을 제외하고 200개 이하여야 합니다")
            while len(rows) < row_number - 1: rows.append([])
            cells = row.findall(_tag(MAIN, "c")); vals = {}
            for cell in cells:
                col = _column_number(cell.attrib.get("r"))
                kind = cell.attrib.get("t")
                if kind == "inlineStr": value = "".join(t.text or "" for t in cell.iter(_tag(MAIN, "t")))
                else:
                    node = cell.find(_tag(MAIN, "v")); raw = node.text if node is not None and node.text is not None else ""
                    if kind == "s":
                        try: value = shared[int(raw)]
                        except (ValueError, IndexError): raise ValueError("공유 문자열 참조가 올바르지 않습니다")
                    else: value = raw
                vals[col] = value
            if vals:
                current = [""] * (max(vals) + 1)
                for col, value in vals.items(): current[col] = value
                rows.append(current)
            else: rows.append([])
            next_row_number = row_number + 1
        total_rows += max(0, len(rows) - 1)
        if total_rows > MAX_ROWS: raise ValueError("문항 행은 머리글을 제외하고 200개 이하여야 합니다")
        result[name] = rows
    return result
