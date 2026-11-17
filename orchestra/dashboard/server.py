"""Local dashboard for the Claude -> Antigravity -> Codex orchestra.

Reads only local files:
  - orchestra/runs/<run>/run.json, events.jsonl   (written by the orchestra scripts)
  - ~/.claude/projects/<this-project>/**/*.jsonl  (Claude Code session logs, for Claude's token usage)
Serves http://127.0.0.1:8765 (localhost only). Standard library only.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent                      # project folder
RUNS = ROOT / "orchestra" / "runs"
CLAUDE_DIR = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(ROOT))
PORT = int(os.environ.get("ORCHESTRA_PORT", "8765"))
JUDGE_TAIL = timedelta(minutes=10)             # Claude's reporting time after a PASS


def parse_ts(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat() if dt else None


def read_jsonl(path):
    out = []
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    except OSError:
        pass
    return out


# ---------- Claude usage from session logs (cached by file size) ----------
_claude_cache = {}   # path -> (size, {msg_id: (ts, usage)})


def claude_messages():
    msgs = {}
    if not CLAUDE_DIR.is_dir():
        return []
    for p in CLAUDE_DIR.rglob("*.jsonl"):
        try:
            size = p.stat().st_size
        except OSError:
            continue
        cached = _claude_cache.get(p)
        if not cached or cached[0] != size:
            per = {}
            for o in read_jsonl(p):
                if o.get("type") != "assistant":
                    continue
                m = o.get("message") or {}
                u = m.get("usage")
                ts = parse_ts(o.get("timestamp"))
                if not u or not ts:
                    continue
                per[m.get("id") or o.get("uuid")] = (ts, u)
            _claude_cache[p] = (size, per)
            cached = _claude_cache[p]
        msgs.update(cached[1])
    return list(msgs.values())


def claude_usage(msgs, start, end):
    tot = {"input": 0, "cached": 0, "output": 0, "calls": 0}
    if not start:
        return tot
    for ts, u in msgs:
        if ts >= start and (end is None or ts <= end):
            tot["input"] += int(u.get("input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0)
            tot["cached"] += int(u.get("cache_read_input_tokens") or 0)
            tot["output"] += int(u.get("output_tokens") or 0)
            tot["calls"] += 1
    return tot


# ---------- runs ----------
def list_run_dirs():
    if not RUNS.is_dir():
        return []
    dirs = [d for d in RUNS.iterdir() if d.is_dir()]
    return sorted(dirs, key=lambda d: parse_ts(run_meta(d)["created"]) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)


def run_meta(d):
    meta = {}
    p = d / "run.json"
    if p.exists():
        try:
            meta = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            meta = {}
    meta.setdefault("id", d.name)
    meta.setdefault("title", d.name)
    if not meta.get("created"):
        meta["created"] = iso(datetime.fromtimestamp(d.stat().st_ctime, timezone.utc))
    return meta


def empty_tokens():
    return {"input": 0, "cached": 0, "output": 0}


def build_run(d, msgs, next_created=None):
    meta = run_meta(d)
    events = read_jsonl(d / "events.jsonl")
    for e in events:
        e["_ts"] = parse_ts(e.get("ts"))
    events = [e for e in events if e["_ts"]]
    events.sort(key=lambda e: e["_ts"])
    now = datetime.now(timezone.utc)
    if not events:   # run made before progress logging existed
        z = {"tokens": empty_tokens(), "state": "idle", "activity": "", "activity_ts": None, "total": 0}
        return {"id": meta["id"], "title": meta["title"], "created": meta["created"], "state": "nolog",
                "ended": None, "note": "진행 기록 없음", "elapsed_sec": 0, "stages": [], "activities": [],
                "agents": {a: dict(z) for a in ("claude", "antigravity", "codex")}, "total_tokens": 0}

    stages, activities = [], []
    agents = {a: {"tokens": empty_tokens(), "state": "idle", "activity": "", "activity_ts": None}
              for a in ("claude", "antigravity", "codex")}
    run_state, run_end, run_note = "running", None, ""

    def open_stage(agent, stage=None):
        for s in reversed(stages):
            if s["agent"] == agent and s["end"] is None and (stage is None or s["stage"] == stage):
                return s
        return None

    for e in events:
        t, a = e.get("type"), e.get("agent")
        if t == "stage":
            if e.get("state") == "start":
                prev = open_stage(a, e.get("stage"))
                if prev:                              # a stage restarted without closing
                    prev["end"], prev["state"] = e["_ts"], "done"
                stages.append({"agent": a, "stage": e.get("stage"), "attempt": e.get("attempt") or 1,
                               "start": e["_ts"], "end": None, "state": "running",
                               "note": e.get("note", ""), "verdict": None, "tokens": empty_tokens()})
            else:
                s = open_stage(a, e.get("stage"))
                if s is None and a == "claude":      # e.g. a closing event with no recorded start
                    continue
                if s:
                    s["end"], s["state"] = e["_ts"], e.get("state", "done")
                    if e.get("note"):
                        s["note"] = e["note"]
                    if e.get("verdict"):
                        s["verdict"] = e["verdict"]
        elif t == "activity":
            activities.append({"ts": e["_ts"], "agent": a, "text": e.get("text", "")})
            if a in agents:
                agents[a]["activity"], agents[a]["activity_ts"] = e.get("text", ""), e["_ts"]
        elif t == "usage" and a in agents:
            tok = {k: int(e.get(k) or 0) for k in ("input", "cached", "output")}
            for k, v in tok.items():
                agents[a]["tokens"][k] += v
            s = open_stage(a)
            if s:
                for k, v in tok.items():
                    s["tokens"][k] += v
        elif t == "run":
            run_state, run_end, run_note = e.get("state", "done"), e["_ts"], e.get("note", "")

    # Claude's tokens come from the session logs, per Claude stage window.
    created = parse_ts(meta.get("created")) or (events[0]["_ts"] if events else None)
    cap = now if next_created is None else min(now, next_created)
    for s in stages:
        if s["agent"] != "claude":
            continue
        end = s["end"]
        if end is None:
            if run_end is not None and s["stage"] == "judge":
                end = min(cap, run_end + JUDGE_TAIL)
                s["state"] = "done" if end < now else "running"
                if end < now:
                    s["end"] = end
            else:
                end = cap
        u = claude_usage(msgs, s["start"], end)
        s["tokens"] = {k: u[k] for k in ("input", "cached", "output")}
        s["calls"] = u["calls"]
    window_end = min(cap, run_end + JUDGE_TAIL) if run_end else cap
    cu = claude_usage(msgs, created, window_end)
    agents["claude"]["tokens"] = {k: cu[k] for k in ("input", "cached", "output")}
    agents["claude"]["calls"] = cu["calls"]

    for a, info in agents.items():
        st = open_stage(a)
        if st and st["state"] == "running":
            info["state"] = "working"
            info["stage"] = st["stage"]
        elif any(s["agent"] == a for s in stages):
            info["state"] = "done"
    if run_state == "running" and stages and all(s["state"] != "running" for s in stages):
        run_state = "waiting"
    if run_state == "running" and stages and stages[-1]["state"] == "error":
        run_state = "error"

    def total(tk):
        return tk["input"] + tk["cached"] + tk["output"]

    return {
        "id": meta["id"], "title": meta["title"], "created": iso(created),
        "state": run_state, "ended": iso(run_end), "note": run_note,
        "elapsed_sec": int(((run_end or now) - created).total_seconds()) if created else 0,
        "stages": [{**s, "start": iso(s["start"]), "end": iso(s["end"]),
                    "duration_sec": int(((s["end"] or now) - s["start"]).total_seconds())} for s in stages],
        "agents": {a: {**v, "activity_ts": iso(v["activity_ts"]), "total": total(v["tokens"])} for a, v in agents.items()},
        "activities": [{**x, "ts": iso(x["ts"])} for x in activities[-60:]][::-1],
        "total_tokens": sum(total(v["tokens"]) for v in agents.values()),
    }


def state(selected):
    msgs = claude_messages()
    dirs = list_run_dirs()
    runs, detail = [], None
    newer_created = None
    for d in dirs:                              # newest first
        r = build_run(d, msgs, newer_created)
        newer_created = parse_ts(r["created"])
        runs.append({k: r[k] for k in ("id", "title", "created", "state", "total_tokens", "elapsed_sec")})
        if (selected and r["id"] == selected) or (not selected and detail is None):
            detail = r
    return {"now": iso(datetime.now(timezone.utc)), "runs": runs, "run": detail,
            "claude_log_found": CLAUDE_DIR.is_dir()}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, body, ctype):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            self.send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif url.path == "/api/state":
            sel = (parse_qs(url.query).get("run") or [None])[0]
            try:
                self.send(200, json.dumps(state(sel), ensure_ascii=False), "application/json; charset=utf-8")
            except Exception as ex:  # keep the dashboard alive on a bad log line
                self.send(500, json.dumps({"error": str(ex)}), "application/json")
        else:
            self.send(404, "not found", "text/plain")


if __name__ == "__main__":
    print(f"Orchestra dashboard: http://127.0.0.1:{PORT}  (runs: {RUNS})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
