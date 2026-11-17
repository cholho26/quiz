---
name: orchestrate
description: 오퍼레이터로서 실행 담당·검수 담당 에이전트를 지휘해 작업을 처리한다(역할은 orchestra/roles.json). 이 폴더에서 무언가를 만들거나 고쳐 달라는 요청이 오면 사용.
---

작업 요청: $ARGUMENTS

`orchestra/OPERATOR.md`의 절차를 그대로 따른다. 먼저 `orchestra/roles.json`의 `operator`가 `claude`인지 확인하고,
아니라면 작업하지 말고 사용자에게 현재 오퍼레이터가 누구인지 알린다.
대시보드가 꺼져 있으면 `orchestra-dashboard`(http://127.0.0.1:8765)를 열 수 있다고 알려 준다.
