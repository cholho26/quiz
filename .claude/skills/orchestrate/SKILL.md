---
name: orchestrate
description: Claude(오퍼레이터)가 Antigravity(실행)와 Codex(검수)를 지휘해 작업을 처리한다. 이 폴더에서 무언가를 만들거나 고쳐 달라는 요청이 오면 사용.
---

# 오케스트레이션 절차

작업 요청: $ARGUMENTS

1. **작업 폴더 생성**: `orchestra/runs/<YYYYMMDD-HHMMSS>-<짧은-영문-slug>/`
2. **task.md 작성** (Antigravity가 읽을 지시서). 반드시 포함:
   - 목표 (한두 문장)
   - 산출물: 만들거나 수정할 파일 경로
   - 완료 기준: 검수자가 확인할 수 있는 구체적 조건 (실행 명령과 기대 결과 등)
   - 제약: 건드리면 안 되는 것, 사용할 언어/라이브러리
3. **실행 (Antigravity)** — 백그라운드로:
   `powershell -ExecutionPolicy Bypass -File orchestra/run-antigravity.ps1 -TaskFile <task.md>`
   기본은 샌드박스 터미널. 패키지 설치·네트워크 등 제한 없는 명령이 필요하면 `-FullAuto` 추가 — 사용자에게 먼저 고지.
4. **검수 (Codex)**:
   `powershell -ExecutionPolicy Bypass -File orchestra/review-codex.ps1 -TaskFile <task.md>`
5. **판단**:
   - `VERDICT: FAIL` → 이슈를 정리한 `task-fix-1.md`(원래 목표 + 고칠 항목)를 만들고 3~4단계 반복. 재시도는 최대 3회, 그래도 실패하면 사용자에게 상황 보고.
   - `VERDICT: PASS` → Claude가 산출물을 직접 훑어보고, 사용자에게 결과·검수 요약·run 폴더 경로를 보고.
6. 재시도 시 task 파일 이름이 바뀌므로 `exec-report.md`/`review.md`가 덮어써진다. 필요하면 이전 것을 `-1` 접미사로 복사해 둔다.
