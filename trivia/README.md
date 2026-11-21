# 상식 퀴즈

파이썬 표준 라이브러리 기반의 한국어 퀴즈입니다. 일반 플레이에는 서버가 정적 파일과 문제 데이터를 제공하며, 관리자 화면에서는 문항을 추가할 수 있습니다.

## 실행 방법

저장소 루트에서 `python trivia/server.py`를 실행하고 <http://127.0.0.1:8000/>에 접속합니다. 포트는 `python trivia/server.py 8080`처럼 지정할 수 있습니다. 서버는 로컬 컴퓨터의 `127.0.0.1`에서만 수신합니다.

화면 흐름은 인트로의 "플레이어로 입장하기" → 닉네임·카테고리 선택 → 퀴즈 → 결과 또는 순위표이며, "관리자로 입장하기"를 선택하면 관리자 페이지가 열립니다. 결과와 순위표에서 처음 화면으로 돌아가면 닉네임·카테고리 선택 화면이 열립니다.

## 테스트 방법

관리자 비밀번호를 설정하려면 `trivia/admin.local.example.json`을 참고해 `trivia/admin.local.json`을 만들고 `password` 값을 지정합니다. 실제 설정 파일은 Git에서 제외됩니다. 서버를 실행한 뒤 <http://127.0.0.1:8000/admin.html>에서 로그인할 수 있습니다. 관리자 페이지에서 카테고리, 문제, 보기·정답, 해설, 출처와 본문 확인 키워드를 입력한 뒤 먼저 검사하거나 검사와 함께 저장합니다. 출처 확인은 입력한 공개 HTTPS 페이지에 요청을 보내므로 인터넷 연결이 필요합니다.

저장소 루트에서 `node --test trivia/tests/`로 JavaScript 테스트를, `python -m unittest discover -s trivia/tests_py`로 파이썬 검증기와 API 테스트를 실행합니다.

관리자 엑셀 기능은 로그인 후 문항 엑셀을 내려받거나 빈 양식을 내려받아 사용할 수 있습니다. 양식의 첫 행 머리글은 이름으로 인식하므로 열 순서를 바꿔도 됩니다. `카테고리`, `문제`, `보기1`~`보기4`, `정답(1~4)`, `해설`을 채우고, 출처마다 기관·제목·HTTPS URL·본문 확인 키워드를 입력합니다. 키워드는 쉼표로 구분하며 출처는 서로 다른 기관 두 곳 이상이어야 합니다. 작성한 `.xlsx` 파일을 관리자 화면에서 올리면 각 문항의 출처·정답을 검사하고, 통과한 문항만 추가합니다. 한 번에 최대 200행, 파일 크기 2MB까지 처리합니다.

출처 목록과 자동 점검 결과는 `trivia/data/SOURCES.md`, `trivia/data/source-checks.json`에 있습니다. 출처 URL 자동 확인은 저장소 루트에서 `node trivia/tools/verify-sources.js`로 실행합니다.

## 폴더 구조

- `index.html`, `css/style.css`: 퀴즈 화면과 스타일
- `admin.html`, `js/admin.js`, `css/admin.css`: 로컬 관리자 화면
- `server.py`, `admin/`: 로컬 HTTP 서버, 관리자 API와 출처 검증
- `js/app.js`: 화면 전환과 입력 처리
- `js/game.js`, `js/timer.js`: 게임 점수·문제 구성과 타이머
- `js/leaderboard.js`: 브라우저 순위 기록 저장, 검증, 정렬
- `data/`: 문제와 출처 검토 자료
- `tests/`: Node 내장 테스트
- `tools/`: 출처 확인 도구

## PRD 9장 완료 기준

| # | 완료 기준 | 확인 방법 | 결과 |
|---|---|---|---|
| 1 | 카테고리별 최대 10문제 | `category mode selects exactly ten questions from that category` | 테스트 |
| 2 | 전체 도전 40문제, 카테고리별 10개 | `full challenge has forty questions in category order, ten each` | 통과 |
| 3 | 보기 4개, 정답 하나 | `questions.test.js` 데이터 검증 | 통과 |
| 4 | 30초 타이머와 시간 초과 처리 | `timer.test.js`; 브라우저에서 30초 대기 → "시간 초과"·정답 표시, 10초 이하 경고 색 확인 | 통과 |
| 5 | 즉시 피드백, 해설·출처, 중복 선택 방지 | `game.test.js`; 브라우저에서 정답·오답·시간 초과 피드백, ✓/✗, 보기 잠김, 화면 숫자 = 보너스 확인 | 통과 |
| 6 | 보기 섞기 후 정답 유지 | `shuffled choices retain the correct answer across deterministic random streams` | 통과 |
| 7 | 정답 점수와 시간 보너스 | `scoring uses floored remaining seconds and awards no points for misses or timeouts` | 통과 |
| 8 | 결과 합계와 전체 카테고리 합계 | `summary totals match component sums and category aggregates` | 통과 |
| 9 | 새로고침 유지 및 모드별 정렬 | `leaderboard.test.js` 정렬·분리 테스트; 브라우저 새로고침 후 기록 유지·정렬 확인 | 통과 |
| 10 | 문제 데이터와 출처 형식 검증 | `questions.test.js` | 통과 |
| 11 | 점수 경계값 검증 | `scoring uses floored remaining seconds and awards no points for misses or timeouts` | 통과 |
| 12 | 출처 신뢰성 사람 검토 | 오퍼레이터가 2026-11-21 브라우저·스크립트로 80개 출처 확인, `node trivia/tools/verify-sources.js` 80/80 | 검토 완료 보고 |

브라우저 관리자 사용 경로는 `/admin.html`입니다. 전체 도전은 카테고리 순서대로 카테고리당 최대 10문제를 냅니다.
