"""freefall run | doctor | replay | bench"""
from __future__ import annotations

import argparse
import asyncio
import errno
import os
import sys
import time
from contextlib import aclosing
from pathlib import Path

from . import __version__
from .config import Config, ConfigError, load_config, split_spec

DEFAULT_PING_MODELS = {
    "openai": "openai:gpt-6-luna",
    "anthropic": "anthropic:claude-haiku-5-5",
    "gemini": "gemini:gemini-3.1-flash-lite",
    "openrouter": "openrouter:google/gemini-3.1-flash-lite",
}


# --------------------------------------------------------------------- helpers
def _apply_key_envs(cfg: Config, pairs: list[str] | None) -> None:
    for pair in pairs or []:
        vendor, sep, env = pair.partition("=")
        if not sep or not env:
            raise SystemExit(f"--key-env expects VENDOR=ENV_NAME, got {pair!r}")
        cfg.set_key_env(vendor.strip().lower(), env.strip())


def _config_from_args(args) -> Config:
    overrides = {
        "provider": getattr(args, "provider", None),
        "decider": getattr(args, "decider", None),
        "max_turns": getattr(args, "max_turns", None),
        "fps": getattr(args, "fps", None),
        "display": getattr(args, "display", None),
        "stt": getattr(args, "stt", None),
        "runs_dir": getattr(args, "runs_dir", None),
        "pointer": getattr(args, "pointer", None),
    }
    cfg = load_config(getattr(args, "config", None), overrides)
    if getattr(args, "exclude_app", None):
        cfg.exclude_bundle_ids = list(cfg.exclude_bundle_ids) + list(args.exclude_app)
    _apply_key_envs(cfg, getattr(args, "key_env", None))
    return cfg


def _key_vendor(spec: str) -> str | None:
    """The vendor whose key a spec needs (None = no key needed)."""
    vendor, rest = split_spec(spec)
    if vendor in {"local", "heuristic", "none", "fake", "ollama", "lmstudio", "vllm", "openai-compatible",
                  "chatgpt", "codex", "pi"}:
        return None
    if vendor == "structured":
        return _key_vendor(rest)
    if vendor in {"jev", "typesafe"} and rest.startswith("openrouter:"):
        return "openrouter"
    return {
        "openai-decisions": "openai", "decisions": "openai", "jev": "typesafe",
        "claude": "anthropic", "google": "gemini", "gemini-live": "gemini", "gemini-computer-use": "gemini",
        "openai-realtime": "openai", "realtime": "openai",
    }.get(vendor, vendor)


def _vendor_has_key(cfg: Config, spec: str) -> bool:
    key_vendor = _key_vendor(spec)
    return key_vendor is None or cfg.api_key(key_vendor) is not None


# ---------------------------------------------------------------------- doctor
def _perm_checks_windows() -> list[tuple[str, str, str]]:
    """Windows has no TCC-style permission prompts; report what applies."""
    rows = []
    try:
        import ctypes

        elevated = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        elevated = False
    rows.append(("Screen capture", "ok", "capture (no permission prompt on Windows)"))
    rows.append(
        (
            "Input injection",
            "ok" if elevated else "limited",
            "--live" + ("" if elevated else " (elevated targets need running as administrator)"),
        )
    )
    try:
        import sounddevice  # noqa: F401

        rows.append(("Microphone", "ok", "--voice (optional extra installed)"))
    except Exception:
        rows.append(("Microphone", "not checked", "--voice needs pip install 'freefall[voice]'"))
    return rows


def _perm_checks_macos() -> list[tuple[str, str, str]]:
    rows = []
    try:
        import Quartz as Q

        rows.append(("Screen Recording", "ok" if Q.CGPreflightScreenCaptureAccess() else "MISSING", "capture"))
        rows.append(("Input Monitoring", "ok" if Q.CGPreflightListenEventAccess() else "MISSING", "user-input interrupt, Esc x2"))
        rows.append(("Post events", "ok" if Q.CGPreflightPostEventAccess() else "MISSING", "--live injection"))
    except Exception as exc:
        rows.append(("Quartz", f"ERROR {exc}", ""))
    from .act.ax import is_trusted

    rows.append(("Accessibility", "ok" if is_trusted() else "MISSING", "AX inspect, --live injection"))
    try:
        import AVFoundation as AV

        status = AV.AVCaptureDevice.authorizationStatusForMediaType_(AV.AVMediaTypeAudio)
        names = {0: "not asked yet", 1: "restricted", 2: "DENIED", 3: "ok"}
        rows.append(("Microphone", names.get(int(status), str(status)), "--voice"))
    except Exception as exc:
        rows.append(("Microphone", f"unknown ({type(exc).__name__})", "--voice"))
    return rows


def _perm_checks() -> list[tuple[str, str, str]]:
    if sys.platform == "win32":
        return _perm_checks_windows()
    return _perm_checks_macos()


async def _ping(spec: str, cfg: Config) -> str:
    from .providers import get_provider
    from .providers.base import Message

    try:
        p = get_provider(spec, cfg)
        t0 = time.perf_counter()
        first = None
        text = ""
        async for chunk in p.stream([Message("user", "Reply with the single word: ok")], max_tokens=20):
            if first is None:
                first = (time.perf_counter() - t0) * 1000
            text += chunk
        total = (time.perf_counter() - t0) * 1000
        return f"ok  first token {first or 0:.0f} ms, total {total:.0f} ms, reply {text.strip()[:20]!r}"
    except Exception as exc:
        return f"FAIL {type(exc).__name__}: {str(exc)[:160]}"


def _is_loopback(url: str) -> bool:
    import ipaddress
    from urllib.parse import urlparse

    host = (urlparse(url).hostname or "").strip().lower()
    if host in {"localhost", "::1"} or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _local_server_status(r, url: str) -> str:
    if r.status_code != 200:
        return f"HTTP {r.status_code} ({url})"
    try:
        payload = r.json()
    except Exception:
        return f"unexpected response ({url})"
    if not isinstance(payload, dict) or "data" not in payload:
        return f"unexpected response ({url})"
    data = payload["data"]
    if data is None:
        return f"reachable at {url} (0 models)"
    if not isinstance(data, list):
        return f"unexpected response ({url})"
    return f"reachable at {url} ({len(data)} models)"


async def _local_servers(cfg: Config, transport=None) -> list[tuple[str, str]]:
    import httpx

    out = []
    # Loopback servers skip HTTP(S)_PROXY: a proxy cannot reach this Mac's localhost.
    async with (
        httpx.AsyncClient(timeout=0.5, trust_env=False, transport=transport) as local_c,
        httpx.AsyncClient(timeout=0.5, transport=transport) as remote_c,
    ):
        for vendor in ("ollama", "lmstudio", "vllm"):
            try:
                url = cfg.base_url(vendor)
            except ValueError as exc:
                out.append((vendor, f"misconfigured: {exc}"))
                continue
            c = local_c if _is_loopback(url) else remote_c
            try:
                r = await c.get(f"{url}/models")
                out.append((vendor, _local_server_status(r, url)))
            except Exception:
                out.append((vendor, f"not running ({url})"))
    return out


KEY_ENV_FOR = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY",
               "openrouter": "OPENROUTER_API_KEY"}

# Freefall.app: provider names in Settings -> brain vendor. Keys live in the
# login Keychain (service ai.freefall.app, account = env var name) and reach
# only the brain the app starts, as that process's environment.
APP_ID = "ai.freefall.app"
APP_PROVIDERS = {"openrouter": "openrouter", "openai": "openai", "anthropic": "anthropic", "gemini": "gemini",
                 "local": "ollama", "pi": "pi", "demo": "fake"}
# Set by Freefall.app on the brain it starts: the key env var names it supplied
# from the Keychain (names only, never values). Present = the app started us.
APP_KEYS_ENV = "FREEFALL_APP_KEYS"


def app_keychain_service() -> str:
    return os.environ.get("FREEFALL_KEYCHAIN_SERVICE") or APP_ID


def _run_quiet(argv: list[str]):
    import subprocess

    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None


def app_selection(run=_run_quiet) -> tuple[str | None, bool | None]:
    """(provider picked in Freefall.app, is its key saved in the Keychain).

    Reads the app's settings and asks the Keychain whether an item exists
    (`security find-generic-password` without -g/-w: attributes only, the key
    is never read or printed, and there is no prompt)."""
    r = run(["/usr/bin/defaults", "read", APP_ID, "provider"])
    if r is None or r.returncode != 0 or not r.stdout.strip():
        return None, None
    name = r.stdout.strip()
    account = KEY_ENV_FOR.get(APP_PROVIDERS.get(name.lower(), ""))
    if account is None:
        return name, None
    k = run(["/usr/bin/security", "find-generic-password", "-s", app_keychain_service(), "-a", account])
    return name, (None if k is None else k.returncode == 0)


def selected_key_report(cfg: Config, app_provider: str | None, app_key_saved: bool | None) -> list[str]:
    """Plain words: the selected model, and whether its key is available. Never a key value."""
    lines = []
    key_vendor = _key_vendor(cfg.provider)
    if key_vendor is None:
        lines.append(f"Selected model: {cfg.provider} (needs no key)")
    else:
        env = " or ".join(cfg.key_envs.get(key_vendor, [])) or f"a {key_vendor} key"
        src = cfg.api_key_source(key_vendor)
        lines.append(f"Selected model: {cfg.provider}. Its key {env} is "
                     + (f"available here (from ${src})." if src else "NOT set in this terminal."))
    if app_provider:
        account = KEY_ENV_FOR.get(APP_PROVIDERS.get(app_provider.lower(), ""))
        if account is None:
            lines.append(f"Freefall.app uses {app_provider}, which needs no key.")
        elif app_key_saved:
            lines.append(f"Freefall.app uses {app_provider}. Its key {account} is saved in the Keychain and goes "
                         "only to the brain the app starts. A brain you start here reads this terminal instead.")
        elif app_key_saved is False:
            lines.append(f"Freefall.app uses {app_provider}, but no {account} is saved in the app yet. "
                         "Paste it in Freefall > Settings > Models.")
        else:
            lines.append(f"Freefall.app uses {app_provider}; could not check the Keychain for {account}.")
    return lines
PERM_PANES = {
    "Screen Recording": ("Privacy_ScreenCapture", "Screen & System Audio Recording",
                         "화면을 볼 수 없어 모델에 프레임이 전달되지 않습니다."),
    "Accessibility": ("Privacy_Accessibility", "Accessibility",
                      "라이브 모드에서 버튼을 누르거나 입력할 수 없습니다."),
    "Input Monitoring": ("Privacy_ListenEvent", "Input Monitoring",
                         "중지 키(Esc 두 번)와 사용자 입력 감지가 동작하지 않습니다."),
    "Post events": ("Privacy_Accessibility", "Accessibility",
                    "라이브 모드에서 클릭이나 키 입력을 보낼 수 없습니다."),
}


def _host_app() -> str:
    """Plain name of the app that owns this terminal's permissions."""
    term = os.environ.get("TERM_PROGRAM", "")
    return {"Apple_Terminal": "Terminal", "iTerm.app": "iTerm", "vscode": "Visual Studio Code (or Cursor)",
            "WezTerm": "WezTerm", "ghostty": "Ghostty", "WarpTerminal": "Warp"}.get(term, term or "터미널 앱")


def doctor_fixes(perms: list[tuple[str, str, str]], key_vendors: set[str], local_up: set[str], cfg: Config,
                 host_app: str = "your terminal app") -> list[str]:
    """Plain-word fixes for what `doctor` found. Empty list = nothing to fix."""
    fixes: list[str] = []
    for name, status, _why in perms:
        if name == "Microphone":
            if status == "DENIED":
                fixes.append(f"Microphone is blocked for {host_app} ({host_app}에서 마이크 권한이 차단되었습니다. "
                             "--voice 사용 시에만 필요하며, 시스템 설정 > 개인정보 보호 및 보안 > 마이크에서 켠 뒤 앱을 다시 시작하세요).")
            continue
        if status == "ok" or name not in PERM_PANES:
            continue
        pane, label, effect = PERM_PANES[name]
        fixes.append(f"{name} is off ({effect}) — 시스템 설정 > 개인정보 보호 및 보안 > {label}에서 "
                     f"turn on {host_app} 후 앱을 완전히 종료했다가 다시 여세요. 바로가기: "
                     f"open 'x-apple.systempreferences:com.apple.preference.security?{pane}'")
    vendor, _ = split_spec(cfg.provider)
    usable = bool(key_vendors) or bool(local_up)
    if not usable and sys.platform == "win32":
        fixes.append("No model is reachable (연결 가능한 모델이 없습니다). PowerShell에서 $env:OPENROUTER_API_KEY를 설정하거나 "
                     "Ollama를 시작하거나 Pi CLI(--provider pi:)를 사용하세요. "
                     "오프라인 데모: freefall run --provider fake:demo --text hi")
    elif not usable:
        fixes.append("No model is reachable (연결 가능한 모델이 없습니다: 환경 변수에 API 키가 없고 실행 중인 로컬 서버도 없습니다). "
                     "다음 중 하나를 선택하세요: export OPENROUTER_API_KEY=... (키 하나로 여러 모델 사용), "
                     "Ollama 시작(ollama serve), ChatGPT 플랜(codex login 후 --provider chatgpt:), "
                     "또는 Pi CLI(npm install -g @earendil-works/pi-coding-agent 후 --provider pi:). "
                     "Freefall.app을 사용하는 경우 Settings > Models에 키를 붙여 넣으세요(앱이 시작한 브레인에만 전달됩니다). "
                     "모델 없이 테스트: freefall run --provider fake:demo --text hi")
    elif not _vendor_has_key(cfg, cfg.provider):
        env = KEY_ENV_FOR.get(vendor, f"the {vendor} key")
        alt = next((DEFAULT_PING_MODELS[v] for v in DEFAULT_PING_MODELS if v in key_vendors), None)
        hint = f", 또는 키가 있는 모델 사용: --provider {alt}" if alt else ""
        fixes.append(f"설정된 모델 {cfg.provider}에 필요한 키가 없습니다 (needs {env}). "
                     f"환경 변수에 {env}를 설정하세요{hint}.")
    return fixes


def doctor_notes(cfg: Config) -> list[str]:
    """Things that work but could be better. Not problems."""
    notes = []
    if not _vendor_has_key(cfg, cfg.decider):
        notes.append(f"The safety checker {cfg.decider} has no key, so Freefall uses the offline 'local' checker. "
                     "That works; set OPENAI_API_KEY for a smarter one.")
    return notes


def pointer_check(cfg: Config, probe=None) -> tuple[str, str | None]:
    """(status line, fix or None) for the pointer lane. Sends no frames."""
    if not cfg.pointer or cfg.pointer.strip().lower() in ("off", "none"):
        return "off (optional: FREEFALL_POINTER=dexter and FREEFALL_DEXTER_URL=ws://host:port/ws)", None
    from .point import PointerError, pointer_url
    from .point.dexter import cleartext_remote
    from .point.dexter import probe as dexter_probe

    try:
        url = pointer_url(cfg.pointer, cfg)
    except PointerError as exc:
        return f"MISCONFIGURED: {exc}", f"The pointer lane is on but {exc}."
    try:
        status = asyncio.run((probe or dexter_probe)(url, cfg.api_key("dexter")))
    except PointerError as exc:
        return f"NOT REACHABLE: {exc}", (
            f"The pointer lane is on but no dexter-server answers at {url}. Start one (on a Mac: "
            "dexter-server serve --host 127.0.0.1 --port 8770 --device mlx), fix FREEFALL_DEXTER_URL, "
            "or unset FREEFALL_POINTER.")
    line = f"{url} ok, {status}"
    if cleartext_remote(url):
        line += " (WARNING: ws:// to another host sends app frames unencrypted; use wss:// or an SSH tunnel)"
    return line + ". Frames flow only from a client with a target app.", None


def chatgpt_plan_check(cfg: Config, find=None, status=None) -> tuple[str, str | None]:
    """(status line, fix or None) for "Use my ChatGPT plan". Runs only
    `codex login status` and reports its category: never a token, never the
    CLI's own output, and Codex's credential files are never opened."""
    from .providers import chatgpt

    codex = (find or chatgpt.find_codex)(cfg)
    selected = split_spec(cfg.provider)[0] in ("chatgpt", "codex")
    if not codex:
        return ("Codex CLI not found (optional: lets Freefall use your ChatGPT plan, provider chatgpt:)",
                chatgpt.INSTALL_HINT if selected else None)
    state = (status or chatgpt.login_status)(codex)
    words = {"chatgpt": "signed in with ChatGPT", "api-key": "signed in with an API key (not a ChatGPT plan)",
             "signed-out": "not signed in", "unknown": "sign-in state unknown"}[state]
    line = f"Codex CLI at {codex}, {words}" + ("; selected" if selected else "; use it with --provider chatgpt:")
    fix = None
    if selected and state in ("signed-out", "unknown"):
        fix = f"The ChatGPT plan is selected but the Codex CLI is {words}. {chatgpt.SIGN_IN_HINT}"
    return line, fix


def _pi_plan_state(cfg: Config, find=None, status=None) -> tuple[str, str, str | None]:
    """(state, status line, fix or None) for the Pi CLI provider (`pi:`)."""
    from .providers import pi

    pi_bin = (find or pi.find_pi)(cfg)
    selected = split_spec(cfg.provider)[0] == "pi"
    if not pi_bin:
        return (
            "missing",
            "Pi CLI를 찾을 수 없음 (선택 사항: provider pi: 로 Pi CLI 사용)",
            pi.INSTALL_HINT if selected else None,
        )
    state, detail = (status or pi.pi_status)(pi_bin)
    suffix = "; 선택됨" if selected else "; 사용: --provider pi:"
    if state == "ready":
        model = f" ({detail})" if detail else ""
        return state, f"Pi CLI ({pi_bin}), 준비됨{model}{suffix}", None
    if state == "no-model":
        fix = f"Pi CLI가 선택되었지만 사용할 모델이 설정되지 않았습니다. {pi.SETUP_HINT}" if selected else None
        return state, f"Pi CLI ({pi_bin}), 모델 미설정{suffix}", fix
    if state == "installed":
        ver = f" v{detail}" if detail else ""
        return state, f"Pi CLI ({pi_bin}){ver}, 설치됨 (기본 모델 사용){suffix}", None
    fix = f"Pi CLI가 선택되었지만 상태를 확인할 수 없습니다. {pi.SETUP_HINT}" if selected else None
    return "unknown", f"Pi CLI ({pi_bin}), 상태 확인 불가{suffix}", fix


def pi_plan_check(cfg: Config, find=None, status=None) -> tuple[str, str | None]:
    """(status line, fix or None) for the Pi CLI provider (`pi:`)."""
    _state, line, fix = _pi_plan_state(cfg, find=find, status=status)
    return line, fix


def _port_open(host: str, port: int) -> bool:
    import socket

    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) == 0


def cmd_doctor(args) -> int:
    cfg = _config_from_args(args)
    print(f"freefall {__version__} doctor (환경 진단)\n")
    print("권한 (이 터미널을 실행하는 앱 기준):")
    perms = _perm_checks()
    for name, status, why in perms:
        print(f"  {name:<17} {status:<14} {why}")
    try:
        from .capture.displays import cursor_position, list_displays

        print("\n디스플레이:")
        unit = "px" if sys.platform == "win32" else "pt"
        for d in list_displays():
            main = " main" if d.is_main else ""
            print(f"  id {d.display_id}{main}: origin ({d.x:.0f},{d.y:.0f}) {d.width_pt:.0f}x{d.height_pt:.0f} {unit} @{d.scale:g}x")
        cx, cy = cursor_position()
        print(f"  커서 위치: ({cx:.0f},{cy:.0f})")
    except Exception as exc:
        print(f"\n디스플레이: 오류 {exc}")
    print("\n제공자 키 (환경 변수 이름만 표시, 값은 출력하지 않음):")
    for vendor in ("openai", "anthropic", "gemini", "openrouter", "openai-compatible", "typesafe", "deepgram"):
        src = cfg.api_key_source(vendor)
        status = f"${src} 에서 찾음" if src else "없음 (" + " | ".join(cfg.key_envs.get(vendor, [])) + ")"
        print(f"  {vendor:<18} {status}")
    print("\n로컬 OpenAI 호환 서버:")
    local = asyncio.run(_local_servers(cfg))
    for vendor, status in local:
        print(f"  {vendor:<18} {status}")
    print(f"\n설정: provider={cfg.provider} decider={cfg.decider} stt={cfg.stt}")
    selection = (None, None) if sys.platform == "win32" else app_selection()
    for line in selected_key_report(cfg, *selection):
        print(line)
    brain_up = _port_open("127.0.0.1", 8765)
    how = "freefall serve 로 시작" if sys.platform == "win32" else "Freefall.app이 자동 실행하며, 직접 실행: freefall serve"
    print("브레인 (127.0.0.1:8765): " + ("실행 중" if brain_up else f"실행 중이 아님 ({how})"))
    if args.ping:
        print("\n핑 테스트 (아주 작은 텍스트 요청):")
        specs = args.ping_spec or [s for v, s in DEFAULT_PING_MODELS.items() if cfg.api_key(v)]
        for spec in specs:
            print(f"  {spec:<40} {asyncio.run(_ping(spec, cfg))}")
    point_line, point_fix = pointer_check(cfg)
    print(f"포인터 레인: {point_line}")
    plan_line, plan_fix = chatgpt_plan_check(cfg)
    print(f"ChatGPT 플랜: {plan_line}")
    pi_state, pi_line, pi_fix = _pi_plan_state(cfg)
    print(f"Pi CLI: {pi_line}")
    keys = {v for v in KEY_ENV_FOR if cfg.api_key(v)}
    up = {v for v, s in local if s.startswith("reachable")}
    if "signed in with ChatGPT" in plan_line:
        up.add("chatgpt")  # the user's ChatGPT plan is a usable model with no key
    if pi_state in ("ready", "installed"):
        up.add("pi")  # installed Pi CLI is a usable model with no Freefall API key
    fixes = doctor_fixes(perms, keys, up, cfg, _host_app())
    if point_fix:
        fixes.append(point_fix)
    if plan_fix:
        fixes.append(plan_fix)
    if pi_fix:
        fixes.append(pi_fix)
    for note in doctor_notes(cfg):
        print(f"\n참고: {note}")
    if not fixes:
        print('\n모두 정상입니다. 안전한 드라이런을 실행해 보세요: freefall run --text "다운로드 폴더 열어줘"')
    else:
        print(f"\n수정 필요 ({len(fixes)}):")
        for i, fix in enumerate(fixes, 1):
            print(f"  {i}. {fix}")
    return 0


# ------------------------------------------------------------------------- run
async def _run_async(args, cfg: Config) -> int:
    from .act.backend import make_input_backend
    from .act.executor import Executor
    from .brain import Brain, BrainConfig, Printer, timing_table
    from .capture.backends import make_backend
    from .capture.capturer import Capturer
    from .capture.displays import cursor_position, pick_display
    from .capture.gate import ChangeGate
    from .capture.ring import FrameRing
    from .clock import SessionClock
    from .decide import get_decider
    from .providers import get_provider
    from .providers._http import aclose_all
    from .safety import KillSwitch, SafetyGate, terminal_confirm
    from .tasks import TaskStore
    from .telemetry import Telemetry

    live = bool(args.live)
    clock = SessionClock()
    out = Printer(clock)
    tele = Telemetry(cfg.runs_dir, clock)
    out(f"freefall {__version__} | mode={'LIVE' if live else 'dry-run (nothing is injected)'} | session {tele.session_id}")

    provider = get_provider(cfg.provider, cfg)
    decider_spec = cfg.decider
    if not _vendor_has_key(cfg, decider_spec):
        out(f"decider {decider_spec}: key missing, using offline 'local' decider")
        decider_spec = "local"
    decider = get_decider(decider_spec, cfg)
    out(f"provider={provider.name} decider={getattr(decider, 'name', decider_spec)}")
    tele.event("session", version=__version__, live=live, provider=provider.name, decider=decider_spec,
               config={k: v for k, v in cfg.public_dict().items() if k not in {"key_envs", "base_urls"}})

    try:
        display = pick_display(cfg.display)
        backend = make_backend(args.capture_backend, cfg.exclude_bundle_ids)
    except Exception as exc:
        out(f"capture unavailable: {exc}")
        tele.close()
        return 2
    ring = FrameRing(cfg.ring_size)
    capturer = Capturer(
        backend, display, clock, ring, fps=cfg.fps, max_edge=cfg.max_edge, jpeg_quality=cfg.jpeg_quality,
        gate=ChangeGate(cfg.change_threshold, cfg.heartbeat_s),
    )
    unit = "px" if sys.platform == "win32" else "pt"
    out(f"capture: {backend.name} display {display.display_id} {display.width_pt:.0f}x{display.height_pt:.0f} {unit} "
        f"@{display.scale:g}x, <= {cfg.max_edge} px, {cfg.fps:g} fps max, change-gated")
    capturer.start()

    killswitch = KillSwitch()
    exec_backend = make_input_backend(live)
    executor = Executor(exec_backend, clock, killswitch, live=live)
    gate = SafetyGate(decider, threshold=cfg.risk_threshold, timeout_s=cfg.risk_timeout_s, mode=cfg.risk_check,
                      confirm=terminal_confirm, live=live,
                      confirmations=cfg.confirmations and not getattr(args, "no_confirm", False))
    tasks = TaskStore(Path(cfg.data_dir) / "tasks.sqlite", session=tele.session_id)
    from .act.ax import element_chain

    brain = Brain(
        provider=provider, decider=decider, ring=ring, executor=executor, gate=gate, clock=clock,
        telemetry=tele, tasks=tasks, killswitch=killswitch, printer=out, cursor=cursor_position,
        ax_chain=None if sys.platform == "win32" else element_chain,
        config=BrainConfig(max_turns=cfg.max_turns, max_seconds=cfg.max_seconds, max_tokens=cfg.max_tokens,
                           frames_per_turn=cfg.frames_per_turn, app_response_timeout_s=cfg.app_response_timeout_s,
                           coordinate_space=cfg.coordinate_space,
                           dry_run=not live, show_events=not args.quiet),
    )

    monitor = None
    if not args.no_tap:
        from .act.interrupt import UserInputMonitor

        loop = asyncio.get_running_loop()
        monitor = UserInputMonitor(
            killswitch,
            on_user_input=(lambda kind: loop.call_soon_threadsafe(brain.interrupt, f"user {kind}")) if live else None,
            on_kill=lambda: loop.call_soon_threadsafe(out, "KILL SWITCH: Esc x2, stopping"),
        ).start()
        brain.user_idle = monitor.idle_for
        if monitor.error:
            out(f"warning: {monitor.error}; Esc x2 and user-input interruption are OFF")
            if live:
                out("refusing --live without the input monitor")
                monitor.stop()
                tasks.close()
                tele.close()
                await aclose_all()
                capturer.stop()
                return 2
        else:
            out("input tap on: Esc twice within 1 s stops everything" + ("; your input pauses the agent" if live else ""))

    task_text = args.text
    voice_task = None
    try:
        if args.voice or args.voice_file:
            try:
                task_text = await _voice_start(args, cfg, decider, brain, out)
            except Exception as exc:
                out(f"voice input unavailable: {exc}")
                return 2
            if task_text is None:
                out("no utterance addressed to the agent; nothing to do")
                return 1
            voice_task = brain._voice_task  # type: ignore[attr-defined]
        if not task_text:
            out("nothing to do: pass --text or --voice/--voice-file")
            return 2
        out(f"task: {task_text}")
        result = await brain.run(task_text)
    except KeyboardInterrupt:
        killswitch.trigger("Ctrl+C")
        raise
    finally:
        executor.release_all()
        capturer.stop()
        if monitor:
            monitor.stop()
        if voice_task:
            voice_task.cancel()
        await aclose_all()

    if result.status == "unverified":
        out(f"result: unverified after {result.turns} turn(s), {result.commands} command(s); "
            f"model claimed: {result.summary}")
        out(f"  why: {result.error}")
    else:
        out(f"result: {result.status} after {result.turns} turn(s), {result.commands} command(s)"
            + (f": {result.summary}" if result.summary else "") + (f" [{result.error}]" if result.error else ""))
    print("\nPer-action clocks (ms): obs=observation net=transport inf=inference line=writing the line "
          "disp=dispatch app=app response fb=feedback")
    print(timing_table(result.timings))
    cs = capturer.stats
    print(f"\ncapture: {cs['grabs']} grabs, {cs['kept']} kept by change gate, last grab {cs['grab_ms']} ms, "
          f"encode {cs['encode_ms']} ms" + (f", errors {cs['errors']} ({capturer.last_error})" if cs["errors"] else ""))
    print(f"log: {tele.path}")
    tele.close()
    tasks.close()
    ok = {"done", "max_turns"} | ({"unverified"} if not live else set())  # dry-run cannot verify
    return 0 if result.status in ok else 1


async def _voice_start(args, cfg: Config, decider, brain, out):
    """Start the voice pipeline; return the first utterance addressed to us
    (possibly a partial, before the user finished speaking)."""
    from .audio import VoicePipeline, make_stt, mic_chunks, wav_chunks

    stt = make_stt(cfg.stt, cfg)
    first: asyncio.Future = asyncio.get_running_loop().create_future()

    def on_intent(text: str) -> None:
        out(f"voice intent: {text!r}")
        brain.task_from_partial = True
        if not first.done():
            first.set_result(text)

    def on_final(text: str) -> None:
        out(f"voice final: {text!r}")
        brain.add_utterance(text)

    pipe = VoicePipeline(stt, decider, partial_every_s=cfg.partial_every_s, on_intent=on_intent, on_final=on_final)
    source = wav_chunks(args.voice_file, realtime=True) if args.voice_file else mic_chunks()
    out(f"voice: {'file ' + args.voice_file if args.voice_file else 'microphone'} -> VAD -> {stt.name}")

    async def run_pipe() -> None:
        try:
            async with aclosing(source):
                await pipe.run(source)
        except asyncio.CancelledError:
            first.cancel()
            raise
        except Exception as exc:
            if not first.done():
                first.set_exception(exc)
            elif not first.cancelled():
                out(f"voice input stopped: {exc}")
        else:
            if not first.done():
                first.set_result(None)

    worker = asyncio.create_task(run_pipe())
    brain._voice_task = worker  # type: ignore[attr-defined]
    try:
        return await first
    except asyncio.CancelledError:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        raise


def cmd_run(args) -> int:
    cfg = _config_from_args(args)
    if args.live:
        if split_spec(cfg.provider)[0] == "fake":
            print(f"refusing --live: {cfg.provider} is a scripted model that does not look at the screen, "
                  "so it runs in dry-run only. Pick a real model for --live.")
            return 2
        if sys.platform == "win32" and args.no_tap:
            print("Windows live input requires the Esc and user-input hooks. Remove --no-tap.")
            return 2
        cfg.dry_run = False
        if not args.yes_live:
            print("LIVE mode moves your mouse and types on this computer. Esc twice stops it.")
            try:
                answer = input("Type 'live' to continue: ")
            except EOFError:
                print("aborted: no terminal to type the confirmation in; use --yes-live to skip it")
                return 2
            if answer.strip() != "live":
                print("aborted")
                return 2
    try:
        return asyncio.run(_run_async(args, cfg))
    except KeyboardInterrupt:
        print("\nstopped (Ctrl+C); held keys released")
        return 130


# ---------------------------------------------------------------------- replay
def cmd_replay(args) -> int:
    from .brain import timing_table
    from .clock import ActionTiming
    from .telemetry import RunRecordError, iter_run

    path = Path(args.run)
    if path.is_dir():
        latest = max(
            (entry for entry in path.glob("*.jsonl") if entry.is_file()),
            key=lambda entry: (entry.stat().st_mtime_ns, entry.name),
            default=None,
        )
        if latest is None:
            print(f"no runs in {path}")
            return 1
        path = latest
    events = []
    incomplete = False
    try:
        for event in iter_run(path):
            events.append(event)
    except RunRecordError as exc:
        if not exc.unterminated or not events:
            print(f"cannot replay {path}: {exc}", file=sys.stderr)
            return 1
        incomplete = True
        print(
            f"warning: {path}: {exc} at the end of the log; showing complete records only",
            file=sys.stderr,
        )
    except OSError as exc:
        print(f"cannot replay {path}: {exc.strerror}", file=sys.stderr)
        return 1
    timings = []
    print(f"replay {path}")
    for ev in events:
        kind = ev["type"]
        if kind == "session":
            print(f"session: provider={ev.get('provider')} decider={ev.get('decider')} live={ev.get('live')}")
        elif kind == "turn":
            print(f"[{ev['t']:7.3f}] turn {ev['turn']} frame #{ev['frame_seq']}")
        elif kind == "turn_done":
            for line in (ev.get("text") or "").splitlines():
                if line.strip():
                    print(f"           | {line}")
        elif kind == "timing":
            fields = {k: ev.get(k) for k in ActionTiming.__dataclass_fields__}
            timings.append(ActionTiming(**fields))
        elif kind == "run_done":
            print(f"[{ev['t']:7.3f}] {ev['status']}: {ev.get('summary', '')}")
    if timings:
        print()
        print(timing_table(timings))
    return 1 if incomplete else 0


# ----------------------------------------------------------------------- bench
def cmd_bench(args) -> int:
    if args.target == "live" and sys.platform == "win32":
        print("bench live requires the macOS app", file=sys.stderr)
        return 2
    if args.target == "live":
        from .bench_live import bench_live

        cfg = _config_from_args(args)
        try:
            return asyncio.run(bench_live(args, cfg))
        except KeyboardInterrupt:
            return 130
    from .capture.backends import make_backend
    from .capture.displays import pick_display
    from .capture.gate import encode_jpeg

    cfg = _config_from_args(args)
    try:
        display = pick_display(cfg.display)
        backend = make_backend(args.capture_backend, cfg.exclude_bundle_ids)
    except Exception as exc:
        print(f"capture unavailable: {exc}", file=sys.stderr)
        return 2
    grabs, encs, sizes = [], [], []
    for _ in range(args.n):
        t0 = time.perf_counter()
        img = backend.grab(display, cfg.max_edge)
        t1 = time.perf_counter()
        jpeg = encode_jpeg(img, cfg.jpeg_quality)
        t2 = time.perf_counter()
        grabs.append((t1 - t0) * 1000)
        encs.append((t2 - t1) * 1000)
        sizes.append(len(jpeg))
    med = lambda xs: sorted(xs)[len(xs) // 2]  # noqa: E731
    print(f"capture {backend.name}: {img.width}x{img.height}, grab median {med(grabs):.1f} ms, "
          f"jpeg q{cfg.jpeg_quality} median {med(encs):.1f} ms, {med(sizes) // 1024} KB")
    if args.provider:
        for _ in range(args.provider_n):
            print(f"{args.provider}: {asyncio.run(_ping(args.provider, cfg))}")
    return 0


# ------------------------------------------------------------------------ main
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="freefall", description="macOS 및 Windows용 음성·화면 컴퓨터 제어 에이전트")
    p.add_argument("--version", action="version", version=f"freefall {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--config", help="TOML 설정 파일 경로")
        sp.add_argument("--key-env", action="append", metavar="VENDOR=ENV",
                        help="VENDOR 키를 읽을 환경 변수 이름 (예: anthropic=MY_CLAUDE_KEY)")
        sp.add_argument("--display", type=int, help="0 = 커서가 있는 디스플레이(기본값), N = N번째 디스플레이")
        sp.add_argument("--exclude-app", action="append", metavar="BUNDLE_ID", help="캡처에서 제외할 앱 (macOS 전용)")
        sp.add_argument("--capture-backend", default="auto", choices=["auto", "sck", "mss"])

    r = sub.add_parser("run", help="에이전트 루프 실행")
    common(r)
    r.add_argument("--provider", help="vendor:model 형식 (예: openrouter:google/gemini-3.1-flash-lite, pi:)")
    r.add_argument("--decider", help="local | openai:gpt-6-luna | structured:<provider> | jev")
    r.add_argument("--text", help="작업 지시 텍스트")
    r.add_argument("--voice", action="store_true", help="마이크 입력 듣기")
    r.add_argument("--voice-file", help="마이크 대신 사용할 16비트 WAV 파일")
    r.add_argument("--stt", help="음성 인식(STT) 지정 (예: openai:gpt-4o-mini-transcribe)")
    mode = r.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True, help="명령을 출력만 하고 실제 입력하지 않음(기본값)")
    mode.add_argument("--live", action="store_true", help="실제 마우스·키보드 입력 실행")
    r.add_argument("--yes-live", action="store_true", help="라이브 모드 대화형 확인 생략")
    r.add_argument("--max-turns", type=int)
    r.add_argument("--fps", type=float)
    r.add_argument("--runs-dir")
    r.add_argument("--no-tap", action="store_true", help="입력 모니터 비활성화 (Windows는 드라이런 전용)")
    r.add_argument("--no-confirm", action="store_true",
                   help="전송·삭제·결제·자격 증명 입력 전 확인 묻지 않기")
    r.add_argument("--quiet", action="store_true", help="매핑된 OS 이벤트 숨기기")
    r.set_defaults(func=cmd_run)

    d = sub.add_parser("doctor", help="권한, API 키, 제공자 및 Pi CLI 상태 진단")
    common(d)
    d.add_argument("--ping", action="store_true", help="키가 설정된 제공자마다 짧은 요청으로 응답 확인")
    d.add_argument("--ping-spec", action="append", help="핑을 보낼 제공자 지정(반복 가능)")
    d.set_defaults(func=cmd_doctor)

    rp = sub.add_parser("replay", help="기록된 실행(JSONL)과 타이밍 표 출력")
    rp.add_argument("run", nargs="?", default="runs", help="실행 로그 파일 또는 runs/ 디렉터리(최신)")
    rp.set_defaults(func=cmd_replay)

    b = sub.add_parser("bench", help="캡처·제공자 지연 측정 또는 Live 모드 대 플래너 비교(bench live)")
    common(b)
    b.add_argument("target", nargs="?", default="capture", choices=["capture", "live"])
    b.add_argument("-n", type=int, default=10)
    b.add_argument("--provider", help="함께 핑을 측정할 제공자")
    b.add_argument("--provider-n", type=int, default=3)
    lb = b.add_argument_group("bench live (FixtureApp, 백그라운드 모드, 스크립트 WAV 요청)")
    lb.add_argument("--runs", type=int, default=10)
    lb.add_argument("--modes", default="live,planner", help="쉼표로 구분된 목록: live, planner")
    lb.add_argument("--live-provider", default="gemini-live:gemini-4-live")
    lb.add_argument("--planner", default="gemini-computer-use:gemini-3.5-flash-lite", help="플래너 루프용 제공자")
    lb.add_argument("--decider", help="안전 게이트 및 확인용 판단기(기본값: 설정 파일)")
    lb.add_argument("--stt", help="플래너 경로용 음성 인식(STT)")
    lb.add_argument("--freefall", help="네이티브 클라이언트 경로 (기본값: app/build/freefall-client)")
    lb.add_argument("--fixture", help="FixtureApp.app 경로 (기본값: app/build/FixtureApp.app)")
    lb.add_argument("--wav", help="요청 WAV(16비트 모노); 기본값: `say`로 생성")
    lb.add_argument("--timeout", type=float, default=40.0, help="실행당 제한 시간(초)")
    lb.add_argument("--pause", type=float, default=2.0, help="실행 간 대기 시간(초)")
    lb.add_argument("--out-dir", help="로그 및 results.json 경로(기본값: 임시 디렉터리)")
    lb.add_argument("--json", help="results.json을 추가로 복사할 경로")
    b.set_defaults(func=cmd_bench)
    serve = sub.add_parser("serve", help="v1 앱 세션용 브레인 서버 실행")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    for key in ("provider", "decider", "stt", "config"):
        serve.add_argument("--" + key)
    serve.add_argument("--runs-dir", help="앱 세션별 JSONL 타이밍 로그 저장 경로(로컬 전용)")
    serve.add_argument("--pointer", help="`point` 명령용 포인터 레인: dexter 또는 dexter:ws://host:port/ws")
    serve.set_defaults(func=cmd_serve)
    mcp = sub.add_parser("mcp", help="로컬 브레인 도구를 stdio 또는 HTTP MCP로 노출")
    mcp.add_argument("--http", metavar="127.0.0.1:8766")
    mcp.set_defaults(func=cmd_mcp)
    return p


def serve_notes(cfg: Config) -> list[str]:
    """Adjust cfg for an unattended brain and say what changed, in plain words."""
    notes = []
    if not _vendor_has_key(cfg, cfg.decider):
        notes.append(f"safety checker {cfg.decider} has no key, using the offline 'local' checker")
        cfg.decider = "local"
    from_app = os.environ.get(APP_KEYS_ENV)
    key_vendor = _key_vendor(cfg.provider)
    if not _vendor_has_key(cfg, cfg.provider):
        env = KEY_ENV_FOR.get(key_vendor or "", f"a {key_vendor} key")
        if from_app is not None:
            notes.append(f"model {cfg.provider} needs {env}, which is not saved in Freefall.app: tasks will fail "
                         "until you paste it in Settings > Models or pick another model")
        else:
            notes.append(f"model {cfg.provider} needs {env}, which is not set: tasks will fail until you export "
                         f"{env}=... before starting this brain, or pick another model. Keys saved in "
                         "Freefall.app reach only the brain the app starts")
    elif key_vendor is not None:
        src = cfg.api_key_source(key_vendor)
        supplied = set(filter(None, (from_app or "").split(",")))
        where = "from Freefall.app (Keychain)" if src in supplied else "from this environment"
        notes.append(f"model {cfg.provider} uses {src}, {where}")
    return notes


def exit_with_app(stdin=None) -> None:
    """Freefall.app keeps our stdin open; when the app goes away (even a crash
    or force quit) stdin closes and the brain it started exits with it, so a
    stale brain with old keys never outlives the app."""
    import signal
    import threading

    stream = stdin or sys.stdin.buffer

    def watch():
        try:
            while stream.read(4096):
                pass
        except (OSError, ValueError):
            pass
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=watch, name="exit-with-app", daemon=True).start()


def cmd_serve(args):
    from .server import serve

    cfg = _config_from_args(args)
    if getattr(args, "runs_dir", None):
        cfg.log_sessions = True
    for note in serve_notes(cfg):
        print(f"note: {note}", flush=True)
    if os.environ.get("FREEFALL_EXIT_WITH_APP") == "1":
        exit_with_app()
    if cfg.pointer and cfg.pointer.strip().lower() not in ("off", "none"):
        from .point import PointerError, pointer_url

        try:
            print(f"포인터 레인: {cfg.pointer} ({pointer_url(cfg.pointer, cfg)}) "
                  "(대상 앱이 있는 클라이언트에서만 사용)", flush=True)
        except PointerError as exc:
            print(f"오류: {exc}", file=sys.stderr)
            return 2
    print(f"brain listening on ws://{args.host}:{args.port}/v1/session "
          f"(브레인 대기 중, provider={cfg.provider} decider={cfg.decider})", flush=True)
    try:
        asyncio.run(serve(args.host, args.port, cfg))
    except OSError as exc:
        # 48 on macOS, 98 on Linux; Windows sockets report WSAEADDRINUSE (10048).
        if exc.errno in (errno.EADDRINUSE, getattr(errno, "WSAEADDRINUSE", None)):
            check = f"netstat -ano | findstr :{args.port}" if sys.platform == "win32" else f"lsof -i :{args.port}"
            print(f"오류: port {args.port} is already in use — 포트 {args.port}이(가) 이미 사용 중입니다. "
                  f"다른 브레인이 실행 중일 수 있습니다 (확인: {check}) 또는 --port를 지정하세요.", file=sys.stderr)
            return 2
        raise
    except KeyboardInterrupt:
        return 0


def cmd_mcp(args):
    from .mcp import run
    run(args.http)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
