import io
import json
import shutil
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid
import zipfile
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from admin.xlsx import MAX_UNCOMPRESSED, read_workbook, write_workbook
from admin.validate import validate_question as real_validate

WORKSPACE = Path(__file__).resolve().parents[2]
HEADERS = server.Handler.xlsx_headers()


class TempDir:
    def __enter__(self):
        self.path = WORKSPACE / (".test-xlsx-" + uuid.uuid4().hex)
        self.path.mkdir()
        return self.path

    def __exit__(self, *args):
        shutil.rmtree(self.path)


def row(question="새 문제의 답은 무엇인가요?", *, category="과학", answer="1", source_count=2):
    values = [category, question, "Curiosity", "Apollo", "Voyager", "Pioneer", answer,
              "Curiosity는 화성 탐사차입니다."]
    for index in range(1, 4):
        if index <= source_count:
            values.extend([f"기관 {index}", f"화성 자료 {index}", f"https://science.nasa.gov/page-{index}/", "Mars, rover"])
        else:
            values.extend(["", "", "", ""])
    return values


def excel_shared_sample():
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("xl/workbook.xml", '''<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="샘플" sheetId="1" r:id="rId1"/></sheets></workbook>''')
        archive.writestr("xl/_rels/workbook.xml.rels", '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="worksheet"/></Relationships>''')
        archive.writestr("xl/sharedStrings.xml", '''<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>카테고리</t></si><si><t>문제</t></si><si><t>과학</t></si><si><t>Curiosity</t></si></sst>''')
        archive.writestr("xl/worksheets/sheet1.xml", '''<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row><row r="5"><c r="A5" t="s"><v>2</v></c><c r="C5" t="s"><v>3</v></c><c r="G5"><v>1.0</v></c></row></sheetData></worksheet>''')
    return output.getvalue()


class WorkbookTests(unittest.TestCase):
    def test_round_trip_korean_commas_and_blanks(self):
        source = {"한국사": [["카테고리", "문제", "키워드"], ["한국사", "한글 문제", "첫째, 둘째"], ["", "빈칸", ""]]}
        self.assertEqual(read_workbook(write_workbook(source)), source)

    def test_reads_shared_strings_sparse_cells_and_numeric_answer(self):
        result = read_workbook(excel_shared_sample())
        self.assertEqual(result["샘플"][4], ["과학", "", "Curiosity", "", "", "", "1.0"])

    def test_writer_uses_default_namespaces_and_freezes_header(self):
        data = write_workbook({"sample": [["Category", "Question"]]})
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in archive.namelist():
                if name.endswith((".xml", ".rels")):
                    xml = archive.read(name)
                    self.assertNotIn(b"ns0:", xml, name)
                    self.assertNotIn(b"ns1:", xml, name)
            sheet = archive.read("xl/worksheets/sheet1.xml")
        from xml.etree import ElementTree as ET
        root = ET.fromstring(sheet)
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        self.assertIsNotNone(root.find(f"{ns}sheetViews/{ns}sheetView/{ns}pane[@ySplit='1'][@topLeftCell='A2']"))
        self.assertEqual([child.tag.rsplit("}", 1)[-1] for child in root], ["sheetViews", "cols", "sheetData"])

    def test_reads_absolute_relationship_target(self):
        source = zipfile.ZipFile(io.BytesIO(excel_shared_sample()))
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as target:
            for name in source.namelist():
                body = source.read(name)
                if name == "xl/_rels/workbook.xml.rels":
                    body = body.replace(b'Target="worksheets/sheet1.xml"', b'Target="/xl/worksheets/sheet1.xml"')
                target.writestr(name, body)
        result = read_workbook(output.getvalue())
        self.assertEqual(next(iter(result.values()))[4][2], "Curiosity")

    def test_rejects_doctype(self):
        data = write_workbook({"샘플": [["x"]]})
        source = zipfile.ZipFile(io.BytesIO(data))
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as target:
            for name in source.namelist():
                body = source.read(name)
                if name == "xl/workbook.xml": body = b'<!DOCTYPE x [<!ENTITY e "x">]>' + body
                target.writestr(name, body)
        with self.assertRaisesRegex(ValueError, "DOCTYPE|ENTITY"):
            read_workbook(out.getvalue())

    def test_rejects_uncompressed_size_over_limit(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("oversized.bin", b"x" * (MAX_UNCOMPRESSED + 1))
        with self.assertRaisesRegex(ValueError, "20MB"):
            read_workbook(output.getvalue())

    def test_rejects_more_than_50_zip_entries(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            for index in range(51): archive.writestr(f"item-{index}.txt", "x")
        with self.assertRaisesRegex(ValueError, "50개"):
            read_workbook(output.getvalue())

    def test_rejects_more_than_200_data_rows(self):
        rows = [["문제"]] + [[f"질문 {i}"] for i in range(201)]
        with self.assertRaisesRegex(ValueError, "200개"):
            read_workbook(write_workbook({"시트": rows}))

    def test_rejects_upload_over_2mb(self):
        with self.assertRaisesRegex(ValueError, "2MB"):
            read_workbook(b"x" * (2 * 1024 * 1024 + 1))


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = TempDir(); self.root = self.temp.__enter__(); (self.root / "data").mkdir()
        (self.root / "data" / "questions.json").write_text("[]", encoding="utf-8")
        (self.root / "data" / "source-checks.json").write_text("[]", encoding="utf-8")
        self.old_data = server.DATA; server.DATA = self.root / "data"
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True); self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"
        self.token = "xlsx-test-token"; server.tokens[self.token] = time.time() + 60

    def tearDown(self):
        server.DATA = self.old_data; server.tokens.pop(self.token, None)
        self.httpd.shutdown(); self.httpd.server_close(); self.thread.join(timeout=2); self.temp.__exit__()

    def post_file(self, content, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"):
        request = urllib.request.Request(self.base + "/api/admin/import", data=content,
            headers={"Content-Type": content_type, "Authorization": f"Bearer {self.token}"}, method="POST")
        try:
            with urllib.request.urlopen(request) as response: return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            result = exc.code, json.loads(exc.read())
            exc.close()
            return result

    def test_xlsx_endpoints_require_token(self):
        for path in ("/api/admin/export.xlsx", "/api/admin/template.xlsx"):
            try: urllib.request.urlopen(self.base + path)
            except urllib.error.HTTPError as error:
                self.assertEqual(error.code, 401)
                self.assertIn("관리자 로그인이 필요합니다", json.loads(error.read())["error"])
                error.close()
            else: self.fail("unauthorized download succeeded")
        request = urllib.request.Request(self.base + "/api/admin/import", data=b"invalid", headers={"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}, method="POST")
        try: urllib.request.urlopen(request)
        except urllib.error.HTTPError as error:
            self.assertEqual(error.code, 401)
            self.assertIn("관리자 로그인이 필요합니다", json.loads(error.read())["error"])
            error.close()
        else: self.fail("unauthorized upload succeeded")

    def test_export_and_template_downloads(self):
        question = {"id": "sc-007", "category": "과학", "question": "화성 탐사차의 이름은?", "choices": ["Curiosity", "Apollo", "Voyager", "Pioneer"],
                    "answer": 0, "explanation": "설명", "sources": [{"publisher": "NASA", "title": "Mars rover", "url": "https://science.nasa.gov/page/"}]}
        (self.root / "data" / "questions.json").write_text(json.dumps([question], ensure_ascii=False), encoding="utf-8")
        (self.root / "data" / "source-checks.json").write_text(json.dumps([{"id": "sc-007", "url": "https://science.nasa.gov/page/", "keywords": ["Mars", "rover"]}], ensure_ascii=False), encoding="utf-8")
        for path in ("/api/admin/export.xlsx", "/api/admin/template.xlsx"):
            request = urllib.request.Request(self.base + path, headers={"Authorization": f"Bearer {self.token}"})
            with urllib.request.urlopen(request) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers.get_content_type(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                self.assertEqual(response.headers.get("Cache-Control"), "no-store")
                self.assertIn("attachment", response.headers.get("Content-Disposition"))
                workbook = read_workbook(response.read())
                self.assertEqual(list(workbook), ["한국사", "과학", "지리", "일반상식"])
                if path.endswith("export.xlsx"):
                    exported = workbook["과학"][1]
                    self.assertEqual(exported[6], "1"); self.assertEqual(exported[11], "Mars, rover")
                else:
                    self.assertEqual(workbook["과학"], [HEADERS])

    def test_exported_existing_question_is_rejected_as_duplicate(self):
        existing = {"id": "sc-001", "category": "과학", "question": row()[1], "choices": row()[2:6], "answer": 0,
                    "explanation": row()[7], "sources": [{"publisher": "기관 1", "title": "화성 자료 1", "url": "https://science.nasa.gov/page-1/"}]}
        (self.root / "data" / "questions.json").write_text(json.dumps([existing], ensure_ascii=False), encoding="utf-8")
        content = write_workbook({"다른 시트": [HEADERS, row()]})
        with patch.object(server, "validate_question", side_effect=lambda candidate, prior, **kwargs: real_validate(candidate, prior, fetcher=lambda url: "Mars rover Curiosity", resolver=lambda host: True)):
            status, result = self.post_file(content)
        self.assertEqual(status, 200); self.assertEqual(result["added"], [])
        self.assertTrue(any("등록된 문제" in reason for reason in result["rejected"][0]["reasons"]))

    def test_valid_row_added_and_one_source_row_rejected(self):
        content = write_workbook({"임의 시트": [HEADERS, row(), row("출처가 부족한 새 문제입니다", source_count=1)]})
        with patch.object(server, "fetch_page", return_value="Mars rover Curiosity"), patch.object(server, "validate_question", side_effect=lambda candidate, prior, **kwargs: real_validate(candidate, prior, fetcher=kwargs["fetcher"], resolver=lambda host: True)):
            status, result = self.post_file(content)
        self.assertEqual(status, 200); self.assertEqual(len(result["added"]), 1); self.assertEqual(len(result["rejected"]), 1)
        self.assertEqual(result["added"][0]["id"], "sc-001"); self.assertTrue(result["rejected"][0]["reasons"])
        saved = json.loads((self.root / "data" / "questions.json").read_text(encoding="utf-8"))
        self.assertEqual(len(saved), 1)

    def test_second_duplicate_question_in_same_upload_is_rejected(self):
        content = write_workbook({"임의 시트": [HEADERS, row(), row()]})
        with patch.object(server, "fetch_page", return_value="Mars rover Curiosity"), patch.object(server, "validate_question", side_effect=lambda candidate, prior, **kwargs: real_validate(candidate, prior, fetcher=kwargs["fetcher"], resolver=lambda host: True)):
            status, result = self.post_file(content)
        self.assertEqual(status, 200); self.assertEqual(len(result["added"]), 1); self.assertEqual(len(result["rejected"]), 1)
        self.assertTrue(any("등록된 문제" in reason for reason in result["rejected"][0]["reasons"]))


    def test_upload_errors_for_size_content_type_and_missing_category_header(self):
        request = urllib.request.Request(self.base + "/api/admin/import", data=b"x", headers={
            "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "Authorization": f"Bearer {self.token}", "Content-Length": str(2 * 1024 * 1024 + 1),
        }, method="POST")
        try:
            with urllib.request.urlopen(request) as response:
                status, result = response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            status, result = exc.code, json.loads(exc.read())
            exc.close()
        self.assertEqual(status, 413)
        self.assertIn("2MB", result["error"])
        status, result = self.post_file(b"ignored", "application/octet-stream")
        self.assertEqual(status, 415)
        self.assertIn("Content-Type", result["error"])
        status, result = self.post_file(write_workbook({"bad header": [["Other"]]}))
        self.assertEqual(status, 200)
        self.assertIn("카테고리", result["rejected"][0]["reasons"][0])

    def test_empty_sheets_are_skipped_when_reporting_rejected_sheets(self):
        content = write_workbook({"Sheet2": [], "빈 시트": [[], []], "잘못된 머리글": [["기타"]]})
        status, result = self.post_file(content)
        self.assertEqual(status, 200)
        self.assertEqual([item["sheet"] for item in result["rejected"]], ["잘못된 머리글"])
        self.assertIn("카테고리", result["rejected"][0]["reasons"][0])

    def test_added_row_number_matches_excel_row_after_blank_rows(self):
        content = write_workbook({"sparse": [HEADERS, [], [], [], row()]})
        with patch.object(server, "fetch_page", return_value="Mars rover Curiosity"), patch.object(server, "validate_question", side_effect=lambda candidate, prior, **kwargs: real_validate(candidate, prior, fetcher=kwargs["fetcher"], resolver=lambda host: True)):
            status, result = self.post_file(content)
        self.assertEqual(status, 200)
        self.assertEqual(result["added"][0]["row"], 5)


if __name__ == "__main__": unittest.main()
