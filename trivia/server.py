"""Local static web server and trivia administrator API (standard library only)."""
from __future__ import annotations

import hmac
import json
import secrets
import sys
import threading
import time
from datetime import date
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from admin.validate import CATEGORIES, fetch_page, next_question_id, normalize_question, validate_question
from admin.xlsx import MAX_UPLOAD, read_workbook, write_workbook

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
MAX_REQUEST = 64 * 1024
TOKEN_LIFETIME = 8 * 60 * 60
lock = threading.RLock()
tokens = {}
failures = {}


def load_password():
    path = ROOT / "admin.local.json"
    if not path.exists(): return None
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("password")
        return value if isinstance(value, str) and value else None
    except (OSError, ValueError, AttributeError):
        return None


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_json(path, value):
    temp = path.with_name(path.name + f".{secrets.token_hex(6)}.tmp")
    try:
        temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temp.replace(path)
    finally:
        if temp.exists(): temp.unlink()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, fmt, *args):
        super().log_message(fmt, *args)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        requested_path = urlsplit(self.path).path
        if requested_path.startswith(("/js/", "/css/")) or requested_path in ("/", "/index.html", "/admin", "/admin.html", "/data/questions.json"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def static_path_allowed(self):
        """Allow only the public app files after the handler's URL translation."""
        raw_path = urlsplit(self.path).path
        if "%" in raw_path or "\\" in raw_path or "//" in raw_path:
            return False
        if any(part in (".", "..") for part in raw_path.split("/")):
            return False

        try:
            resolved_root = ROOT.resolve()
            resolved_file = Path(self.translate_path(self.path)).resolve()
            relative = resolved_file.relative_to(resolved_root)
        except (OSError, RuntimeError, ValueError):
            return False

        # Compare exact spelling even on case-insensitive filesystems.
        parts = relative.parts
        if raw_path != "/" + "/".join(parts):
            return False
        if parts in (("index.html",), ("admin.html",), ("data", "questions.json")):
            return resolved_file.is_file()
        return len(parts) >= 2 and parts[0] in ("css", "js") and resolved_file.is_file()

    def send_json(self, status, value):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        requested_path = urlsplit(self.path).path
        if requested_path in ("/api/admin/export.xlsx", "/api/admin/template.xlsx"):
            if not self.authorized():
                self.send_json(401, {"error": "관리자 로그인이 필요합니다"}); return
            try:
                sheets = self.export_sheets() if requested_path.endswith("export.xlsx") else {name: [self.xlsx_headers()] for name in CATEGORIES}
                body = write_workbook(sheets)
                filename = f"trivia-questions-{date.today():%Y%m%d}.xlsx" if requested_path.endswith("export.xlsx") else "trivia-template.xlsx"
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers(); self.wfile.write(body)
            except Exception as exc: self.send_json(500, {"error": f"엑셀을 만들지 못했습니다: {exc}"})
            return
        if requested_path.startswith("/api/"):
            self.send_json(404, {"error": "Not found"}); return
        if requested_path == "/": self.path = "/index.html"
        if requested_path == "/admin": self.path = "/admin.html"
        if not self.static_path_allowed():
            self.send_error(404, "Not found")
            return
        super().do_GET()

    def body_json(self):
        try: length = int(self.headers.get("Content-Length", "0"))
        except ValueError: raise ValueError("Content-Length 오류")
        if length < 0 or length > MAX_REQUEST: raise OverflowError("요청 본문은 64KB 이하여야 합니다")
        raw = self.rfile.read(length)
        value = json.loads(raw.decode("utf-8"))
        if not isinstance(value, dict): raise ValueError("JSON 객체가 필요합니다")
        return value

    def authorized(self):
        header = self.headers.get("Authorization", "")
        if not header.startswith("Bearer "): return False
        token = header[7:]
        expires = tokens.get(token)
        if expires is None or expires < time.time():
            tokens.pop(token, None); return False
        return True

    def do_POST(self):
        path = urlsplit(self.path).path
        if not path.startswith("/api/admin/"):
            self.send_json(404, {"error": "Not found"}); return
        if path == "/api/admin/import":
            self.import_workbook(); return
        try:
            body = self.body_json()
        except OverflowError as exc:
            self.send_json(413, {"error": str(exc)}); return
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.send_json(400, {"error": f"잘못된 JSON: {exc}"}); return

        if path == "/api/admin/login":
            password = load_password()
            if password is None:
                self.send_json(503, {"error": "trivia/admin.local.json에 관리자 비밀번호를 설정하세요"}); return
            ip = self.client_address[0]
            now = time.time()
            with lock:
                count, blocked_until = failures.get(ip, (0, 0))
                if blocked_until > now:
                    self.send_json(429, {"error": "로그인 실패가 누적되어 60초간 차단되었습니다"}); return
                supplied = body.get("password")
                ok = isinstance(supplied, str) and hmac.compare_digest(supplied.encode(), password.encode())
                if not ok:
                    count += 1
                    failures[ip] = (0, now + 60) if count >= 5 else (count, 0)
                    self.send_json(401, {"error": "비밀번호가 올바르지 않습니다"}); return
                failures.pop(ip, None)
                token = secrets.token_hex(32)
                tokens[token] = now + TOKEN_LIFETIME
            self.send_json(200, {"token": token}); return

        if not self.authorized():
            self.send_json(401, {"error": "관리자 로그인이 필요합니다"}); return
        if path not in ("/api/admin/check", "/api/admin/questions"):
            self.send_json(404, {"error": "Not found"}); return
        try:
            with lock:
                questions = read_json(DATA / "questions.json")
                checks = validate_question(body, questions)
                passed = all(item["ok"] for item in checks)
                if path.endswith("/check"):
                    self.send_json(200, {"ok": passed, "checks": checks}); return
                if not passed:
                    self.send_json(422, {"ok": False, "checks": checks}); return
                question_id = next_question_id(body["category"], questions)
                stored_sources = [{key: source[key] for key in ("publisher", "title", "url")} for source in body["sources"]]
                record = {"id": question_id, "category": body["category"], "question": body["question"].strip(), "choices": [x.strip() for x in body["choices"]], "answer": body["answer"], "explanation": body["explanation"].strip(), "sources": stored_sources, "verifiedAt": date.today().isoformat()}
                old_checks = read_json(DATA / "source-checks.json")
                new_checks = []
                for source in body["sources"]:
                    words = source.get("keywords") if isinstance(source.get("keywords"), list) else []
                    words = [word.strip() for word in words if isinstance(word, str) and word.strip()]
                    new_checks.append({"id": question_id, "url": source["url"], "keywords": words, "method": "auto"})
                atomic_json(DATA / "questions.json", questions + [record])
                atomic_json(DATA / "source-checks.json", old_checks + new_checks)
            self.send_json(200, {"ok": True, "id": question_id, "checks": checks})
        except Exception as exc:
            self.send_json(500, {"error": f"서버 오류: {exc}"})

    @staticmethod
    def xlsx_headers():
        return ["카테고리", "문제", "보기1", "보기2", "보기3", "보기4", "정답(1~4)", "해설",
                *[f"출처{i} {field}" for i in range(1, 4) for field in ("기관", "제목", "URL", "키워드")]]

    def export_sheets(self):
        questions = read_json(DATA / "questions.json")
        checks = read_json(DATA / "source-checks.json")
        keywords = {(item.get("id"), item.get("url")): item.get("keywords", []) for item in checks}
        sheets = {name: [self.xlsx_headers()] for name in CATEGORIES}
        for question in questions:
            row = [question.get("category", ""), question.get("question", ""), *question.get("choices", ["", "", "", ""]),
                   str(int(question.get("answer", 0)) + 1), question.get("explanation", "")]
            for index in range(3):
                source = question.get("sources", [])[index] if index < len(question.get("sources", [])) else {}
                row.extend([source.get("publisher", ""), source.get("title", ""), source.get("url", ""),
                            ", ".join(keywords.get((question.get("id"), source.get("url")), []))])
            sheets.setdefault(question.get("category", ""), [self.xlsx_headers()]).append(row)
        return {name: sheets[name] for name in CATEGORIES}

def import_workbook(self):
    if not self.authorized():
        self.send_json(401, {"error": "관리자 로그인이 필요합니다"})
        return
    if self.headers.get_content_type() != "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
        self.send_json(415, {"error": "엑셀 통합 문서 Content-Type으로 .xlsx 파일을 업로드해 주세요"})
        return
    try:
        length = int(self.headers.get("Content-Length", "0"))
    except ValueError:
        length = 0
    if length <= 0 or length > MAX_UPLOAD:
        self.send_json(413, {"error": "업로드 파일은 2MB 이하여야 합니다"})
        return
    try:
        sheets = read_workbook(self.rfile.read(length))
    except (ValueError, OSError) as exc:
        self.send_json(400, {"error": str(exc)})
        return

    added, rejected, candidates = [], [], []
    try:
        questions_snapshot = read_json(DATA / "questions.json")
        fetch_cache = {}

        def cached_fetch(url):
            if url not in fetch_cache:
                try:
                    fetch_cache[url] = (True, fetch_page(url))
                except Exception as exc:
                    fetch_cache[url] = (False, exc)
            ok, result = fetch_cache[url]
            if not ok:
                raise result
            return result

        headers = self.xlsx_headers()
        category_header = headers[0]
        labels = {
            "category": headers[0], "question": headers[1],
            "choices": headers[2:6], "answer": headers[6], "explanation": headers[7],
        }
        source_labels = [headers[8 + i * 4:12 + i * 4] for i in range(3)]
        preliminarily_accepted = []
        for sheet_name, rows in sheets.items():
            if not rows or not any(str(value).strip() for row in rows for value in row):
                continue
            if not any(str(value).strip() for value in rows[0]):
                rejected.append({"sheet": sheet_name, "row": 1, "question": "", "reasons": ["머리글 행이 없습니다"]})
                continue
            header_map = {str(value).strip(): index for index, value in enumerate(rows[0])}
            if category_header not in header_map:
                rejected.append({"sheet": sheet_name, "row": 1, "question": "", "reasons": ["머리글 행에 카테고리 열이 없습니다"]})
                continue
            for row_number, row in enumerate(rows[1:], 2):
                if not any(str(value).strip() for value in row):
                    continue

                def value(label):
                    index = header_map.get(label)
                    return str(row[index]).strip() if index is not None and index < len(row) else ""

                try:
                    answer_value = float(value(labels["answer"]))
                    answer = int(answer_value) - 1 if answer_value.is_integer() else -1
                except ValueError:
                    answer = -1
                sources = []
                for source_header in source_labels:
                    publisher, title, url, raw_keywords = (value(label) for label in source_header)
                    if any((publisher, title, url, raw_keywords)):
                        sources.append({
                            "publisher": publisher, "title": title, "url": url,
                            "keywords": [word.strip() for word in raw_keywords.split(",") if word.strip()],
                        })
                candidate = {
                    "category": value(labels["category"]), "question": value(labels["question"]),
                    "choices": [value(label) for label in labels["choices"]], "answer": answer,
                    "explanation": value(labels["explanation"]), "sources": sources,
                }
                checks = validate_question(candidate, questions_snapshot + preliminarily_accepted, fetcher=cached_fetch)
                reasons = [item["message"] for item in checks if not item["ok"]]
                if reasons:
                    rejected.append({"sheet": sheet_name, "row": row_number, "question": candidate["question"], "reasons": reasons})
                else:
                    candidates.append((sheet_name, row_number, candidate))
                    preliminarily_accepted.append({"question": candidate["question"], "sources": candidate["sources"]})

        with lock:
            questions = read_json(DATA / "questions.json")
            old_checks = read_json(DATA / "source-checks.json")
            accepted, new_checks = [], []
            seen_questions = {normalize_question(item.get("question")) for item in questions}
            seen_urls = {source.get("url") for item in questions for source in item.get("sources", [])}
            for sheet_name, row_number, candidate in candidates:
                normalized = normalize_question(candidate["question"])
                urls = [source["url"] for source in candidate["sources"]]
                reasons = []
                if normalized in seen_questions:
                    reasons.append("검증 후 중복 문제가 추가되었습니다")
                if any(url in seen_urls for url in urls) or len(set(urls)) != len(urls):
                    reasons.append("검증 후 출처 URL이 추가되었거나 중복되었습니다")
                if reasons:
                    rejected.append({"sheet": sheet_name, "row": row_number, "question": candidate["question"], "reasons": reasons})
                    continue
                question_id = next_question_id(candidate["category"], questions + accepted)
                record = {
                    "id": question_id, "category": candidate["category"], "question": candidate["question"],
                    "choices": candidate["choices"], "answer": candidate["answer"], "explanation": candidate["explanation"],
                    "sources": [{key: source[key] for key in ("publisher", "title", "url")} for source in candidate["sources"]],
                    "verifiedAt": date.today().isoformat(),
                }
                accepted.append(record)
                seen_questions.add(normalized)
                seen_urls.update(urls)
                for source in candidate["sources"]:
                    new_checks.append({"id": question_id, "url": source["url"], "keywords": source["keywords"], "method": "auto"})
                added.append({"sheet": sheet_name, "row": row_number, "id": question_id})
            if accepted:
                atomic_json(DATA / "questions.json", questions + accepted)
                atomic_json(DATA / "source-checks.json", old_checks + new_checks)
        self.send_json(200, {"added": added, "rejected": rejected})
    except Exception as exc:
        self.send_json(500, {"error": f"서버 오류: {exc}"})


Handler.import_workbook = import_workbook


def main():
    try: port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    except ValueError: raise SystemExit("Usage: python trivia/server.py [port]")
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Serving trivia at http://127.0.0.1:{port}")
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__ == "__main__": main()
