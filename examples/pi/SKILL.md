---
name: freefall
description: Observe the screen and safely automate desktop actions through Freefall MCP tools (dry-run by default; drive requires explicit app consent).
---

# Freefall MCP 사용 가이드 (Pi Skill)

Freefall MCP 서버(`freefall mcp`)를 통해 화면을 관찰하고 안전 게이트를 거친 GUI 작업을 실행합니다.
Use the Freefall MCP server (`freefall mcp`) to inspect the screen and run safety-gated desktop actions.

## 사용 가능한 도구 (Tools)

- `freefall_observe`: 최신 JPEG 스크린샷, 프레임 시퀀스, 현재 모드(`dry-run` / `background` / `drive` / `guide`), 라벨, 작업 상태를 반환합니다. 행동 전후에 먼저 호출하세요.
- `freefall_run_task(text, mode?, provider?, decider?)`: 자연어 작업을 시작합니다. `mode`를 생략하면 앱의 현재 모드를 사용합니다(앱이 없으면 `dry-run`). 반환된 작업 번호로 `freefall_task_status`를 폴링하세요.
- `freefall_task_status(id)`: 숫자 `id`로 작업 상태, 메모, 완료 여부를 조회합니다.
- `freefall_tasks`: 현재 세션의 활성/대기/완료/중단된 작업 목록을 조회합니다.
- `freefall_act(lines)`: 검증된 Freefall 명령 줄 목록을 안전 게이트를 거쳐 순서대로 실행합니다. 좌표는 `freefall_observe`로 받은 JPEG 픽셀 기준입니다.
- `freefall_point(instruction)`: 짧은 마우스 조작 지시 1건을 포인터 레인(Dexter)에 전달합니다(`FREEFALL_POINTER` 및 대상 앱 캡처 필요).
- `freefall_decide(questions)`: 화면을 변경하지 않고 `predicate` / `choice` / `score` 질문을 평가합니다.
- `freefall_stop`: 현재 작업과 대기 중인 명령을 즉시 중단합니다. 재개하려면 새 프레임이 필요합니다.
- `freefall_set_mode(mode)`: 유휴 상태일 때 지원 모드를 전환합니다.

## 안전 원칙 (Safety Rules)

1. **항상 먼저 관찰하세요**: 화면 상태를 추측하지 말고 `freefall_observe` 또는 `freefall_decide`로 확인하세요.
2. **모드 권한을 존중하세요**: 기본은 `dry-run` 또는 `background`입니다. `drive` 모드는 Freefall 앱에서의 명시적 사용자 동의가 있어야만 활성화됩니다(`freefall_set_mode("drive")`가 거부되면 우회하지 마세요).
3. **고위험 작업은 사용자 확인 후 진행하세요**: 전송, 삭제, 결제, 자격 증명 입력 등 되돌릴 수 없는 작업은 사용자의 확인 없이 실행하지 마세요.
4. **이상 상태에서는 즉시 중단하세요**: 예상치 못한 창, 잘못된 앱 포커스, 반복 실패가 보이면 `freefall_stop`을 호출하고 사용자에게 보고하세요.
5. **좌표 기준을 지키세요**: `freefall_act`의 좌표는 항상 가장 최근 `freefall_observe` JPEG 이미지의 픽셀 좌표입니다.
