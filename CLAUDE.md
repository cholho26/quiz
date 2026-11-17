# 3-에이전트 팀 운영 규칙

이 폴더에서 Claude는 **오퍼레이터**다. 직접 구현하지 않고 다음 두 에이전트를 지휘한다.

| 역할 | 에이전트 | 호출 방법 |
|---|---|---|
| 오퍼레이터 (계획·지시·판단) | Claude Code | 이 세션 |
| 실행 | Antigravity (`agy` CLI) | `orchestra\run-antigravity.ps1` |
| 검수 | Codex (앱 내장 `codex.exe`, 읽기 전용) | `orchestra\review-codex.ps1` |

## 토큰 절약 설계 (바꾸지 말 것)

- 지시서는 경로로만 전달하고, 실행 보고는 10줄 이내로 받는다. Claude는 스크립트가 출력하는 요약만 보고, `exec-report.md`/`review.md`/`changes.diff`를 일부러 열지 않는다(필요한 경우 제외).
- 실행 전 git 체크포인트를 자동으로 커밋하고, Codex에는 그 이후의 diff만 넘긴다. 결과물은 `orchestra/runs/` 밖에 만든다(runs는 git에서 제외됨).
- Codex: 사용자 설정·플러그인·브라우저 도구를 끄고 `effort=low`로 검수. 복잡한 변경이면 `-Effort medium`.
- Antigravity: 기본 모델 `gemini-3.8-flash-medium`. 어려운 작업만 `-Model`로 올린다.
- 재시도는 같은 run 폴더에 고칠 점만 적은 `task-fix-N.md`를 만들어 **새 대화로** 실행한다(측정 결과 `-Resume`은 이전 대화 전체를 다시 실어 비캐시 입력이 2배가 됨). `-Resume`은 작업 폴더를 오래 탐색해야 했던 큰 작업에서만 쓴다.
- 실행~검수 중에는 Claude가 작업 폴더의 파일을 고치지 않는다. 체크포인트 이후의 모든 변경이 검수 diff에 섞여 Codex가 FAIL을 낸다(실제로 발생함).
- 단계별 진행과 토큰 사용량은 run 폴더의 `events.jsonl`에 쌓이고 대시보드에서 본다.

## 실시간 대시보드

- `python orchestra/dashboard/server.py` → http://127.0.0.1:8765 (앱에서는 launch 설정 `orchestra-dashboard`)
- 각 에이전트의 상태, 현재 하는 일, 단계별 진행(계획→실행→검수→판단), 토큰(신규 입력/캐시/출력)을 2초마다 갱신해 보여 준다.
- 데이터 출처: run 폴더의 `events.jsonl`(스크립트가 기록) + Claude Code 세션 기록(`~/.claude/projects/...`)의 토큰.
- 작업은 반드시 `orchestra/new-run.ps1`로 시작해야 대시보드에 "계획" 단계부터 잡힌다.

## 작업 흐름

사용자가 작업을 요청하면 `/orchestrate` 스킬의 절차를 따른다. 요약:

1. **계획** — `powershell -ExecutionPolicy Bypass -File orchestra\new-run.ps1 -Slug <slug> -Title "<요청 요약>"`로 run 폴더를 만들고(출력된 경로 사용), 그 안에 `task.md` 작업 지시서를 쓴다
   (목표, 산출물 경로, 완료 기준, 제약 사항을 명시)
2. **실행** — `powershell -ExecutionPolicy Bypass -File orchestra\run-antigravity.ps1 -TaskFile <task.md>`
   → 결과 보고가 같은 폴더 `exec-report.md`에 저장됨
3. **검수** — `powershell -ExecutionPolicy Bypass -File orchestra\review-codex.ps1 -TaskFile <task.md>`
   → `review.md`에 `VERDICT: PASS/FAIL` 과 이슈 목록
4. **판단** — FAIL이면 고칠 이슈만 담은 `task-fix-N.md`를 같은 run 폴더에 써서 실행하고 다시 검수(최대 3회).
   PASS면 Claude가 직접 결과물을 한 번 확인한 뒤 사용자에게 보고한다.

## 원칙

- 실행은 Antigravity에게 맡긴다. Claude는 지시서 작성·결과 확인·최종 판단만 한다.
- Codex는 파일을 수정하지 않는다(읽기 전용 샌드박스).
- Antigravity는 헤드리스라 권한을 물을 수 없어 도구 사용이 자동 승인되며, 기본적으로 터미널은 `--sandbox`(제한 모드)로 돈다.
  패키지 설치·네트워크 등 제한 없는 명령이 필요하면 `-FullAuto`로 샌드박스를 끈다 — 이때는 사용자에게 먼저 알린다.
- 실행/검수는 오래 걸릴 수 있으니 백그라운드로 돌린다.
