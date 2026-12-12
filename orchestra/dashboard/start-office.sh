#!/usr/bin/env bash
# 에이전트 오피스 실행 (Python 3 필요)
cd "$(dirname "$0")"
(sleep 1; (command -v open >/dev/null && open http://127.0.0.1:8765/office) || (command -v xdg-open >/dev/null && xdg-open http://127.0.0.1:8765/office)) >/dev/null 2>&1 &
exec python3 server.py
