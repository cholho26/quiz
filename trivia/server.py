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

from admin.validate import next_question_id, validate_question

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
        if requested_path == "/data/questions.json":
            self.send_header("Cache-Control", "no-cache")
        elif requested_path in ("/admin", "/admin.html"):
            self.send_header("Cache-Control", "no-store")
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


def main():
    try: port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    except ValueError: raise SystemExit("Usage: python trivia/server.py [port]")
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Serving trivia at http://127.0.0.1:{port}")
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__ == "__main__": main()
