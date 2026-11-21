# 상식 퀴즈

정적 파일로 실행하는 한국어 퀴즈입니다. 별도 서버 코드나 외부 라이브러리는 사용하지 않습니다.

## 실행 방법

`trivia/index.html`을 브라우저에서 열거나 저장소 루트에서 `python -m http.server`를 실행한 뒤 `/trivia/`로 접속합니다. 브라우저의 보안 정책에 따라 ES 모듈과 문제 JSON을 불러오려면 정적 서버가 필요할 수 있습니다.

화면 흐름은 인트로의 "입장하기" → 닉네임·카테고리 선택 → 퀴즈 → 결과 또는 순위표입니다. 결과와 순위표에서 처음 화면으로 돌아가면 닉네임·카테고리 선택 화면이 열립니다.

## 테스트 방법

저장소 루트에서 `node --test trivia/tests/`를 실행합니다. Node 내장 테스트 러너로 문제 데이터, 게임·점수 규칙, 순위 저장과 정렬을 확인합니다.

출처 목록과 자동 점검 결과는 `trivia/data/SOURCES.md`, `trivia/data/source-checks.json`에 있습니다. 출처 URL 자동 확인은 저장소 루트에서 `node trivia/tools/verify-sources.js`로 실행합니다.

## 폴더 구조

- `index.html`, `css/style.css`: 화면과 스타일
- `js/app.js`: 화면 전환과 입력 처리
- `js/game.js`, `js/timer.js`: 게임 점수·문제 구성과 타이머
- `js/leaderboard.js`: 브라우저 순위 기록 저장, 검증, 정렬
- `data/`: 문제와 출처 검토 자료
- `tests/`: Node 내장 테스트
- `tools/`: 출처 확인 도구

## PRD 9장 완료 기준

| # | 완료 기준 | 확인 방법 | 결과 |
|---|---|---|---|
| 1 | 카테고리별 10문제 | `category mode selects exactly ten questions from that category` | 통과 |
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

브라우저 수동 점검(오퍼레이터, 2026-11-21): 카테고리 한 판·전체 도전(40문제)을 끝까지 진행, 결과 화면 내역·순위, "다시 하기", 결과→순위표 해당 탭·방금 기록 강조, 새로고침 유지, 깨진 저장값·저장 실패 처리와 다음 판 재시도, 닉네임 HTML이 글자로만 표시, 360px에서 가로 넘침 없음·탭 5개 모두 표시를 확인했다. 순위표 탭의 화살표 키 이동은 테스트로만 확인했다.
