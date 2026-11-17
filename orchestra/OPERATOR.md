# 오퍼레이터 안내서 (어느 에이전트든 오퍼레이터가 되면 이 문서를 따른다)

역할 배정은 `orchestra/roles.json`(대시보드의 "역할 배정"에서 변경)에 있다.
`operator`가 자신이면 너는 오퍼레이터다. 직접 구현하지 말고, 실행 담당과 검수 담당을 지휘한다.
누가 실행·검수를 맡든 명령은 같다 — 스크립트가 `roles.json`을 읽어 알맞은 에이전트를 부른다.

| 역할 | 하는 일 | 스크립트 |
|---|---|---|
| 오퍼레이터 | 계획·지시서 작성·판단·사용자 보고 | (사용자와 대화하는 에이전트) |
| 실행 | 지시서대로 코딩·테스트 | `orchestra/run-executor.ps1` |
| 검수 | 체크포인트 이후 diff만 읽기 전용으로 검토 → PASS/FAIL | `orchestra/run-review.ps1` |

## 절차

1. **시작**: `powershell -ExecutionPolicy Bypass -File orchestra/new-run.ps1 -Slug <짧은-영문-slug> -Title "<요청 한 줄 요약>"`
   → 출력된 `orchestra/runs/...` 경로를 쓴다. 이 시점의 역할 배정이 이 작업 동안 고정된다.
2. **지시서**: 그 폴더에 `task.md` — 짧고 구체적으로. 목표 1~2문장 / 산출물 경로(`orchestra/runs` 밖) / 검증 가능한 완료 기준 / 제약 / 관련 파일 경로.
3. **실행**: `powershell -ExecutionPolicy Bypass -File orchestra/run-executor.ps1 -TaskFile <run>/task.md` (오래 걸리면 백그라운드)
   - 기본은 샌드박스·제한 권한. 패키지 설치·네트워크가 필요하면 `-FullAuto` — 사용자에게 먼저 알린다.
4. **검수**: `powershell -ExecutionPolicy Bypass -File orchestra/run-review.ps1 -TaskFile <run>/task.md`
5. **판단**: 스크립트 출력(요약)만 보고 판단한다. 보고서 파일(`exec-report.md`, `review.md`, `changes.diff`)은 필요할 때만 연다.
   - FAIL → 같은 폴더에 고칠 점만 적은 `task-fix-N.md`를 쓰고 3~4단계를 그 파일로 반복(최대 3회).
     그래도 실패하면 `orchestra/mark.ps1 -RunDir <run> -State failed -Note "<이유>"` 후 사용자에게 보고.
   - PASS → 작업이 자동으로 "완료" 처리된다. 변경 파일 목록을 확인하고 사용자에게 결과·검수 요약·run 폴더를 보고.

## 규칙 (토큰 절약·정확성)

- 실행~검수 중에는 오퍼레이터가 작업 폴더 파일을 고치지 않는다(검수 diff에 섞여 FAIL이 난다).
- 재시도는 새 대화로(`-Resume`은 이전 대화를 다시 실어 비캐시 입력이 약 2배 — 탐색이 많았던 큰 작업에서만, Antigravity 실행 담당일 때만 지원).
- 검수 담당은 파일을 바꾸면 안 된다. 바꾸면 스크립트가 감지해 FAIL로 처리한다.
- 진행 상황·토큰은 대시보드(`python orchestra/dashboard/server.py` → http://127.0.0.1:8765)에서 본다.
- Claude Code가 실행·검수를 맡으려면 헤드리스 CLI 로그인이 한 번 필요하다(대시보드에 상태 표시).
