@echo off
rem 에이전트 오피스 실행: 서버를 켜고 브라우저를 엽니다 (Python 3 필요)
cd /d "%~dp0"
start "" http://127.0.0.1:8765/office
python server.py
