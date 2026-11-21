import json
import http.client
import shutil
import sys
import time
import threading
import uuid
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from admin.validate import fetch_page, validate_question
import server

WORKSPACE = Path(__file__).resolve().parents[2]


class WorkspaceTempDir:
    """Create disposable test data inside the writable workspace."""
    def __enter__(self):
        self.path = WORKSPACE / (".test-tmp-" + uuid.uuid4().hex)
        self.path.mkdir()
        return str(self.path)

    def __exit__(self, exc_type, exc, traceback):
        shutil.rmtree(self.path)


def question(urls=None, publisher_names=None, keywords=None):
    urls = urls or ["https://science.nasa.gov/page/", "https://www.nasa.gov/page/"]
    publisher_names = publisher_names or ["NASA Science", "NASA"]
    keywords = keywords or [["Mars", "rover"], ["Mars", "rover"]]
    return {
        "category": "과학", "question": "화성 탐사차의 이름은?", "choices": ["Curiosity", "Apollo", "Voyager", "Pioneer"],
        "answer": 0, "explanation": "Curiosity는 화성 탐사차입니다.",
        "sources": [{"publisher": publisher_names[i], "title": "Mars rover", "url": urls[i], "keywords": keywords[i]}
                    for i in range(len(urls))],
    }


class ValidationTests(unittest.TestCase):
    def validate(self, value=None, existing=None, fetcher=None):
        return validate_question(value or question(), existing or [], fetcher=fetcher or (lambda url: "Mars rover Curiosity"), resolver=lambda host: True)

    def failed(self, checks, name):
        return next(check for check in checks if check["name"] == name)["ok"] is False

    def test_format_error(self):
        value = question(); value["choices"] = ["a", "a", "", "d"]
        self.assertTrue(self.failed(self.validate(value), "형식"))

    def test_requires_two_sources_and_two_publishers(self):
        self.assertTrue(self.failed(self.validate(question(["https://science.nasa.gov/page/"])), "출처"))
        self.assertTrue(self.failed(self.validate(question(publisher_names=["Same", "Same"])), "출처"))

    def test_denied_domain_and_homepage_and_pdf(self):
        self.assertTrue(self.failed(self.validate(question(["https://wikipedia.org/wiki/X", "https://www.nasa.gov/page/"])), "신뢰 도메인"))
        for url in ("https://science.nasa.gov/", "https://science.nasa.gov/file.pdf", "https://science.nasa.gov/download?id=2"):
            self.assertTrue(self.failed(self.validate(question([url, "https://www.nasa.gov/page/"])), "출처"), url)

    def test_trusted_suffix_allows_go_kr_and_keeps_wikipedia_denied(self):
        self.assertFalse(self.failed(self.validate(question(["https://new-agency.go.kr/page", "https://www.nasa.gov/page/"])), "신뢰 도메인"))
        self.assertTrue(self.failed(self.validate(question(["https://ko.wikipedia.org/wiki/X", "https://www.nasa.gov/page/"])), "신뢰 도메인"))

    def test_private_ip_is_rejected_before_fetch(self):
        with self.assertRaises(ValueError):
            fetch_page("https://127.0.0.1/admin", resolver=lambda host: False)
        self.assertTrue(self.failed(self.validate(question(["https://127.0.0.1/admin", "https://www.nasa.gov/page/"])), "신뢰 도메인"))

    def test_missing_keyword_fails(self):
        checks = self.validate(fetcher=lambda url: "unrelated page")
        self.assertTrue(self.failed(checks, "본문 확인"))

    def test_each_source_requires_two_keywords(self):
        value = question(keywords=[["Mars"], ["Mars", "rover"]])
        checks = self.validate(value)
        self.assertTrue(self.failed(checks, "확인 키워드"))
        self.assertTrue(self.failed(checks, "본문 확인"))

    def test_two_keywords_per_source_pass(self):
        self.assertTrue(all(item["ok"] for item in self.validate(question())))

    def test_duplicate_question_fails_after_normalization(self):
        prior = {"question": "화성 탐사차의 이름은?"}
        value = question(); value["question"] = " 화성   탐사차의 이름은 ? "
        self.assertTrue(self.failed(self.validate(value, [prior]), "중복 문제"))

    def test_valid_question_passes(self):
        self.assertTrue(all(item["ok"] for item in self.validate()))

    def test_answer_missing_from_all_sources_fails(self):
        value = question()
        value["choices"][0] = "위키백과 영어"
        checks = self.validate(value, fetcher=lambda url: "Mars rover")
        self.assertTrue(self.failed(checks, "정답 확인"))

    def test_answer_in_one_source_passes_and_pages_are_fetched_once(self):
        calls = []

        def fetcher(url):
            calls.append(url)
            return "Mars rover Curiosity" if "science.nasa.gov" in url else "Mars rover"

        checks = self.validate(fetcher=fetcher)
        answer_check = next(item for item in checks if item["name"] == "정답 확인")
        self.assertTrue(answer_check["ok"])
        self.assertIn("science.nasa.gov", answer_check["message"])
        self.assertEqual(len(calls), 2)

    def test_all_existing_source_hosts_are_trusted(self):
        data = json.loads((Path(server.ROOT) / "data" / "questions.json").read_text(encoding="utf-8"))
        rules = json.loads((Path(server.ROOT) / "admin" / "trusted_domains.json").read_text(encoding="utf-8"))
        import urllib.parse
        for item in data:
            candidate = {"category": item["category"], "question": item["question"], "choices": item["choices"], "answer": item["answer"], "explanation": item["explanation"],
                         "sources": [{**src, "keywords": [item["choices"][item["answer"]]]} for src in item["sources"]]}
            checks = validate_question(candidate, [], fetcher=lambda url: item["choices"][item["answer"]], resolver=lambda host: True)
            self.assertTrue(next(x for x in checks if x["name"] == "신뢰 도메인")["ok"], item["id"])
        trusted = set(rules["domains"])
        self.assertTrue(trusted)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True); cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close(); cls.thread.join(timeout=2)

    def post(self, path, value, token=None):
        request = urllib.request.Request(self.base + path, data=json.dumps(value).encode(), headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}, method="POST")
        try:
            response = urllib.request.urlopen(request); return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            try: return exc.code, json.loads(exc.read())
            finally: exc.close()

    def test_admin_without_token_is_401(self):
        status, _ = self.post("/api/admin/check", question())
        self.assertEqual(status, 401)

    def test_login_returns_32_byte_hex_token(self):
        with WorkspaceTempDir() as tmp:
            Path(tmp, "admin.local.json").write_text('{"password":"local-secret"}', encoding="utf-8")
            with patch.object(server, "ROOT", Path(tmp)):
                status, result = self.post("/api/admin/login", {"password": "local-secret"})
        self.assertEqual(status, 200)
        self.assertRegex(result["token"], r"^[0-9a-f]{64}$")

    def test_valid_question_appends_to_temporary_files(self):
        with WorkspaceTempDir() as tmp:
            root = Path(tmp); (root / "data").mkdir()
            (root / "data" / "questions.json").write_text("[]", encoding="utf-8")
            (root / "data" / "source-checks.json").write_text("[]", encoding="utf-8")
            old_root = server.DATA
            server.DATA = root / "data"
            try:
                with patch.object(server, "validate_question", return_value=[{"name": "test", "ok": True, "message": "ok"}]), patch.dict(server.tokens, {"test-token": time.time() + 60}):
                    status, result = self.post("/api/admin/questions", question(), token="test-token")
            finally:
                server.DATA = old_root
            self.assertEqual(status, 200); self.assertEqual(result["id"], "sc-001")
            saved = json.loads((root / "data" / "questions.json").read_text(encoding="utf-8"))
            checks = json.loads((root / "data" / "source-checks.json").read_text(encoding="utf-8"))
            self.assertEqual(len(saved), 1); self.assertEqual(len(checks), 2)
            self.assertEqual(checks[0]["method"], "auto")
            self.assertEqual(checks[0]["keywords"], question()["sources"][0]["keywords"])

    def test_static_server_only_serves_allowlisted_files(self):
        with WorkspaceTempDir() as tmp:
            root = Path(tmp)
            for directory in ("css", "js", "data", "admin", "tests_py", "tools"):
                (root / directory).mkdir()
            files = {
                "index.html": "index",
                "admin.html": "admin page",
                "admin.local.json": '{"password":"secret"}',
                "server.py": "server",
                "source-checks.json": "[]",
                "SOURCES.md": "sources",
                "README.md": "readme",
                "css/style.css": "body{}",
                "js/admin.js": "admin js",
                "js/app.js": "app js",
                "data/questions.json": "[]",
                "data/source-checks.json": "[]",
                "admin/validate.py": "private code",
                "tests_py/test_validate.py": "tests",
                "tools/verify-sources.js": "tool",
            }
            for name, content in files.items():
                (root / name).write_text(content, encoding="utf-8")
            with patch.object(server, "ROOT", root):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
                thread = threading.Thread(target=httpd.serve_forever, daemon=True); thread.start()
                try:
                    connection = http.client.HTTPConnection("127.0.0.1", httpd.server_port)
                    denied = [
                        "/admin.local.json", "/%61dmin.local.json", "/server.py",
                        "/admin/validate.py", "/source-checks.json", "/SOURCES.md",
                        "/admin/", "/tests_py/test_validate.py", "/tools/verify-sources.js",
                        "/README.md", "/ADMIN.HTML", "//admin.local.json",
                        "/../admin.local.json", "/%2e%2e/admin.local.json",
                        "/..%5cadmin.local.json",
                    ]
                    for path in denied:
                        connection.request("GET", path)
                        response = connection.getresponse(); response.read()
                        self.assertEqual(response.status, 404, path)
                        self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
                    for path in ("/index.html", "/admin.html", "/css/style.css", "/js/admin.js", "/js/app.js", "/data/questions.json"):
                        connection.request("GET", path)
                        response = connection.getresponse(); response.read()
                        self.assertEqual(response.status, 200, path)
                        self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
                        if path == "/admin.html":
                            self.assertEqual(response.getheader("Cache-Control"), "no-cache")
                        if path == "/data/questions.json":
                            self.assertEqual(response.getheader("Cache-Control"), "no-cache")
                        if path in ("/js/admin.js", "/js/app.js"):
                            self.assertEqual(response.getheader("Cache-Control"), "no-cache")
                finally:
                    connection.close(); httpd.shutdown(); httpd.server_close(); thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
