"""Reusable question validation and safe source-page fetching."""
from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = {"한국사": "kh", "과학": "sc", "지리": "ge", "일반상식": "gk"}
MAX_BYTES = 2 * 1024 * 1024


def normalize_question(value):
    return re.sub(r"[\W_]+", "", str(value or "").casefold(), flags=re.UNICODE)


def safe_public_host(host, resolver=socket.getaddrinfo):
    try:
        records = resolver(host, None, type=socket.SOCK_STREAM)
        addresses = {record[4][0].split("%", 1)[0] for record in records}
        return bool(addresses) and all(ipaddress.ip_address(ip).is_global for ip in addresses)
    except (OSError, ValueError):
        return False


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 3

    def __init__(self, resolver=safe_public_host):
        super().__init__()
        self.resolver = resolver

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        if parsed.scheme != "https" or not parsed.hostname or not self.resolver(parsed.hostname):
            raise urllib.error.HTTPError(newurl, code, "Unsafe redirect target", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_page(url, *, timeout=15, max_bytes=MAX_BYTES, resolver=safe_public_host):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or not resolver(parsed.hostname):
        raise ValueError("공개 HTTPS 주소가 아닙니다")
    opener = urllib.request.build_opener(SafeRedirectHandler(resolver))
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with opener.open(request, timeout=timeout) as response:
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}")
        content_type = response.headers.get_content_charset() or "utf-8"
        body = response.read(max_bytes + 1)
        if len(body) > max_bytes:
            raise ValueError("페이지가 2MB를 초과합니다")
        return body.decode(content_type, errors="replace")


def page_text(document):
    document = re.sub(r"<(script|style)\b[^>]*>.*?</\1\s*>", " ", document, flags=re.I | re.S)
    return html.unescape(re.sub(r"<[^>]*>", " ", document))


def _answer_matches(answer, text):
    answer = html.unescape(str(answer or "")).strip().casefold()
    text = html.unescape(text).casefold()
    if not answer:
        return False
    if answer in text:
        return True
    # A parenthetical note may add context to an otherwise verifiable answer.
    core = answer.split("(", 1)[0].strip()
    if core and core != answer:
        compact_core = re.sub(r"\s+", "", core)
        compact_text = re.sub(r"\s+", "", text)
        return compact_core in compact_text
    return False


def _domain_allowed(host, rules):
    host = host.rstrip(".").lower()
    if any(host == item or host.endswith("." + item) for item in rules.get("denied", [])):
        return False
    return host in {item.lower() for item in rules.get("domains", [])} or any(
        host.endswith(suffix.lower()) for suffix in rules.get("suffixes", [])
    )


def validate_question(candidate, existing_questions=None, *, fetcher=fetch_page, trusted_path=None, resolver=safe_public_host):
    """Return a list of {name, ok, message}; pass fetcher/resolver for offline tests."""
    existing_questions = existing_questions or []
    trusted_path = Path(trusted_path) if trusted_path else ROOT / "admin" / "trusted_domains.json"
    rules = json.loads(trusted_path.read_text(encoding="utf-8"))
    checks = []

    def add(name, ok, message):
        checks.append({"name": name, "ok": bool(ok), "message": message})

    choices = candidate.get("choices")
    valid_choices = isinstance(choices, list) and len(choices) == 4 and all(isinstance(x, str) and x.strip() for x in choices) and len({x.strip() for x in choices}) == 4
    answer = candidate.get("answer")
    valid_answer = isinstance(answer, int) and not isinstance(answer, bool) and 0 <= answer <= 3
    category = candidate.get("category")
    valid = isinstance(category, str) and category in CATEGORIES and isinstance(candidate.get("question"), str) and bool(candidate.get("question", "").strip()) and isinstance(candidate.get("explanation"), str) and bool(candidate.get("explanation", "").strip()) and valid_choices and valid_answer
    add("형식", valid, "문항 형식이 올바릅니다" if valid else "카테고리, 문제, 해설, 보기 4개(빈칸·중복 없음), 정답 0~3을 확인하세요")

    normalized = normalize_question(candidate.get("question"))
    duplicate = bool(normalized) and any(normalize_question(q.get("question")) == normalized for q in existing_questions)
    add("중복 문제", not duplicate, "중복 문제가 없습니다" if not duplicate else "같은 문장으로 등록된 문제가 있습니다")

    sources = candidate.get("sources")
    sources = sources if isinstance(sources, list) else []
    urls, publishers = set(), set()
    source_errors = []
    parsed_sources = []
    existing_urls = {s.get("url") for q in existing_questions for s in q.get("sources", [])}
    for source in sources:
        if not isinstance(source, dict):
            source_errors.append("출처 항목 형식 오류"); continue
        url = source.get("url", "")
        publisher = source.get("publisher", "").strip() if isinstance(source.get("publisher"), str) else ""
        title = source.get("title", "").strip() if isinstance(source.get("title"), str) else ""
        try:
            parsed = urllib.parse.urlsplit(url)
            host = parsed.hostname or ""
            well_formed = parsed.scheme == "https" and host and parsed.port in (None, 443) and not parsed.username and not parsed.password
        except (TypeError, ValueError):
            well_formed, host, parsed = False, "", None
        if not well_formed:
            source_errors.append("HTTPS URL이 필요합니다"); continue
        if not publisher or not title:
            source_errors.append("출처 기관명과 자료 제목이 필요합니다")
        path = parsed.path or "/"
        if (path == "/" and not parsed.query) or re.search(r"\.pdf(?:$|[?#])|download|filedown", url, re.I):
            source_errors.append("홈페이지, PDF, 다운로드 주소는 사용할 수 없습니다")
        if url in urls or url in existing_urls:
            source_errors.append("이미 사용 중인 출처 URL입니다")
        urls.add(url)
        if publisher: publishers.add(publisher.casefold())
        parsed_sources.append((source, url, host))
    source_ok = len(sources) >= 2 and len(publishers) >= 2 and not source_errors
    add("출처", source_ok, "서로 다른 기관의 출처 2곳 이상입니다" if source_ok else ("; ".join(source_errors) or "서로 다른 출처 기관과 URL 2곳 이상이 필요합니다"))

    domains_ok = all(_domain_allowed(host, rules) for _, _, host in parsed_sources) and len(parsed_sources) == len(sources)
    add("신뢰 도메인", domains_ok, "모든 출처 도메인이 허용 목록에 있습니다" if domains_ok else "허용되지 않은 도메인이 포함되어 있습니다")

    keywords_by_source = []
    keyword_errors = []
    for index, source in enumerate(sources, 1):
        raw_keywords = source.get("keywords") if isinstance(source, dict) else None
        keywords = [word.strip() for word in raw_keywords if isinstance(word, str) and word.strip()] if isinstance(raw_keywords, list) else []
        keywords_by_source.append(keywords)
        if len({word.casefold() for word in keywords}) < 2:
            keyword_errors.append(f"출처 {index}: 본문 확인 키워드 2개 이상이 필요합니다")
    keywords_ok = bool(sources) and not keyword_errors
    add("확인 키워드", keywords_ok, "모든 출처에 확인 키워드가 2개 이상 있습니다" if keywords_ok else "; ".join(keyword_errors))

    # Only fetch after all structural and allowlist checks pass.
    fetch_ok, fetch_messages = True, []
    fetched_sources = []
    if source_ok and domains_ok and keywords_ok and valid:
        for (source, url, host), keywords in zip(parsed_sources, keywords_by_source):
            if not resolver(host):
                fetch_ok = False; fetch_messages.append(f"{host}: 사설 또는 확인 불가 IP")
                fetched_sources.append((source, url, None))
                continue
            try:
                text = page_text(fetcher(url))
                fetched_sources.append((source, url, text))
                missing = [word for word in keywords if word.casefold() not in text.casefold()]
                if missing:
                    fetch_ok = False; fetch_messages.append(f"{url}: 키워드 확인 실패 ({', '.join(missing)})")
            except Exception as exc:
                fetched_sources.append((source, url, None))
                fetch_ok = False; fetch_messages.append(f"{url}: {exc}")
    else:
        fetch_ok = False
        fetch_messages.append("앞선 형식·출처·도메인·키워드 검사를 통과해야 본문을 확인합니다")
    add("본문 확인", fetch_ok, "모든 출처에서 키워드를 확인했습니다" if fetch_ok else "; ".join(fetch_messages))

    if valid and source_ok and domains_ok and keywords_ok:
        answer_text = choices[answer]
        matching_sources = [url for _, url, text in fetched_sources if text is not None and _answer_matches(answer_text, text)]
        answer_ok = bool(matching_sources)
        answer_message = ("정답을 확인했습니다: " + ", ".join(matching_sources)) if answer_ok else "정답을 확인할 수 있는 출처 본문이 없습니다"
    else:
        answer_ok = False
        answer_message = "앞선 형식·출처·도메인·키워드 검사를 통과해야 정답을 확인합니다"
    add("정답 확인", answer_ok, answer_message)
    return checks


def next_question_id(category, questions):
    prefix = CATEGORIES[category]
    numbers = []
    for item in questions:
        match = re.fullmatch(re.escape(prefix) + r"-(\d+)", item.get("id", ""))
        if match: numbers.append(int(match.group(1)))
    return f"{prefix}-{max(numbers, default=0) + 1:03d}"
