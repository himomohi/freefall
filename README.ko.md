<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/freefall-logo-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="assets/freefall-logo-light.png">
    <img src="assets/freefall-logo-light.png" alt="Freefall" width="320">
  </picture>
</h1>

<p align="center">
  <a href="https://github.com/walidboulanouar/freefall/actions/workflows/ci.yml"><img src="https://github.com/walidboulanouar/freefall/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="라이선스: MIT"></a>
  <img src="https://img.shields.io/badge/macOS-14%2B-black?logo=apple" alt="macOS 14 이상">
</p>

<p align="center"><b>OpenAI Skydive의 대표적인 오픈소스 대안. 말하면 바로 클릭합니다.</b></p>

<p align="center"><a href="README.md">English README</a></p>

<p align="center">
  <img src="assets/freefall-hook-talk-small.gif" alt="Freefall 동작 예시: 원하는 작업을 말하면 Freefall 동반자(companion)가 화면의 알맞은 위치로 날아가 실행합니다." width="420">
</p>

Freefall은 OpenAI, Anthropic, Google Gemini, OpenRouter는 물론 [Pi](https://pi.dev) CLI 및 로컬 모델까지 어떤 모델과도 함께 사용할 수 있는 macOS용 음성·화면 에이전트입니다. 화면과 음성을 실시간으로 스트리밍하며, 말하는 도중에도 행동을 시작하고, 빠른 판단은 경량 결정 모델(decision model)에 맡겨 큰 모델은 계획 수립에만 집중하도록 합니다.

## 60초 만에 시작하기

macOS 14 이상, Command Line Tools(`xcode-select --install`, Xcode 불필요), Python 3.11+ 또는 [uv](https://docs.astral.sh/uv/)가 필요합니다.

```bash
git clone https://github.com/walidboulanouar/freefall && cd freefall
make app                      # .venv Python 브레인 + Freefall.app 한 번에 빌드
open app/build/Freefall.app
```

앱은 자체 브레인을 자동으로 실행합니다. 온보딩 과정에서 3가지 권한을 요청하고, 사용할 모델 선택과 API 키 입력(로그인 키체인에 저장)을 안내하며, 어떤 데이터가 어디로 전송되는지 명확히 알려준 뒤([컴퓨터 밖으로 전송되는 데이터](#컴퓨터-밖으로-전송되는-데이터) 참고) **드라이런**(dry run)을 실행합니다. 드라이런에서는 실제 화면에서 계획을 세워 어디를 조작할지 표시만 하며, 실제로 클릭하지는 않습니다. 아직 키가 없다면 키도 네트워크도 필요 없는 스크립트 기반 **데모(Demo)** 모델을 선택해 보세요.

앱 없이 터미널에서만 실행하려면:

```bash
make demo                     # API 키 없이 스크립트 기반 드라이런 실행
make doctor                   # 부족한 항목과 해결 방법을 쉬운 문장으로 안내
```

## 작동 방식

<p align="center">
  <img src="assets/freefall-feature-how-it-works.png" alt="Freefall 작동 방식: 화면 스트림과 음성이 한 줄에 한 명령씩 작성하는 플래너 모델로 전달되고, 빠른 결정 모델이 즉석 판단을 처리합니다. 각 명령 줄은 안전 게이트를 거쳐 Mac의 실행기로 전달되며 새 프레임이 다시 돌아옵니다. Esc 두 번으로 전체를 즉시 중지하고, 마우스나 키보드를 만지면 일시 정지합니다.">
</p>

```mermaid
flowchart LR
    S[화면 스트림<br/>변경 감지, 타임스탬프] --> P
    V[음성<br/>부분 전사] --> D
    D{결정 모델<br/>내게 한 말? 완료? 위험?} --> P
    P[플래너 모델<br/>한 줄에 한 명령] -->|작성되는 즉시 한 줄씩| G
    D --> G
    G[안전 게이트<br/>규칙, 위험도, 확인] --> E[실행기<br/>마우스 및 키보드]
    E --> M[사용자의 Mac]
    M -->|새 프레임| S
    U[사용자: Esc 두 번,<br/>마우스 또는 키보드] -.->|중지 또는 일시 정지| E
```

## 주요 기능

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/freefall-readme-hero-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="assets/freefall-readme-hero-light.png">
    <img src="assets/freefall-readme-hero-light.png" alt="말하면 바로 클릭합니다. &quot;디렉터리에서 Jev 찾아줘&quot;라는 음성 요청에 따라 Freefall 커서가 Mac 연락처 앱의 검색 필드로 이동합니다.">
  </picture>
</p>

- **네이티브 macOS 앱.** 길게 눌러 말하기(⌃Space), 실행 위치를 미리 보여주는 화면 위 동반자(companion), 그리고 4가지 입력 모드(드라이런, 백그라운드, 드라이브, 가이드)를 갖춘 메뉴 막대 앱입니다. [macOS 앱](#macos-앱)을 참고하세요.
- **음성 응답.** 모든 응답을 별도 키나 네트워크 없이 Mac에서 도착하는 즉시 읽어줍니다. 한글이 포함된 응답은 커스텀 음성이 없을 경우 macOS `ko-KR` 음성을 자동으로 선택합니다. OpenAI 음성도 선택적으로 사용할 수 있으며, ⌃Space 또는 Esc를 누르면 즉시 멈춥니다.
- **모든 모델 지원.** `vendor:model` 문자열 하나로 플래너를 선택합니다: OpenAI, Anthropic, Gemini, OpenRouter, Ollama, LM Studio, vLLM 및 모든 OpenAI 호환 서버를 지원합니다. 별도 API 키 없이 이미 로그인한 Codex CLI(ChatGPT 플랜)나 [Pi](https://pi.dev)(`pi:`)도 그대로 연결할 수 있습니다. 벤더 SDK 없이 얇은 HTTP 클라이언트로 구현되어 있습니다.
- **한국어 기본 지원.** macOS 앱 전체 UI, 한국어 음성 출력, 언어 일치 프롬프트, 한국어 CLI/`doctor` 안내, 그리고 영어와 100% 호환되는 한국어 즉시 명령어를 지원합니다. [한국어 지원 및 한국어 즉시 명령어](#한국어-지원-및-한국어-즉시-명령어)를 참고하세요.
- **연속 화면 스트리밍.** ScreenCaptureKit 기반으로 변경된 프레임만 축소·타임스탬프 처리하여 전송합니다. Retina 및 다중 디스플레이를 인식하며, `--exclude-app <bundle id>`로 특정 앱을 캡처에서 제외할 수 있습니다.
- **음성 입력.** 실시간 마이크 또는 WAV 파일을 지원합니다. 말하는 도중 부분 전사를 확인해 요청이 완성되는 즉시 에이전트가 동작을 시작합니다.
- **모델 없이 실행되는 즉시 명령어.** “아래로 스크롤”, “다음 탭”, “확대”, “cmd+t 눌러줘”, “클릭”, “사파리 열어줘” 등 한국어 및 영어 즉시 명령어는 모델 호출이나 API 키 없이 약 1밀리초 만에 동일한 안전 게이트와 모드를 거쳐 실행됩니다. [한국어 지원 및 한국어 즉시 명령어](#한국어-지원-및-한국어-즉시-명령어)와 [명령 문법](#명령-문법)을 참고하세요.
- **스트리밍과 동시에 명령 실행.** 플래너가 한 줄에 하나의 명령(`click`, `type`, `press`, `drag`, `scroll`, ...)을 작성하며, 각 줄이 완성되는 순간 바로 실행됩니다.
- **빠른 결정 모델.** “나에게 하는 말인가?”, “단계가 끝났는가?”, “위험한 작업인가?”, “계획이 오래됐는가?” 같은 제한된 판단은 전용 결정 백엔드(OpenAI Decisions, 모든 프로바이더의 구조화 출력, TypeSafe, 오프라인 휴리스틱)가 처리합니다.
- **실시간 및 컴퓨터 사용 모델.** OpenAI Realtime, Gemini Live, Gemini Computer Use를 지원합니다.
- **라이브 모드 (프리뷰).** 상시 켜져 있는 음성·화면 세션입니다. 하나의 실시간 모델이 대화를 들으며 화면을 보고 도구 호출로 바로 행동합니다. [라이브 모드 (프리뷰)](#라이브-모드-프리뷰)를 참고하세요.
- **6단계 시계(Six clocks).** 모든 작업의 관측(observation), 전송(transport), 추론(inference), 디스패치(dispatch), 앱 응답(app response), 피드백(feedback) 시간을 로컬 JSONL로 기록합니다. `freefall replay`로 표를 보고 `freefall bench`로 캡처 및 프로바이더 지연 시간을 측정할 수 있습니다.
- **MCP 서버 및 양방향 Pi 연동.** `freefall mcp`를 통해 Claude Code, Codex, Cursor, Pi 등 다른 에이전트가 동일한 안전 게이트를 거쳐 화면을 보고 작업을 실행할 수 있으며, 반대로 Freefall이 `pi:` 프로바이더로 Pi CLI를 호출할 수도 있습니다. [다른 에이전트에서 사용하기 (MCP)](#다른-에이전트에서-사용하기-mcp)와 [Pi 코딩 에이전트 연동](#pi-코딩-에이전트-연동)을 참고하세요.
- **브레인 서버.** `freefall serve`가 로컬 WebSocket 뒤에서 플래너, 결정 모델, 안전 게이트, 작업 목록을 운영하며 macOS 앱이 프레임과 오디오를 스트리밍합니다.
- **방해 없는 안전한 기본값.** 앱은 기본으로 **백그라운드** 모드에서 동작하며 전송, 삭제, 결제, 비밀번호 입력 전에만 확인을 받습니다. Esc 두 번으로 언제든 모든 동작을 멈출 수 있습니다. CLI는 `--live`를 지정하지 않는 한 드라이런으로 유지됩니다. [안전성](#안전성)을 참고하세요.

## 한국어 지원 및 한국어 즉시 명령어

Freefall은 영어와 동일한 기능으로 완전한 한국어 환경을 제공합니다. 기존 영어 명령어와 프로토콜도 **100% 그대로 호환**됩니다.

- **macOS 앱 전체 한글화.** 온보딩, 팝오버, 설정, 작업 기록, 데이터 전송 안내(disclosure), 동반자 상태 표시, 확인 알약(Cancel/Now → 취소/지금 실행), 메뉴 막대 및 메뉴 항목이 모두 한국어로 표시됩니다.
- **한국어 음성 응답 자동 선택.** 별도의 커스텀 음성을 지정하지 않은 상태에서 응답 텍스트에 한글이 포함되면 macOS `AVSpeechSynthesisVoice`가 `ko-KR` 음성을 자동으로 선택해 읽어줍니다.
- **응답 언어 자동 일치 프롬프트.** 한국어로 질문하거나 요청하면 플래너와 라이브·가이드 모델의 `say`, `done`, 포인트 라벨이 자연스러운 한국어로 응답하도록 언어 일치 지침이 적용됩니다. (내부 명령 문법 키워드는 영어로 유지됩니다.)
- **한국어 CLI / `doctor` 안내 및 세션 오류 메시지.** `freefall doctor`, 실행 안내, 세션 및 즉시 명령 오류 메시지가 한국어로 제공됩니다.

### 한국어 즉시 명령어

아래 요청은 모델 호출과 API 키 없이 약 1ms 만에 매칭되어 동일한 안전 게이트와 현재 모드(드라이런, 백그라운드, 드라이브, 가이드)를 거쳐 실행됩니다. 영어로 말하거나 입력해도 동일하게 동작합니다.

| 분류 | 말하거나 입력할 내용 (한국어) | 실행되는 명령 / 동작 |
|---|---|---|
| 스크롤 (아래) | `아래로 스크롤 [N]`, `밑으로 스크롤 [N]`, `스크롤 아래/다운 [N]`, `아래로 조금/살짝/많이 스크롤`, `조금 내려` | 포인터(⌃Space 사용 시) 또는 화면 중앙 기준 아래로 `scroll` |
| 스크롤 (위) | `위로 스크롤 [N]`, `스크롤 위/업 [N]`, `위로 조금/살짝/많이 스크롤`, `조금 올려` | 포인터(⌃Space 사용 시) 또는 화면 중앙 기준 위로 `scroll` |
| 탭 이동 | `다음 탭`, `다음 탭으로 이동` | `press control+tab` |
| 탭 이동 | `이전 탭`, `앞 탭`, `이전 탭으로 이동` | `press control+shift+tab` |
| 확대 / 축소 | `확대`, `화면 확대`, `줌 인` / `축소`, `화면 축소`, `줌 아웃` | `press cmd+=` / `press cmd+-` |
| 키 입력 | `<키> 눌러줘` (예: `엔터 눌러줘`, `cmd+t 눌러줘`, `커맨드+t 눌러줘`) | `press ...` |
| 클릭 | `클릭`, `여기 클릭`, `더블 클릭` / `더블클릭`, `우클릭` / `오른쪽 클릭` | ⌃Space를 놓는 시점의 포인터 위치 클릭 |
| 텍스트 입력 | `"<텍스트>" 입력`, `입력 <텍스트>` | `type "..."` (작업처럼 보이는 문장은 따옴표로 감싸세요) |
| 앱 / 폴더 열기 | `<앱/폴더> 열어줘`, `<앱> 실행해줘`, `열기 <앱>` (예: `사파리 열어줘`, `다운로드 폴더 열어줘`, `터미널 실행해줘`) | `open "..."` (백그라운드: 포커스 유지, 드라이브: 전면 전환, 드라이런: 이름만 확인) |
| 반복 (15초 이내) | `다시`, `한 번 더`, `계속`, `더 스크롤`, `조금 더`, `살짝 더` | 직전 스크롤을 반복하거나 절반 만큼(`조금 더`, `살짝 더` 등) 다시 실행 |

## 명령줄 사용법

`make app`(또는 앱을 건너뛰는 `make brain-only`)을 실행하면 `.venv`에 `freefall` 명령이 설치됩니다. 수동으로 설치하려면:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"            # 마이크 입력이 필요하면 ".[dev,voice]"
```

실행할 터미널에 화면 기록, 손쉬운 사용, 입력 모니터링 권한을 부여한 뒤 환경을 점검하세요. `doctor`는 권한 상태, 감지된 API 키(값은 절대 표시하지 않고 이름만 표시), 선택된 모델과 키 사용 가능 여부(터미널 및 앱), 응답하는 모델 목록, 그리고 시스템 설정에서 열어야 할 정확한 페이지와 해결 방법을 안내합니다:

```bash
freefall doctor
```

실제 화면에서 드라이런을 실행합니다. 어떤 명령과 OS 이벤트가 발생할지 출력만 하며 실제로 입력을 주입하지 않습니다:

```bash
export OPENROUTER_API_KEY=...       # 결정 모델용 OPENAI_API_KEY도 필요 시 설정
freefall run --dry-run --text "브라우저에서 Jev 검색해줘" \
  --provider openrouter:anthropic/claude-haiku-5.5 --decider openai:gpt-6-luna
```

드라이런 결과가 알맞다면 `--live`로 실행하세요. Freefall이 먼저 확인을 요청합니다. 1초 안에 **Esc 두 번**을 누르면 모든 동작이 즉시 중지되며, 마우스나 키보드를 움직이면 일시 정지됩니다.

```bash
freefall run --live --text "브라우저에서 Jev 검색해줘" \
  --provider openrouter:anthropic/claude-haiku-5.5 --decider openai:gpt-6-luna
```

입력 대신 음성으로 사용하거나 타이밍을 확인하려면:

```bash
freefall run --voice --provider gemini:gemini-3.1-flash-lite           # 마이크 입력
freefall run --voice-file hello.wav --provider gemini:gemini-3.1-flash-lite
freefall replay runs/                                                  # 최근 실행 타이밍 표
```

## 라이브 모드 (프리뷰)

라이브 모드는 하나의 실시간 멀티모달 모델에 연결을 유지합니다. 사용자의 말을 계속 들으며 변화하는 화면(말하는 동안 초당 약 1프레임, 대기 중에는 더 적게)을 보고, 말하는 도중에도 도구 호출을 통해 행동합니다. 드라이런을 끄는 `--live` 플래그와는 별개 기능입니다.

- **도구.** `act`는 명령 줄을 실행하고, `find`는 대상 앱의 손쉬운 사용 트리에서 먼저 대상을 찾고 필요 시 그라운딩 모델로 폴백합니다. `check`는 결정 모델에 완료 여부를 묻고, `say`는 말풍선에 텍스트를 표시하며, `task`는 긴 다단계 작업을 일반 플래너에 넘깁니다.
- **동일한 안전장치.** 모든 동작은 Freefall의 나머지 경로와 동일한 게이트를 거칩니다: 전송·삭제·결제·자격 증명 확인, 드라이런·백그라운드·드라이브 모드, Esc 두 번 중지. 원시 좌표는 `find`가 반환한 영역 근처에서만 허용됩니다.
- **개인정보.** 라이브 모드가 켜져 있는 동안 음성과 전체 화면이 라이브 모델로 스트리밍됩니다. 프라이빗 모드에서는 선택한 앱만 캡처하고 읽으며, 손쉬운 사용 조회도 해당 앱에만 제한되고 앱 창 바깥 영역은 마스킹됩니다. 비밀번호 필드 값은 어떤 모드에서도 읽지 않습니다.
- **프로바이더.** `freefall.toml`의 `live_provider`: `gemini-live:<model>`(기본값) 또는 `openai-realtime:<model>`. `qwen:<model>`(Qwen Omni 실시간)은 실험적·미검증 기능으로 CLI에서만 사용 가능하며 앱에서는 제공되지 않습니다. `fake:fixture`는 테스트용 오프라인 실행기입니다.

앱 팝오버에서 **라이브**(Live)를 켜거나, 헤드리스로 `app/build/freefall-client connect --target-app FixtureApp --mode background --live`를 실행할 수 있습니다. `freefall bench live`로 `FixtureApp`에서 라이브 모드와 플래너 루프를 비교할 수 있습니다.

라이브 모드는 프리뷰 상태입니다. 실제 모델에서의 성능을 계속 측정 중이며, OpenAI Realtime 백엔드는 아직 실제 라이브 API를 대상으로 실행해 보지 않았습니다.

## macOS 앱

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/freefall-app-popover-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="assets/freefall-app-popover-light.png">
    <img src="assets/freefall-app-popover-light.png" alt="Freefall 메뉴 막대 팝오버: Control-Space 안내가 있는 작업 입력 필드, 드라이런·백그라운드·드라이브 모드 스위치, 완료된 단계와 3초 대기 중인 검색 버튼 누르기 단계 및 중지 버튼이 포함된 실행 중인 작업 화면." width="360">
  </picture>
  <img src="assets/freefall-app-onboarding-light.png" alt="Freefall 온보딩 4/6단계: 모델 선택 화면. 프로바이더 메뉴, 모델 이름, 키체인에 저장할 키 입력 필드, 데모 모델 사용 링크가 표시됩니다." width="440">
</p>

Mac용 Freefall은 `app/` 아래에 있는 메뉴 막대 앱입니다(Swift, macOS 14 이상). 화면을 캡처해 음성과 함께 Freefall 브레인으로 스트리밍하고 브레인의 명령을 실행합니다. Command Line Tools만으로 빌드할 수 있으며 Xcode는 필요 없습니다.

```bash
make app                             # .venv 브레인 + app/build/Freefall.app (ad-hoc 서명)
make app-debug                       # 더 빠른 디버그 빌드
```

브레인 URL(기본값 `ws://127.0.0.1:8765/v1/session`)에 응답하는 서버가 없으면, 앱은 선택한 모델로 이 폴더의 `.venv`(또는 `uv run`)에서 브레인을 직접 띄우고 앱 종료 시 함께 멈춥니다. 온보딩이나 설정에 붙여넣은 API 키는 로그인 키체인에 저장되며 해당 브레인 프로세스의 환경 변수로만 전달됩니다(네트워크, 파일, 로그에 절대 남기지 않음). 키를 저장하거나 모델을 바꾸면 브레인이 재시작되어 즉시 적용됩니다. 누락된 항목이 있으면 팝오버가 실행할 명령을 안내합니다. 브레인 로그는 `~/Library/Logs/Freefall/brain.log`에 저장됩니다.

브레인을 직접 실행하려면(다른 포트, 원격 머신, 환경 변수의 자체 키 사용), 먼저 브레인을 띄우면 앱이 그대로 연결하거나 설정에서 "브레인 자동 시작"을 끌 수 있습니다. 앱에 저장된 키는 직접 띄운 브레인으로 전달되지 않으므로 `freefall serve` 전에 환경 변수로 export 하세요:

```bash
freefall serve --provider openrouter:anthropic/claude-haiku-5.5 --decider openai:gpt-6-luna
```

**말하기: ⌃Space 길게 누르기**(Control + Space)를 어느 앱에서나 누르고 말한 뒤 떼면 됩니다. 팝오버에 직접 입력할 수도 있습니다. 단축키는 마지막 온보딩 화면, 팝오버 입력 필드 아래, 그리고 `설정 > 단축키`에 표시됩니다. 모델 키를 입력하기 전에도 온보딩 드라이런에서 “아래로 스크롤” 같은 즉시 명령어를 바로 시험해 볼 수 있습니다.

**권한.** 온보딩이 각 권한을 단계별로 안내하고 알맞은 시스템 설정 페이지를 열어줍니다.

| 권한 | 필요한 이유 |
|---|---|
| 화면 기록 | 모델에 보낼 화면 프레임 캡처 |
| 손쉬운 사용 | 버튼 누르기, 필드 포커스 및 텍스트 입력, 입력 이벤트 전달, 사용자 마우스/키보드 조작 감지 |
| 마이크 | 길게 눌러 말하기(⌃Space를 누르고 있는 동안에만 열림) |
| 입력 모니터링 | macOS가 이 권한 없이 읽기 전용 입력 탭(tap)을 거부하는 경우에만 필요 |

**네 가지 모드.** 팝오버에서 선택할 수 있습니다.

<p align="center">
  <img src="assets/freefall-feature-modes.png" alt="세 가지 모드 안내: 드라이런은 할 일을 보여주기만 하고 클릭하지 않습니다. 백그라운드는 포인터를 움직이지 않고 대상 앱 내부에서 동작합니다. 드라이브는 실제 마우스와 키보드를 사용하며 사용자가 움직이면 즉시 제어권을 넘깁니다. Esc 두 번으로 전체를 중지합니다.">
</p>

| 모드 | 동작 | 내 포인터 | 마우스·키보드 조작 시 |
|---|---|---|---|
| 드라이런 (Dry-run) | 입력을 계획하고 동반자를 대상 위치에 표시만 합니다. 실제 입력은 보내지 않습니다. | 움직이지 않음 | 현재 명령 중지 |
| 백그라운드 (앱 기본값) | 손쉬운 사용(누르기, 포커스, 텍스트 삽입)으로 대상 앱 안에서 동작하며, 불가능한 경우 해당 앱에만 입력을 전달합니다. 다른 앱을 전면에 둔 채 작업할 수 있습니다. | 움직이지 않음 | 영향 없음 (다른 앱에서 계속 작업 가능) |
| 드라이브 (Drive) | 사람처럼 실제 마우스와 키보드를 사용합니다. `설정`에서 “드라이브 모드 허용”을 켜야 합니다. | 이동함 | 사용자가 즉시 제어권 회수 (명령 중지, 눌린 키/버튼 해제) |
| 가이드 (Guide) | “어떻게 해?” 질문에 음성으로 답하고 동반자를 알맞은 위치로 보내 라벨을 표시하며 동그라미·강조·화살표를 그립니다. 절대 클릭하거나 입력하지 않으며, 모든 실행 명령을 앱이 거부합니다. | 움직이지 않음 | 영향 없음 (따라 할 수 있도록 유지) |

모든 모드에서 1초 이내에 **Esc 두 번**을 누르면 전체가 중지됩니다. 확인이 필요한 작업은 `취소`와 `지금 실행` 버튼이 있는 카운트다운 알약으로 표시됩니다:

<p align="center">
  <img src="assets/freefall-app-confirm-light.png" alt="디렉터리 창 위의 확인 알약: 취소 및 지금 실행 버튼이 있는 30초 카운트다운과 검색 버튼 위에서 대기 중인 Freefall 동반자." width="600">
</p>

동반자는 Freefall이 현재 무엇을 하고 있는지 한눈에 보여줍니다:

<p align="center">
  <img src="assets/freefall-app-states-dark.png" alt="일곱 가지 상태의 Freefall 동반자: 대기(커서를 따라감), 듣는 중(음성에 반응하는 링), 생각 중(반짝임), 작업 중(잔상을 남기며 이동), 일시 정지(주황색 정지), 오류(짧게 흔들리며 안내 표시), 완료(착지 후 확인 완료).">
</p>

백그라운드 모드는 패키지 안의 작은 테스트 앱 `FixtureApp`을 대상으로 종단 간 테스트됩니다. Freefall이 검색 필드에 입력하고 검색 버튼을 눌러 손쉬운 사용으로 `"Results for Jev"` 결과를 다시 읽었으며, 최전면 앱은 그대로 유지되었습니다.

스크립트와 CI를 위한 UI 없는 헤드리스 클라이언트도 제공합니다:

```bash
app/build/freefall-client doctor           # 권한, 디스플레이, 키보드 레이아웃 확인
app/build/freefall-client connect --brain ws://127.0.0.1:8765 --mode background --target-app FixtureApp
```

Swift 테스트는 오프라인으로 실행됩니다(캡처·마이크·실제 입력 없음; `.venv`가 있으면 테스트 중 하나가 비어 있는 로컬 포트에서 브레인을 띄웁니다):

```bash
cd app && ./scripts/test.sh                # Command Line Tools만 있는 환경에서는 일반 `swift test` 대신 사용
```

## 다른 에이전트에서 사용하기 (MCP)

`freefall mcp`는 stdio를 통해 MCP를 제공합니다. HTTP 모드를 사용하려면 `openssl rand -hex 32`로 무작위 비밀값을 생성해 `FREEFALL_MCP_TOKEN`에 설정한 뒤 `freefall mcp --http 127.0.0.1:8766`을 실행하고, `http://127.0.0.1:8766/mcp`로의 모든 요청에 `Authorization: Bearer <token>` 헤더를 보내세요. 프로바이더 API 키는 서버가 실행되는 환경 변수에 넣으면 됩니다. 클라이언트가 `freefall`을 찾지 못하면 `command -v freefall`이 반환하는 전체 경로를 사용하세요.

Claude Code:

```bash
claude mcp add freefall -- freefall mcp
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.freefall]
command = "freefall"
args = ["mcp"]
```

Cursor (`.cursor/mcp.json`):

```json
{ "mcpServers": { "freefall": { "command": "freefall", "args": ["mcp"] } } }
```

Pi (`~/.pi/agent/mcp.json` 또는 프로젝트 `.pi/mcp.json`):

```json
{ "mcpServers": { "freefall": { "command": "freefall", "args": ["mcp"] } } }
```

바로 사용할 수 있는 Pi 연동 예제 파일은 [`examples/pi/mcp.json`](examples/pi/mcp.json) 및 [`examples/pi/SKILL.md`](examples/pi/SKILL.md)에 포함되어 있습니다.

제공 도구:

| 도구 | 역할 |
|---|---|
| `freefall_observe` | 최신 화면 프레임과 라벨, 모드, 작업 목록 조회 |
| `freefall_run_task` | 작업 시작(`text`, `mode`, 선택적 `provider` 및 `decider`); 작업 ID 반환 |
| `freefall_task_status`, `freefall_tasks` | 특정 작업 상태 추적 또는 전체 목록 조회 |
| `freefall_act` | 검증 및 안전 게이트를 거치는 명령 줄 직접 전송 |
| `freefall_decide` | 현재 프레임에 대해 결정 모델에 타입 지정 질문 실행 |
| `freefall_point` | 단일 마우스 단계(`Click the "Apply" button`)를 선택적 포인터 레인으로 전달 |
| `freefall_stop` | 플래너 중지 및 대기 중인 명령 취소 |
| `freefall_set_mode` | 유휴 상태에서 `dry-run`, `background`, `drive`, `guide` 모드 전환 |

앱이 연결된 상태에서 `freefall serve`를 실행하면 MCP 서버가 동일한 브레인을 통해 앱을 구동합니다. 연결된 앱이 없으면 직접 화면을 캡처해 드라이런으로만 동작합니다.

## Pi 코딩 에이전트 연동

Freefall과 [Pi](https://pi.dev)(`@earendil-works/pi-coding-agent`)는 **양방향**으로 연동됩니다.

### 1. Freefall → Pi (모델 프로바이더)

사용자가 직접 설치하고 로그인한 Pi CLI를 Freefall의 플래너 모델로 사용할 수 있습니다. 별도 API 키를 Freefall에 다시 입력할 필요가 없습니다.

1. Pi를 직접 설치합니다(Freefall은 Pi를 대신 설치하지 않습니다):
   ```bash
   npm install -g @earendil-works/pi-coding-agent
   ```
   자세한 안내와 설치 옵션은 [pi.dev](https://pi.dev)를 참고하세요.
2. 터미널에서 `pi`를 실행해 `/login`으로 로그인하거나 기본 모델을 설정합니다.
3. Freefall에서 아래 프로바이더 문자열 중 하나로 선택합니다:
   - `pi:` — Pi에 설정된 기본 모델 사용
   - `pi:<model>` — 지정한 모델 ID 사용
   - `pi:<provider>/<model>` — 프로바이더와 모델 지정 (예: `pi:anthropic/claude-sonnet-4-5`, `pi:openrouter/anthropic/claude-sonnet-4`)

CLI 실행 예시 및 확인:

```bash
freefall run --provider pi:
freefall serve --provider pi:anthropic/claude-sonnet-4-5
freefall doctor
```

macOS 앱에서는 **`설정 > 모델 > Pi CLI 사용`** 토글로 바로 켜고 끌 수 있습니다(온보딩 모델 선택 단계에서도 지원).

**설정 옵션**

| 설정 키 / 환경 변수 | 설명 |
|---|---|
| `pi_bin` / `FREEFALL_PI_BIN` | 사용할 `pi` 실행 파일의 명시적 절대 경로 (보안을 위해 작업 디렉터리의 `./freefall.toml`에서는 무시됨) |
| `pi_thinking` / `FREEFALL_PI_THINKING` | Pi 사고 수준(`--thinking`) 설정 (기본값 `"low"`) |

**보안 격리 방식 (잠긴 RPC 모드)**

- Freefall은 항상 사용자의 `pi` CLI를 `pi --mode rpc --no-session --no-tools`로 실행하며, 해당 Pi 버전이 지원하는 경우 `--no-extensions`, `--no-mcp`, `--no-skills`, `--no-prompt-templates`, `--no-themes`, `--no-context-files`, `--no-approve` 플래그를 추가로 붙여 도구와 확장 기능을 모두 차단합니다.
- Pi를 자동 설치하지 않으며 `~/.pi/agent/auth.json` 같은 인증 파일을 절대 직접 읽지 않습니다.
- 자식 프로세스 환경에서 `FREEFALL_*` 및 `FREEFALL_APP_KEYS`를 모두 제거해 Freefall 키체인 키가 Pi로 새어 나가지 않게 합니다.
- `--no-tools` 플래그를 지원하지 않거나 실행 중 Pi가 도구를 호출하려 하면 즉시 **실패 종료**(fail-closed)합니다.

### 2. Pi → Freefall (MCP 클라이언트)

반대로 Pi에서 Freefall의 화면 관측·제어 도구를 MCP 클라이언트로 호출할 수 있습니다.

- **stdio 모드(권장):** `~/.pi/agent/mcp.json`(전역) 또는 프로젝트의 `.pi/mcp.json`에 아래 설정을 추가합니다:
  ```json
  {
    "mcpServers": {
      "freefall": {
        "command": "freefall",
        "args": ["mcp"]
      }
    }
  }
  ```
- **HTTP 베어러 토큰 모드:** `FREEFALL_MCP_TOKEN`에 무작위 비밀값을 지정한 뒤 `freefall mcp --http 127.0.0.1:8766`으로 실행하고, `http://127.0.0.1:8766/mcp`에 `Authorization: Bearer <token>` 헤더를 전달합니다.
- **예제 파일:** 바로 복사해 쓸 수 있는 MCP 설정 [`examples/pi/mcp.json`](examples/pi/mcp.json)과 안전한 도구 사용 지침을 담은 Pi 스킬 [`examples/pi/SKILL.md`](examples/pi/SKILL.md)를 제공합니다.

## 모든 모델 사용 가능

| 프로바이더 문자열 | 사용 대상 |
|---|---|
| `openai:<model>` | OpenAI Responses API (스트리밍) |
| `openai-realtime:<model>` | WebSocket 기반 OpenAI Realtime |
| `anthropic:<model>` | Anthropic Messages API (스트리밍) |
| `gemini:<model>` | Google Gemini (스트리밍) |
| `gemini-live:<model>` | Gemini Live API (오디오 및 프레임 입력) |
| `gemini-computer-use:<model>` | Gemini Computer Use (명령 줄로 변환 실행) |
| `openrouter:<model id>` | OpenRouter의 모든 모델 (예: `openrouter:anthropic/claude-haiku-5.5`) |
| `ollama:<model>`, `lmstudio:<model>`, `vllm:<model>`, `openai-compatible:<model>` | 로컬 또는 자체 호스팅 서버 |
| `chatgpt:` 또는 `chatgpt:<model>` | ChatGPT 플랜 (API 키 불필요): 직접 설치·로그인(`codex login`)한 Codex CLI를 셸·앱·웹 검색·MCP 없이 읽기 전용 일회성 모드로 잠가 명령 줄 반환 도구 하나만 허용. 앱: `설정 > 모델 > 내 ChatGPT 플랜 사용` |
| `pi:`, `pi:<model>`, `pi:<provider>/<model>` | [Pi](https://pi.dev) (`@earendil-works/pi-coding-agent`, 예: `pi:anthropic/claude-sonnet-4-5`, `pi:openrouter/anthropic/claude-sonnet-4`). 잠긴 RPC 모드(`--mode rpc --no-session --no-tools` + 지원되는 `--no-*` 플래그)로 실행, 인증 파일 미열람, `FREEFALL_*`/`FREEFALL_APP_KEYS` 제거, 도구 시도 시 즉시 중단. 앱: `설정 > 모델 > Pi CLI 사용` ([상세 안내](#pi-코딩-에이전트-연동)) |

결정 모델(`--decider`): `openai:gpt-6-luna`(OpenAI Decisions API), `structured:<provider string>`(위 프로바이더의 JSON 응답), `jev`(TypeSafe), `jev:openrouter:typesafe/jev-1.14`(OpenRouter Decisions API를 통한 Jev, 플래너와 같은 OpenRouter 키 사용), `local`(키가 없을 때 사용하는 오프라인 휴리스틱).

API 키는 호출 시점에 환경 변수(`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, ...)에서 읽으며 디스크에 저장하지 않습니다. `--key-env anthropic=MY_CLAUDE_KEY`처럼 다른 변수 이름을 지정할 수 있습니다. `.env.example`을 참고하세요.

포인터 레인(선택 사항): `FREEFALL_POINTER=dexter`와 `FREEFALL_DEXTER_URL=ws://host:port/ws`로 실행 중인 Dexter-1 서버를 지정하면, 플래너가 `point "Click the \"Apply\" button"`을 작성할 수 있고 경량 포인터 모델이 대상을 찾습니다. 반환된 클릭·스크롤·드래그도 동일한 안전 게이트와 모드를 거치며, 대상 앱의 프레임만 전송됩니다. M1 Pro(MLX)에서 한 단계에 약 0.95초, 4090급 GPU에서는 약 0.13초 수준입니다. `freefall doctor`로 연결을 확인할 수 있습니다. 원격 서버는 `wss://` 또는 SSH 터널과 함께 `DEXTER_SERVER_KEY`(서버) 및 `FREEFALL_DEXTER_KEY`(Freefall)를 설정하세요. `FREEFALL_DEXTER_ALLOW_CLEARTEXT=1` 없이는 다른 호스트로의 `ws://` 연결을 거부합니다.

## 빠르게 느껴지는 이유

- **스크린샷 턴 대신 연속 화면 스트림.** 화면이 바뀔 때마다 프레임이 스트리밍되어 플래너가 별도 캡처 대기 없이 항상 최신 화면을 봅니다.
- **한 줄씩 즉시 디스패치.** 모델이 두 번째 줄을 작성하는 동안 첫 번째 클릭이 이미 실행됩니다.
- **빠른 판단은 결정 모델로 분리.** 예/아니요 및 단일 선택 질문은 전용 모델에 맡깁니다. 단일 스크린샷 기준 5개의 타입 지정 판단이 OpenAI Decisions API에서는 736ms 걸린 반면 Responses API 첫 텍스트까지는 2,619ms 걸렸습니다(단일 측정치이며 벤치마크는 아닙니다).
- **스트리밍과 겹치는 위험도 검사.** 각 명령 줄이 도착하는 즉시 위험도를 평가하므로 안전 확인이 전체 응답을 기다리지 않습니다.

## Freefall 비교

<p align="center">
  <img src="assets/freefall-feature-compare.png" alt="오픈소스 여부, 지원 모델, 플랫폼, 가격 기준 Freefall과 아래 두 제품 비교. Freefall: MIT, 모든 모델, macOS, 모델 사용량 외 무료.">
</p>

| | Freefall | OpenAI Skydive | HeyClicky |
|---|---|---|---|
| 오픈소스 | 예, MIT | 아니요 | 아니요 (구 MIT 스냅샷만 존재) |
| 지원 모델 | 모든 모델: OpenAI, Anthropic, Gemini, OpenRouter, 로컬, Pi | OpenAI 전용 | 벤더 지정 모델 |
| 플랫폼 | macOS | macOS | macOS 및 Windows |
| 가격 | 무료 (본인 모델 사용량만 과금) | ChatGPT Pro, 월 $100부터 | 무료 티어, $20 및 $100 플랜 |

타사 제품 정보는 2026년 12월 기준입니다.

## 명령 문법

```
move X Y            click X Y [left|right|middle] [xN]     double X Y
drag X1 Y1 X2 Y2    scroll X Y DX DY                        type "text"
press KEY[+KEY]     hold KEY | release KEY                  wait MS
hold mouse [left|right|middle] | release mouse
inspect X Y W H     say "short spoken reply"                done "summary"
task add "..." | task activate ID | task done ID | note "..."
point "Click the \"Apply\" button"   (포인터 레인 설정 시)
press #N            type #N "text"      focus #N             (손쉬운 사용 요소 N)
open "Safari"       open "Downloads"                        (앱 또는 폴더 열기)
point X Y ["label"] | point #N ["label"]                     (가이드 모드: 표시 전용)
circle X Y R        arrow X1 Y1 X2 Y2   highlight X Y W H    clear   (오버레이 그리기)
```

**영어 즉시 명령어** (한국어 즉시 명령어는 [한국어 지원 및 한국어 즉시 명령어](#한국어-지원-및-한국어-즉시-명령어) 표 참고). 아래 요청은 모델을 건너뛰고 브레인이 직접 매칭해 동일한 안전 게이트와 모드를 거쳐 위 명령을 실행합니다:

| 말하거나 입력할 내용 (영어) | 실행되는 명령 |
|---|---|
| `scroll up / down [N]`, `scroll down a bit` | 포인터(⌃Space 사용 시) 또는 화면 중앙 기준 `scroll` |
| `next tab`, `previous tab` | `press control+tab`, `press control+shift+tab` |
| `zoom in`, `zoom out` | `press cmd+=`, `press cmd+-` |
| `press cmd+t`, `press return` | `press ...` |
| `click`, `double click`, `right click` | ⌃Space를 놓는 시점의 포인터 위치 클릭 |
| `type hello`, `type "see you at 5, ok"` | `type "..."` (작업처럼 보이는 문장은 따옴표 사용) |
| `open Safari`, `open the Downloads folder` | `open "..."` (백그라운드: 포커스 유지, 드라이브: 전면 전환, 드라이런: 이름 확인) |
| `again`, `a little more` | 15초 이내 직전 스크롤 반복(또는 절반 이동) |

좌표는 스크린샷 픽셀 단위이며 실행기가 화면 포인트로 변환합니다. 대상 앱을 하나로 제한하면 매 턴마다 해당 앱의 손쉬운 사용 요소가 `#N`으로 함께 나열되어 픽셀을 추측하는 대신 요소 번호로 조작할 수 있습니다. 앱은 실행 직전에 요소를 다시 확인하고 변경됐으면 거부합니다.

## 컴퓨터 밖으로 전송되는 데이터

다른 화면 에이전트와 마찬가지로 Freefall이 실행되는 동안 선택한 모델로 화면이 스트리밍됩니다. 최초 실행 시 프레임이 전송되기 전에 안내 화면이 한 번 표시됩니다: “Freefall은 실행되는 동안 화면, 음성, 그리고 사용 중인 앱의 텍스트를 `<provider>`(으)로 전송합니다.” 사용자가 한 번 동의하면 연결 중 메뉴 막대에 전송 대상이 계속 표시됩니다(예: 작업 중 `화면 → OpenAI`, 대기 중 `요청 시 OpenAI에 공유`, 라우터 경유 시 `OpenRouter (Google 모델)`).

| 항목 | 전체 화면 (기본값) | 프라이빗 모드 (단일 앱) |
|---|---|---|
| 화면 프레임 | 사용 중인 디스플레이의 모든 창 | 선택한 앱의 창만 (나머지는 검은색 마스킹) |
| 음성 | ⌃Space를 누르는 동안, 또는 라이브 모드 활성 중 상시 | 동일 |
| 손쉬운 사용 텍스트 | 조작 중인 앱 (비밀번호 필드 제외) | 선택한 앱만 (비밀번호 필드 제외) |

| 수신 대상 | 내용 | 빈도 |
|---|---|---|
| 선택한 모델 (OpenRouter, OpenAI, Anthropic, Google, Pi 등) | 최신 프레임, 작업, 손쉬운 사용 텍스트 | 플래닝 턴당 1회 |
| 라이브 모델 (기본 Google, 또는 OpenAI) | 음성 및 화면 | 라이브 활성 중 말하는 동안 초당 약 1프레임 |
| OpenAI (키가 저장된 경우) | 길게 눌러 말하기 오디오; 안전 검사용 동작 및 프레임 | 발화 시마다; 클릭·텍스트 입력 시마다 |

로컬 모델을 사용하면 모든 데이터가 Mac 안에 남습니다. `설정 > 개인정보`에서 전체 화면과 프라이빗 모드를 전환할 수 있습니다.

## 안전성

Freefall은 사용자를 대신해 행동하되 방해하지 않으며, 언제든 즉시 멈출 수 있습니다:

- **앱 기본값은 백그라운드 모드.** 내 포인터는 그대로 둔 채 앱 안에서 동작합니다. 드라이런(계획만 수립, 입력 없음)과 드라이브(실제 마우스/키보드, `설정`에서 별도 허용 필요)도 한 번의 클릭으로 전환할 수 있습니다. CLI는 `--live`와 확인을 거치지 않는 한 드라이런으로 유지됩니다.
- **되돌릴 수 없는 작업 전에만 확인.** 메시지·이메일 전송, 삭제, 구매·결제, 자격 증명 입력 전에만 물어봅니다. 그 외 작업은 질문 없이 바로 실행됩니다. `설정 > 안전`에서 확인 요청을 완전히 끌 수도 있습니다.
- **Esc 두 번으로 전체 중지.** 1초 안에 두 번 누르면 모든 동작이 멈추고 눌려 있던 키가 해제됩니다. `--live`는 이 감지를 등록할 수 없으면 시작을 거부합니다.
- **사용자 입력 우선.** CLI와 앱의 드라이브·드라이런 모드에서는 마우스 이동이나 타이핑이 발생하면 에이전트가 즉시 멈춥니다. 백그라운드 모드에서는 다른 앱에서 계속 작업할 수 있으며 Esc 두 번으로 언제든 중지됩니다. 게임패드나 헤드 포인터 같은 보조 장치를 쓴다면 `설정 > 안전 > 포인터 허용 범위`를 `보조 입력`으로 설정하세요. 미세한 드리프트는 제어권 회수로 간주하지 않고, 의도적인 이동·클릭·키 입력만 인식합니다.
- **비밀번호 제외.** 비밀번호 및 보안 필드 값은 절대 읽거나 전송하지 않습니다.
- **텔레메트리 없음.** 타이밍 로그는 내 머신의 `runs/` 아래에만 저장됩니다. 프레임은 사용자가 선택한 모델 프로바이더로만 전송됩니다.
- **로컬 한정 MCP.** HTTP 모드는 `127.0.0.1`에만 바인딩되고 베어러 토큰을 요구합니다. 토큰을 가진 클라이언트는 동일한 브레인과 화면 이미지를 볼 수 있으므로 신뢰하는 클라이언트와만 공유하세요.

보안 취약점은 비공개로 제보해 주세요. [SECURITY.md](SECURITY.md)를 참고하세요.

## 자주 묻는 질문 (FAQ)

**API 키가 꼭 필요한가요?** 체험용으로는 필요 없습니다. 데모 모델은 오프라인 스크립트로 동작하며 Ollama 로컬 모델도 키가 필요 없습니다. 이미 Pi CLI에 `/login`으로 로그인해 두었다면 `pi:` 프로바이더도 별도 키 없이 사용할 수 있습니다. 실제 작업에는 OpenRouter 키 하나로 대부분의 모델을 쓸 수 있고, OpenAI·Anthropic·Gemini 키도 직접 연결할 수 있습니다.

**API 키는 어디에 저장되나요?** 앱은 키를 로그인 키체인에 저장하고 직접 띄우는 브레인 프로세스에 환경 변수로만 전달합니다(모델 키, 라이브 모델 키, 음성용 OpenAI 키). 직접 실행한 브레인과 CLI는 현재 셸 환경 변수를 읽습니다. 키는 파일이나 로그에 절대 기록되지 않으며, 프로바이더 오류가 키를 되돌려 보내더라도 표시·기록 전에 가려집니다.

**Mac 밖으로 무엇이 전송되나요?** 실행 중 전체 화면(프라이빗 모드에서는 단일 앱 창), ⌃Space를 누르거나 라이브 모드가 켜진 동안의 음성, 사용 중인 앱의 텍스트가 선택한 프로바이더로 전송됩니다. [컴퓨터 밖으로 전송되는 데이터](#컴퓨터-밖으로-전송되는-데이터)를 참고하세요. 텔레메트리는 없으며, 데이터가 외부로 나가지 않게 하려면 로컬 모델을 선택하세요.

**내 마우스를 빼앗아가나요?** `설정`에서 직접 허용해야 하는 드라이브 모드에서만 실제 마우스를 사용합니다. 드라이런은 아무 입력도 보내지 않으며, 백그라운드는 내 포인터를 그대로 둔 채 앱 안에서 동작합니다. 모든 모드에서 Esc 두 번으로 즉시 중지할 수 있습니다.

**Xcode가 필요한가요?** 아니요. Command Line Tools만으로 빌드와 테스트가 모두 가능합니다.

**앱이 브레인을 찾을 수 없다고 합니다.** Freefall 폴더에서 `make app`을 실행한 뒤(브레인 위치가 기록됨) 다시 시도하세요. 나머지 부족한 항목은 `make doctor`가 안내합니다.

**Windows나 Linux를 지원하나요?** 아직 정식 지원하지 않습니다. Freefall은 macOS 14 이상 전용입니다. Windows는 기여자를 위한 실험적·미검증 CLI가 진행 중입니다([이슈 #63](https://github.com/walidboulanouar/freefall/issues/63)).

## 로드맵

- 직접 빌드하지 않아도 되는 서명·공증된 앱 배포
- MCP 서버: 더 많은 도구 및 원격 브레인 지원
- 더 많은 프로바이더와 결정 백엔드
- 모델별 공개 지연 시간 벤치마크

## 기여하기

Pull Request를 환영합니다. 테스트는 네트워크나 실제 입력 없이 오프라인으로 실행됩니다. 개발 환경 설정과 안전한 실행 규칙은 [CONTRIBUTING.md](CONTRIBUTING.md)를 참고하세요.

```bash
make test                     # Python 테스트 후 Swift 테스트 실행 (CI에서도 macOS에서 동일하게 실행)
```

## 라이선스

MIT. [LICENSE](LICENSE)를 참고하세요.

선택적 포인터 레인은 Steelman Labs의 [Dexter-1 0.8B](https://huggingface.co/SteelmanLabs/Dexter-1-0.8B)를 사용하며, 모델과 [서버 코드](https://github.com/Steelman-Labs/dexter)는 Apache 2.0 라이선스로 배포됩니다. 둘 다 번들되어 있지 않으며 사용자가 직접 서버를 실행합니다.
