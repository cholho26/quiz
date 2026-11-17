---
name: orchestrate
description: Claude(오퍼레이터)가 Antigravity(실행)와 Codex(검수)를 지휘해 작업을 처리한다. 이 폴더에서 무언가를 만들거나 고쳐 달라는 요청이 오면 사용.
---

# 오케스트레이션 절차 (토큰 최소화)

작업 요청: $ARGUMENTS

1. **run 폴더**: `powershell -ExecutionPolicy Bypass -File orchestra/new-run.ps1 -Slug <짧은-영문-slug> -Title "<요청 한 줄 요약>"`
   → 출력된 `orchestra/runs/...` 경로를 쓴다(대시보드의 "계획" 단계가 이때 시작됨).
   대시보드가 꺼져 있으면 사용자에게 `orchestra-dashboard`(http://127.0.0.1:8765)를 열 수 있다고 알려 준다.
2. **task.md** — 짧고 구체적으로 (Antigravity가 직접 읽음):
   - 목표 1~2문장 / 산출물 경로(`orchestra/runs` 밖) / 검증 가능한 완료 기준 / 제약
   - 탐색이 필요 없게 관련 파일 경로를 명시한다.
3. **실행**: `powershell -ExecutionPolicy Bypass -File orchestra/run-antigravity.ps1 -TaskFile <task.md>`
   - 오래 걸릴 작업은 백그라운드로. 어려운 작업만 `-Model`을 올린다.
   - 패키지 설치·네트워크 등이 필요하면 `-FullAuto`(샌드박스 해제) — 사용자에게 먼저 고지.
4. **검수**: `powershell -ExecutionPolicy Bypass -File orchestra/review-codex.ps1 -TaskFile <task.md>`
   - 변경이 크거나 까다로우면 `-Effort medium`.
5. **판단** — 스크립트 출력(요약)만으로 판단한다. 보고서 파일은 필요할 때만 연다.
   - FAIL → 같은 폴더에 고칠 이슈만 적은 `task-fix-1.md` 작성(관련 파일 경로 명시) →
     `run-antigravity.ps1 -TaskFile <task-fix-1.md>` → `review-codex.ps1 -TaskFile <task-fix-1.md>`.
     `-Resume`(이전 대화 이어가기)은 비캐시 입력이 약 2배라, 탐색이 많았던 큰 작업에서만 쓴다.
     최대 3회, 그래도 실패하면 `orchestra/mark.ps1 -RunDir <run> -State failed -Note "<이유>"` 후 사용자에게 보고.
   - PASS → 실행이 자동으로 "완료" 처리된다. `--- changed files` 목록으로 결과를 확인하고, 사용자에게 결과·검수 요약·run 폴더 경로를 보고(토큰은 대시보드 참고).
