"""`pi:` provider: the user's own Pi CLI in RPC mode (`pi --mode rpc`).

Never runs the real Pi CLI or a model. Uses tests/pi_stub.py for subprocess
integration tests and an in-memory transport for targeted protocol edge cases.
"""
import asyncio
import json
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import freefall.config as config_mod
from freefall.config import Config
from freefall.providers import get_provider, pi
from freefall.providers.base import Message, ProviderError
from freefall.types import Frame

STUB = Path(__file__).with_name("pi_stub.py")
MSGS = [Message("system", "SYSTEM PROMPT"), Message("user", "Task: open a new tab")]
FRAME = Frame(b"\xff\xd8jpeg", 64, 40, 0.0)


@pytest.fixture
def stub_pi(tmp_path):
    """A `pi` executable wrapper around tests/pi_stub.py with JSON-file settings."""
    exe = tmp_path / "bin" / "pi"
    exe.parent.mkdir()
    settings = tmp_path / "pi-settings.json"
    log = tmp_path / "pi.jsonl"
    flag = tmp_path / "new-session-failed"
    exe.write_text(
        f"#!{sys.executable}\nimport json, os, runpy\n"
        f"os.environ.update(json.load(open({str(settings)!r}, encoding='utf-8')))\n"
        f"runpy.run_path({str(STUB)!r}, run_name='__main__')\n",
        encoding="utf-8",
    )
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)

    def mode(value):
        pi._FLAGS_CACHE.clear()
        settings.write_text(
            json.dumps({"PI_STUB_LOG": str(log), "PI_STUB_MODE": value, "PI_STUB_FLAG_FILE": str(flag)}),
            encoding="utf-8",
        )

    mode("stream")

    def entries():
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").split("\n") if line]

    return SimpleNamespace(exe=str(exe), log=log, entries=entries, home=tmp_path, mode=mode, flag=flag)


def make_exe(path: Path, mode=0o755) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    path.chmod(mode)
    return path


def provider_for(stub_pi, spec="pi:", **kw):
    cfg = Config(provider=spec, pi_bin=stub_pi.exe, data_dir=str(stub_pi.home / "data"))
    p = get_provider(spec, cfg)
    for k, v in kw.items():
        setattr(p, k, v)
    return p


def collect(provider, messages=MSGS, images=(FRAME,)):
    async def go():
        try:
            return "".join([chunk async for chunk in provider.stream(messages, images=images)])
        finally:
            await pi.close_all()

    return asyncio.run(go())


# ------------------------------------------------------------------ discovery & env
def test_find_pi_usual_dirs_path_and_explicit(tmp_path):
    home = tmp_path / "home"
    nobody = tmp_path / "nobody"
    installed = make_exe(home / ".local/bin/pi")
    shadow = make_exe(tmp_path / "early/pi")

    # Usual install dirs win over PATH.
    assert pi.find_pi(None, env={"PATH": str(shadow.parent)}, home=home) == str(installed)
    assert pi.find_pi(None, env={"PATH": str(shadow.parent)}, home=nobody) == str(shadow)
    assert pi.find_pi(None, env={"PATH": "/usr/bin"}, home=nobody) is None

    # Explicit absolute path wins (config or env); invalid explicit returns None without fallback.
    assert pi.find_pi(SimpleNamespace(pi_bin=str(shadow)), env={"PATH": str(installed.parent)}, home=home) == str(shadow)
    assert pi.find_pi(None, env={"FREEFALL_PI_BIN": str(shadow)}, home=home) == str(shadow)
    assert pi.find_pi(SimpleNamespace(pi_bin=str(tmp_path / "missing")), env={"PATH": str(installed.parent)}, home=home) is None


def test_find_pi_rejects_relative_empty_cwd_and_untrusted(tmp_path, monkeypatch):
    work = tmp_path / "work"
    make_exe(work / "pi")
    monkeypatch.chdir(work)
    nobody = tmp_path / "nobody"
    for bad_path in [".", "", ":", "./", "work", str(work), f"::{work}:"]:
        assert pi.find_pi(None, env={"PATH": bad_path}, home=nobody) is None, bad_path
    assert pi.find_pi(SimpleNamespace(pi_bin="pi"), env={}, home=nobody) is None
    assert pi.find_pi(SimpleNamespace(pi_bin="./pi"), env={}, home=nobody) is None
    assert pi.find_pi(None, env={"FREEFALL_PI_BIN": "pi"}, home=nobody) is None

    bad_file = make_exe(tmp_path / "badfile/pi", 0o757)
    bad_dir = make_exe(tmp_path / "baddir/pi")
    bad_dir.parent.chmod(0o777)
    try:
        assert pi.find_pi(SimpleNamespace(pi_bin=str(bad_file)), env={}, home=nobody) is None
        assert pi.find_pi(None, env={"PATH": str(bad_dir.parent)}, home=nobody) is None
        assert pi.find_pi(SimpleNamespace(pi_bin=str(bad_dir)), env={}, home=nobody) is None
    finally:
        bad_dir.parent.chmod(0o755)


def test_cwd_config_cannot_set_pi_bin(tmp_path, monkeypatch, capsys):
    planted = make_exe(tmp_path / "repo/tools/pi")
    monkeypatch.setattr(config_mod, "CONFIG_PATHS", [tmp_path / "none.toml", config_mod.CWD_CONFIG])
    monkeypatch.chdir(tmp_path / "repo")
    (tmp_path / "repo/freefall.toml").write_text(
        f'pi_bin = "{planted}"\npi_thinking = "high"\n',
        encoding="utf-8",
    )
    cfg = config_mod.load_config()
    assert cfg.pi_bin == "" and cfg.pi_thinking == "high"
    assert "pi_bin" in capsys.readouterr().err
    assert config_mod.load_config(tmp_path / "repo/freefall.toml").pi_bin == str(planted)


def test_child_env_strips_freefall_and_app_keys_keeps_user_api_vars(tmp_path):
    good_dir = tmp_path / "good"
    exe = make_exe(good_dir / "pi")
    env = {
        "HOME": "/home/u",
        "USER": "u",
        "LOGNAME": "u",
        "SHELL": "/bin/zsh",
        "TMPDIR": "/tmp",
        "LANG": "ko_KR.UTF-8",
        "TERM": "xterm-256color",
        "LC_ALL": "ko_KR.UTF-8",
        "__CF_USER_TEXT_ENCODING": "0x1F5:0:0",
        "HTTPS_PROXY": "http://127.0.0.1:8080",
        "SSL_CERT_FILE": "/etc/ssl/cert.pem",
        "PI_CODING_AGENT_DIR": "/home/u/.pi/agent",
        "FREEFALL_PI_BIN": str(exe),
        "FREEFALL_MCP_TOKEN": "ff-secret",
        "FREEFALL_APP_KEYS": "OPENAI_API_KEY, OPENROUTER_API_KEY",
        "OPENAI_API_KEY": "sk-app-key",
        "OPENROUTER_API_KEY": "sk-or-app-key",
        "ANTHROPIC_API_KEY": "sk-ant-user-key",
        "GEMINI_API_KEY": "gem-user-key",
        "CUSTOM_PROVIDER_API_KEY": "custom-key",
        "NODE_OPTIONS": "--require /tmp/evil.js",
        "PATH": f".:relative:{good_dir}:/usr/bin",
    }
    out = pi.child_env(str(exe), env=env, home=tmp_path / "home")
    assert out["HOME"] == "/home/u"
    assert out["PI_CODING_AGENT_DIR"] == "/home/u/.pi/agent"
    assert out["LANG"] == "ko_KR.UTF-8"
    assert out["LC_ALL"] == "ko_KR.UTF-8"
    assert out["__CF_USER_TEXT_ENCODING"] == "0x1F5:0:0"
    assert out["HTTPS_PROXY"] == "http://127.0.0.1:8080"
    assert out["SSL_CERT_FILE"] == "/etc/ssl/cert.pem"
    assert out["ANTHROPIC_API_KEY"] == "sk-ant-user-key"
    assert out["GEMINI_API_KEY"] == "gem-user-key"
    assert out["CUSTOM_PROVIDER_API_KEY"] == "custom-key"
    for stripped in ("FREEFALL_PI_BIN", "FREEFALL_MCP_TOKEN", "FREEFALL_APP_KEYS", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "NODE_OPTIONS"):
        assert stripped not in out
    parts = out["PATH"].split(os.pathsep)
    assert str(good_dir) in parts
    assert all(os.path.isabs(p) for p in parts)


# ------------------------------------------------------------------ model spec & argv
@pytest.mark.parametrize("spec,expected", [
    ("", ("", "")),
    ("default", ("", "")),
    ("model-id", ("", "model-id")),
    ("anthropic/claude-sonnet-4-5", ("anthropic", "claude-sonnet-4-5")),
    ("openrouter/anthropic/claude-sonnet-4", ("openrouter", "anthropic/claude-sonnet-4")),
])
def test_parse_model_spec(spec, expected):
    assert pi.parse_model_spec(spec) == expected


def test_supported_flags_and_launch_argv(stub_pi):
    calls = 0

    def fake_run(argv):
        nonlocal calls
        calls += 1
        return SimpleNamespace(returncode=0, stdout="--no-tools\n--no-extensions\n--no-mcp\n", stderr="")

    flags = pi.supported_flags("/fake/pi", run=fake_run)
    assert flags == {"--no-tools", "--no-extensions", "--no-mcp"}
    argv = pi.launch_argv(
        "/fake/pi",
        provider="anthropic",
        model="claude-sonnet-4-5",
        thinking="medium",
        system_prompt="SYS",
        run=fake_run,
    )
    assert argv == [
        "/fake/pi", "--mode", "rpc", "--no-session", "--no-tools",
        "--no-extensions", "--no-mcp",
        "--provider", "anthropic", "--model", "claude-sonnet-4-5",
        "--thinking", "medium", "--system-prompt", "SYS",
    ]
    assert calls == 2

    # Invalid thinking value is omitted.
    argv_no_think = pi.launch_argv("/fake/pi", thinking="bogus", run=fake_run)
    assert "--thinking" not in argv_no_think

    # Fail closed when --no-tools is absent.
    stub_pi.mode("no-no-tools")
    with pytest.raises(ProviderError, match="--no-tools"):
        pi.launch_argv(stub_pi.exe)

    # Full help adds all lockdown flags.
    stub_pi.mode("stream")
    full = pi.launch_argv(stub_pi.exe)
    for flag in pi.LOCKDOWN_FLAGS:
        assert flag in full


def test_registry_get_provider():
    p_default = get_provider("pi:", Config(pi_bin="/nonexistent/pi"))
    assert p_default.name == "pi:default" and p_default.pi_bin is None and p_default.coordinate_space == "pixels"
    p_model = get_provider("pi:anthropic/claude-sonnet-4-5", Config(pi_bin="/nonexistent/pi"))
    assert p_model.name == "pi:anthropic/claude-sonnet-4-5"
    assert (p_model.pi_provider, p_model.pi_model) == ("anthropic", "claude-sonnet-4-5")
    with pytest.raises(ProviderError, match="Pi CLI"):
        collect(p_default)


# ------------------------------------------------------------------ pi_status
def test_pi_status_states(stub_pi):
    assert pi.pi_status(stub_pi.exe) == ("ready", "anthropic/claude-sonnet-4-5")
    stub_pi.mode("no-model")
    assert pi.pi_status(stub_pi.exe) == ("no-model", None)
    stub_pi.mode("probe-fail")
    assert pi.pi_status(stub_pi.exe) == ("installed", "1.2.3")
    stub_pi.mode("no-no-tools")
    assert pi.pi_status(stub_pi.exe) == ("installed", "1.2.3")
    stub_pi.mode("version-fail")
    assert pi.pi_status(stub_pi.exe) == ("unknown", None)


# ------------------------------------------------------------------ subprocess streaming
def test_stream_round_trip_images_and_usage(stub_pi):
    p = provider_for(stub_pi, "pi:anthropic/claude-sonnet-4-5")
    result = collect(p)
    assert result == 'press cmd+t\ndone "ok"\n'
    assert (p.timing.input_tokens, p.timing.output_tokens) == (321, 45)
    assert p.timing.headers_at is not None and p.timing.first_token_at is not None and p.timing.done_at is not None

    entries = stub_pi.entries()
    rpc_start = next(e for e in entries if "--mode" in e.get("argv", []))
    argv = rpc_start["argv"]
    assert "--no-session" in argv and "--no-tools" in argv
    assert "--provider" in argv and "anthropic" in argv
    assert "--model" in argv and "claude-sonnet-4-5" in argv
    assert "--system-prompt" in argv and "SYSTEM PROMPT" in argv
    assert Path(rpc_start["cwd"]) == (stub_pi.home / "data" / "pi-workdir").resolve()
    assert oct(Path(rpc_start["cwd"]).stat().st_mode & 0o777) == "0o700"

    prompt = next(e["in"] for e in entries if e.get("in", {}).get("type") == "prompt")
    assert prompt["message"] == "Task: open a new tab"
    assert prompt["images"] == [{"type": "image", "data": FRAME.b64(), "mimeType": "image/jpeg"}]


def test_stream_does_not_split_on_u2028_or_u2029(stub_pi):
    stub_pi.mode("u2028")
    assert collect(provider_for(stub_pi)) == "a\u2028b\u2029c\n"


def test_legacy_agent_end_without_agent_settled(stub_pi):
    stub_pi.mode("legacy")
    p = provider_for(stub_pi, settled_grace_s=0.05)
    assert collect(p) == 'press cmd+t\ndone "ok"\n'


def test_handled_disposition_and_prompt_error(stub_pi):
    stub_pi.mode("handled")
    assert collect(provider_for(stub_pi)) == ""

    stub_pi.mode("prompt-error")
    with pytest.raises(ProviderError, match="bad prompt"):
        collect(provider_for(stub_pi))


def test_client_reuse_sends_new_session_and_recycles_on_failure(stub_pi):
    p = provider_for(stub_pi)

    async def go_reuse():
        try:
            a = "".join([c async for c in p.stream(MSGS)])
            b = "".join([c async for c in p.stream(MSGS)])
            return a, b
        finally:
            await pi.close_all()

    asyncio.run(go_reuse())
    rpc_starts = [e for e in stub_pi.entries() if "--mode" in e.get("argv", [])]
    new_sessions = [e for e in stub_pi.entries() if e.get("in", {}).get("type") == "new_session"]
    assert len(rpc_starts) == 1
    assert len(new_sessions) == 1

    # Now verify recycle when new_session fails.
    stub_pi.log.unlink()
    if stub_pi.flag.exists():
        stub_pi.flag.unlink()
    stub_pi.mode("new-session-fail-once")
    asyncio.run(go_reuse())
    rpc_starts = [e for e in stub_pi.entries() if "--mode" in e.get("argv", [])]
    new_sessions = [e for e in stub_pi.entries() if e.get("in", {}).get("type") == "new_session"]
    assert len(rpc_starts) == 2
    assert len(new_sessions) == 1


@pytest.mark.parametrize("mode", ["toolcall-start", "toolcall-end", "tool-exec-start", "update-toolcall"])
def test_tool_calls_fail_closed_and_abort(stub_pi, mode):
    stub_pi.mode(mode)
    with pytest.raises(ProviderError, match="도구 호출"):
        collect(provider_for(stub_pi))
    assert any(e.get("in", {}).get("type") == "abort" for e in stub_pi.entries())


def test_fallback_text_ignores_user_message_end(stub_pi):
    stub_pi.mode("fallback-text")
    p = provider_for(stub_pi)
    assert collect(p) == 'wait 1\ndone "fallback"\n'
    assert (p.timing.input_tokens, p.timing.output_tokens) == (55, 12)


@pytest.mark.parametrize("mode,match", [
    ("msg-error", "quota exceeded"),
    ("msg-aborted", "aborted"),
    ("retry-fail", "rate limited"),
])
def test_error_aborted_and_retry_failure(stub_pi, mode, match):
    stub_pi.mode(mode)
    with pytest.raises(ProviderError, match=match):
        collect(provider_for(stub_pi))


def test_extension_ui_request_cancelled(stub_pi):
    stub_pi.mode("ui-dialog")
    assert collect(provider_for(stub_pi)) == "after-ui\n"
    replies = [e["ui_reply"] for e in stub_pi.entries() if "ui_reply" in e]
    assert replies == [{"type": "extension_ui_response", "id": "ui-1", "cancelled": True}]


def test_timeout_and_cancellation_send_abort(stub_pi):
    stub_pi.mode("hang")
    p = provider_for(stub_pi, turn_timeout_s=0.4)
    with pytest.raises(ProviderError, match="초과"):
        collect(p)
    assert any(e.get("in", {}).get("type") == "abort" for e in stub_pi.entries())

    stub_pi.log.unlink()
    stub_pi.mode("hang")
    p2 = provider_for(stub_pi, turn_timeout_s=10.0)

    async def cancel_turn():
        gen = p2.stream(MSGS)
        task = asyncio.create_task(gen.__anext__())
        await asyncio.sleep(0.15)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0.15)
        await pi.close_all()

    asyncio.run(cancel_turn())
    assert any(e.get("in", {}).get("type") == "abort" for e in stub_pi.entries())


def test_subprocess_env_strips_freefall_and_app_keys_keeps_user_vars(stub_pi, monkeypatch):
    monkeypatch.setenv("FREEFALL_SECRET", "hidden")
    monkeypatch.setenv("FREEFALL_APP_KEYS", "OPENAI_API_KEY")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-app-only")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-user")
    monkeypatch.setenv("PI_CODING_AGENT_DIR", "/tmp/custom-pi")
    monkeypatch.setenv("PATH", f".:{stub_pi.home}/bin:/usr/bin")

    collect(provider_for(stub_pi))
    runs = [e for e in stub_pi.entries() if "argv" in e]
    assert runs
    for entry in runs:
        env_names = set(entry["env"])
        assert "FREEFALL_SECRET" not in env_names
        assert "FREEFALL_APP_KEYS" not in env_names
        assert "OPENAI_API_KEY" not in env_names
        assert "ANTHROPIC_API_KEY" in env_names
        assert "PI_CODING_AGENT_DIR" in env_names
        assert all(os.path.isabs(p) for p in entry["path"].split(os.pathsep))


def test_build_input_and_flags_cache(stub_pi):
    instructions, text, imgs = pi.build_input(
        [
            Message("system", "SYS1"),
            Message("system", "SYS2"),
            Message("user", "u1"),
            Message("assistant", "a1"),
            Message("user", "u2"),
        ],
        [FRAME],
    )
    assert instructions == "SYS1\n\nSYS2"
    assert text == "[user]\nu1\n\n[assistant]\na1\n\n[user]\nu2"
    assert imgs == [{"type": "image", "data": FRAME.b64(), "mimeType": "image/jpeg"}]

    _, default_text, _ = pi.build_input([Message("system", "SYS")], [])
    assert default_text == "Look at the screen and choose the next commands."

    pi._FLAGS_CACHE.clear()
    first = pi.supported_flags(stub_pi.exe)
    second = pi.supported_flags(stub_pi.exe)
    assert first == second and "--no-tools" in first
    assert len([e for e in stub_pi.entries() if e.get("argv") == ["--help"]]) == 1

    # Custom 1-arg run callable works cleanly in pi_status.
    def fake_run(argv):
        if argv[1:] == ["--version"]:
            return SimpleNamespace(returncode=0, stdout="1.0.0\n", stderr="")
        if argv[1:] == ["--help"]:
            return SimpleNamespace(returncode=0, stdout="--no-tools\n", stderr="")
        return None

    assert pi.pi_status("/fake/pi", run=fake_run) == ("installed", "1.0.0")

