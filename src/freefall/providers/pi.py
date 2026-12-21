"""Pi CLI provider: plans through the user's own Pi coding agent (`pi --mode rpc`).

`pi:` runs the Pi CLI the user already installed and configured (`/login` or
shell API keys) in RPC mode over stdio (strict LF-delimited JSONL).

Security posture:
- Finds `pi` only in trusted install folders, then absolute PATH folders
  (never empty, relative, or current-folder entries), or via explicit absolute
  `pi_bin` / `FREEFALL_PI_BIN`. The binary and its folder (and symlink target)
  must pass `chatgpt.trusted_executable`.
- Never reads, copies, or prints Pi credential files (e.g. `~/.pi/agent/auth.json`).
  Status checks call `pi --version` and a locked-down one-shot `get_state` RPC.
- Child environment strips every `FREEFALL_*` variable and every variable named
  in `FREEFALL_APP_KEYS` (so Freefall.app Keychain keys never leak into `pi`),
  keeps safe runtime variables (`HOME`, `PI_CODING_AGENT_DIR`, proxy/SSL, `LC_*`,
  etc.) and non-Freefall user API env vars, and sets `PATH` to trusted folders only.
- Fails closed if `--no-tools` is not supported by `pi --help`, adds all supported
  `--no-*` lockdown flags, uses `--no-session`, and runs in a private empty
  workdir (`0o700`).
- Fails closed if Pi emits any tool call event (`toolcall_start`, `toolcall_end`,
  `tool_execution_start`, or `assistantMessageEvent.type` `toolcall_start` /
  `toolcall_end`), sending `abort` and raising `ProviderError`.
"""
from __future__ import annotations

import asyncio
import atexit
import inspect
import json
import os
import re
import subprocess
from collections import deque
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Mapping, Sequence

from .base import Frame, Message, ProviderError, StreamTiming, ToolSpec
from .chatgpt import _SYSTEM_PATH, _candidate_dirs, _path_dirs, _safe_owner, trusted_executable

INSTALL_HINT = (
    "신뢰할 수 있는 Pi CLI를 찾지 못했습니다. `npm install -g @earendil-works/pi-coding-agent` "
    "또는 pi.dev에서 직접 설치하거나, `pi_bin` / `FREEFALL_PI_BIN`에 절대 경로를 설정하세요."
)
SETUP_HINT = "터미널에서 `pi`를 실행해 `/login`으로 로그인하거나 기본 모델을 설정하세요."

LOCKDOWN_FLAGS = (
    "--no-extensions",
    "--no-mcp",
    "--no-skills",
    "--no-prompt-templates",
    "--no-themes",
    "--no-context-files",
    "--no-approve",
)
THINKING_LEVELS = frozenset({"off", "minimal", "low", "medium", "high", "xhigh", "max"})
DIALOG_METHODS = frozenset({"select", "confirm", "input", "editor"})
_FLAG_RE = re.compile(r"(?<![A-Za-z0-9-])(--[a-z][a-z0-9-]*)")

_ENV_KEEP = frozenset({
    "HOME",
    "USER",
    "LOGNAME",
    "SHELL",
    "TMPDIR",
    "LANG",
    "TERM",
    "PI_CODING_AGENT_DIR",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "NODE_EXTRA_CA_CERTS",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
    "ALL_PROXY",
    "https_proxy",
    "http_proxy",
    "no_proxy",
    "all_proxy",
    "__CF_USER_TEXT_ENCODING",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_CACHE_HOME",
    "COLORTERM",
    "NO_COLOR",
    "APPDATA",
    "LOCALAPPDATA",
    "USERPROFILE",
    "SystemRoot",
    "COMSPEC",
})

_USER_API_PREFIXES = (
    "PI_",
    "ANTHROPIC_",
    "OPENAI_",
    "GEMINI_",
    "GOOGLE_",
    "OPENROUTER_",
    "CLAUDE_",
    "MISTRAL_",
    "GROQ_",
    "XAI_",
    "CEREBRAS_",
    "DEEPSEEK_",
    "FIREWORKS_",
    "TOGETHER_",
    "VERCEL_",
    "AI_GATEWAY_",
    "COPILOT_",
    "AWS_",
    "AZURE_",
    "OLLAMA_",
)
_USER_API_SUFFIXES = ("_API_KEY", "_API_TOKEN")
_USER_API_NAMES = frozenset({
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "HF_TOKEN",
    "CLOUDFLARE_API_TOKEN",
    "CLOUDFLARE_ACCOUNT_ID",
})

_FLAGS_CACHE: dict[tuple[str, int | None, int | None], set[str]] = {}


def find_pi(config: Any = None, env: Mapping[str, str] | None = None, home: Path | None = None) -> str | None:
    """Absolute path to a trusted Pi CLI binary, or None. Never installs."""
    env_map = os.environ if env is None else env
    explicit = (getattr(config, "pi_bin", "") or env_map.get("FREEFALL_PI_BIN") or "").strip()
    if explicit:
        p = os.path.expanduser(explicit)
        return trusted_executable(p) if os.path.isabs(p) else None
    seen: set[str] = set()
    for folder in [*_candidate_dirs(home or Path.home()), *_path_dirs(dict(env_map))]:
        if folder in seen or not _safe_owner(Path(folder)):
            continue
        seen.add(folder)
        found = trusted_executable(os.path.join(folder, "pi"))
        if found:
            return found
    return None


def _keep_env_var(name: str, app_keys: set[str]) -> bool:
    if name == "PATH" or name.startswith("FREEFALL_") or name in app_keys:
        return False
    if name in _ENV_KEEP or name.startswith("LC_"):
        return True
    return (
        name.startswith(_USER_API_PREFIXES)
        or name.endswith(_USER_API_SUFFIXES)
        or name in _USER_API_NAMES
    )


def child_env(pi_bin: str, env: Mapping[str, str] | None = None, home: Path | None = None) -> dict[str, str]:
    """Build a safe environment for Pi with trusted PATH folders only.

    Strips all `FREEFALL_*` vars and every var listed in `FREEFALL_APP_KEYS`
    (Freefall.app Keychain keys) while keeping runtime vars, `PI_CODING_AGENT_DIR`,
    and non-Freefall user API env vars.
    """
    env_map = os.environ if env is None else env
    app_keys = {k.strip() for k in env_map.get("FREEFALL_APP_KEYS", "").split(",") if k.strip()}
    out = {k: v for k, v in env_map.items() if _keep_env_var(k, app_keys)}
    folders: list[str] = []
    if pi_bin:
        folders.append(os.path.dirname(pi_bin))
        folders.append(os.path.dirname(os.path.realpath(pi_bin)))
    folders.extend(_candidate_dirs(home or Path.home()))
    folders.extend(_SYSTEM_PATH)
    path: list[str] = []
    for folder in folders:
        if folder and folder not in path and os.path.isdir(folder) and _safe_owner(Path(folder)):
            path.append(folder)
    out["PATH"] = os.pathsep.join(path)
    return out


def parse_model_spec(model: str) -> tuple[str, str]:
    """Parse `pi:<model>` suffix into `(provider, model_id)`."""
    spec = (model or "").strip()
    if not spec or spec == "default":
        return "", ""
    if "/" in spec:
        provider, model_id = spec.split("/", 1)
        return provider.strip(), model_id.strip()
    return "", spec


def _run(argv: list[str], timeout: float = 15, input_text: str | None = None) -> subprocess.CompletedProcess | None:
    """Run a Pi CLI command with safe env and home folder as cwd."""
    try:
        return subprocess.run(
            argv,
            input=input_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=None if input_text is not None else subprocess.DEVNULL,
            env=child_env(argv[0]),
            cwd=str(Path.home()),
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _call_run(
    run: Callable[..., Any],
    argv: list[str],
    *,
    timeout: float = 15,
    input_text: str | None = None,
) -> Any:
    if run is _run:
        return _run(argv, timeout=timeout, input_text=input_text)
    try:
        params = inspect.signature(run).parameters
    except (TypeError, ValueError):
        return run(argv)
    kwargs: dict[str, Any] = {}
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if "timeout" in params or has_var_kw:
        kwargs["timeout"] = timeout
    if input_text is not None and ("input_text" in params or has_var_kw):
        kwargs["input_text"] = input_text
    elif input_text is not None and "input" in params:
        kwargs["input"] = input_text
    return run(argv, **kwargs)


def _stat_key(pi_bin: str) -> tuple[str, int | None, int | None]:
    try:
        st = os.stat(pi_bin)
        return (pi_bin, st.st_mtime_ns, st.st_size)
    except OSError:
        return (pi_bin, None, None)


def supported_flags(pi_bin: str, run: Callable[..., Any] = _run) -> set[str]:
    """Return long CLI flags advertised by `pi --help` (cached for default `run`)."""
    cache_key = _stat_key(pi_bin) if run is _run else None
    if cache_key is not None and cache_key in _FLAGS_CACHE:
        return set(_FLAGS_CACHE[cache_key])
    r = _call_run(run, [pi_bin, "--help"], timeout=10)
    if r is None or r.returncode != 0:
        return set()
    text = f"{r.stdout or ''}\n{r.stderr or ''}"
    flags = set(_FLAG_RE.findall(text))
    if cache_key is not None:
        _FLAGS_CACHE[cache_key] = set(flags)
    return flags


def launch_argv(
    pi_bin: str,
    *,
    provider: str = "",
    model: str = "",
    thinking: str = "low",
    system_prompt: str = "",
    run: Callable[..., Any] = _run,
) -> list[str]:
    """Build locked-down `pi --mode rpc` argv. Fails closed without `--no-tools`."""
    flags = supported_flags(pi_bin, run=run)
    if "--no-tools" not in flags:
        raise ProviderError(
            "이 Pi CLI는 `--no-tools`를 지원하지 않아 Freefall이 실행할 수 없습니다. "
            "Pi를 최신 버전으로 업데이트하세요."
        )
    argv = [pi_bin, "--mode", "rpc", "--no-session", "--no-tools"]
    for flag in LOCKDOWN_FLAGS:
        if flag in flags:
            argv.append(flag)
    if provider:
        argv.extend(["--provider", provider])
    if model:
        argv.extend(["--model", model])
    level = (thinking or "").strip().lower()
    if level in THINKING_LEVELS:
        argv.extend(["--thinking", level])
    if system_prompt:
        argv.extend(["--system-prompt", system_prompt])
    return argv


def pi_status(pi_bin: str, run: Callable[..., Any] = _run) -> tuple[str, str | None]:
    """Return `(status, detail)` without reading credential files or leaking secrets.

    Possible results:
    - `("ready", "provider/model")` (or `("ready", "model")` when provider omitted)
    - `("no-model", None)` when `get_state` succeeded with no active model
    - `("installed", version_str)` when `--version` succeeded but probe failed/timed out
    - `("unknown", None)` when `--version` failed
    """
    ver = _call_run(run, [pi_bin, "--version"], timeout=10)
    if ver is None or ver.returncode != 0:
        return ("unknown", None)
    raw_lines = (ver.stdout or "").split("\n")
    first_line = next((line.strip() for line in raw_lines if line.strip()), "")
    version_str = first_line[:64] or None

    flags = supported_flags(pi_bin, run=run)
    if "--no-tools" not in flags:
        return ("installed", version_str)

    probe_argv = [pi_bin, "--mode", "rpc", "--no-session", "--no-tools"]
    for flag in LOCKDOWN_FLAGS:
        if flag in flags:
            probe_argv.append(flag)
    probe = _call_run(
        run,
        probe_argv,
        timeout=5,
        input_text='{"id":"st","type":"get_state"}\n',
    )
    if probe is None or probe.returncode != 0 or not probe.stdout:
        return ("installed", version_str)

    for raw in probe.stdout.split("\n"):
        line = raw.rstrip("\r")
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict) or msg.get("type") != "response" or msg.get("id") != "st":
            continue
        if msg.get("success") is not True:
            return ("installed", version_str)
        data = msg.get("data")
        model = data.get("model") if isinstance(data, dict) else None
        if isinstance(model, dict):
            prov = str(model.get("provider") or "").strip()
            mid = str(model.get("id") or "").strip()
            if prov and mid:
                return ("ready", f"{prov}/{mid}")
            if mid:
                return ("ready", mid)
        return ("no-model", None)
    return ("installed", version_str)


# ---------------------------------------------------------------------- transport
class Transport:
    """One LF-delimited JSONL peer."""

    async def send(self, msg: dict[str, Any]) -> None:
        raise NotImplementedError

    async def recv(self) -> dict[str, Any] | None:
        raise NotImplementedError

    async def close(self) -> None:
        raise NotImplementedError

    def stderr_tail(self) -> str:
        return ""


_LIVE_PIDS: set[int] = set()


@atexit.register
def _kill_leftovers() -> None:
    for pid in list(_LIVE_PIDS):
        try:
            os.kill(pid, 15)
        except OSError:
            pass


class ProcessTransport(Transport):
    """Runs `pi --mode rpc` as a child process using strict LF-only JSONL stdio."""

    def __init__(self, argv: list[str], cwd: str | None = None, env: dict[str, str] | None = None):
        self.argv = argv
        self.cwd = cwd
        self.env = child_env(argv[0]) if env is None else env
        self.proc: asyncio.subprocess.Process | None = None
        self._err: deque[str] = deque(maxlen=20)
        self._err_task: asyncio.Task | None = None

    async def start(self) -> None:
        try:
            self.proc = await asyncio.create_subprocess_exec(
                *self.argv,
                cwd=self.cwd,
                env=self.env,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=32 * 1024 * 1024,
            )
        except OSError as exc:
            raise ProviderError(f"Pi CLI를 실행할 수 없습니다 ({exc.strerror or exc})") from exc
        _LIVE_PIDS.add(self.proc.pid)
        self._err_task = asyncio.create_task(self._drain_stderr())

    async def _drain_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        while line := await self.proc.stderr.readline():
            self._err.append(line.decode("utf-8", "replace").rstrip("\r\n"))

    def stderr_tail(self) -> str:
        return " | ".join(list(self._err)[-3:])[-400:]

    async def send(self, msg: dict[str, Any]) -> None:
        if not self.proc or not self.proc.stdin or self.proc.stdin.is_closing():
            raise ProviderError("Pi CLI가 실행 중이 아닙니다.")
        data = (json.dumps(msg, separators=(",", ":")) + "\n").encode("utf-8")
        self.proc.stdin.write(data)
        try:
            await self.proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError) as exc:
            raise ProviderError("Pi CLI가 표준 입력을 닫았습니다.") from exc

    async def recv(self) -> dict[str, Any] | None:
        assert self.proc and self.proc.stdout
        stdout = self.proc.stdout
        while True:
            try:
                # StreamReader.readline splits strictly on b"\n" (never U+2028/U+2029).
                line = await stdout.readline()
            except (ValueError, asyncio.LimitOverrunError):
                while True:
                    try:
                        chunk = await stdout.readuntil(b"\n")
                        if chunk.endswith(b"\n"):
                            break
                    except asyncio.IncompleteReadError:
                        return None
                    except asyncio.LimitOverrunError as exc:
                        await stdout.readexactly(exc.consumed)
                continue
            if not line:
                return None
            line = line.rstrip(b"\r\n")
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict):
                return msg

    async def close(self) -> None:
        p = self.proc
        if p is None:
            return
        if p.returncode is None:
            try:
                if p.stdin and not p.stdin.is_closing():
                    p.stdin.close()
                await asyncio.wait_for(p.wait(), 2)
            except (asyncio.TimeoutError, ProcessLookupError, OSError):
                try:
                    p.kill()
                    await p.wait()
                except ProcessLookupError:
                    pass
        _LIVE_PIDS.discard(p.pid)
        if self._err_task:
            self._err_task.cancel()


# --------------------------------------------------------------------- RPC client
class PiClient:
    """Async client for Pi RPC stdio (`pi --mode rpc`)."""

    def __init__(self, transport: Transport):
        self.t = transport
        self._next = 0
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._events: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self._reader: asyncio.Task | None = None
        self.closed = False
        self.needs_new_session = False
        self.loop = asyncio.get_running_loop()

    async def start(self) -> None:
        self._reader = asyncio.create_task(self._read_loop())

    async def _read_loop(self) -> None:
        try:
            while (msg := await self.t.recv()) is not None:
                mtype = msg.get("type")
                if mtype == "response" and "id" in msg:
                    fut = self._pending.pop(str(msg["id"]), None)
                    if fut and not fut.done():
                        fut.set_result(msg)
                elif mtype == "extension_ui_request":
                    if msg.get("method") in DIALOG_METHODS and "id" in msg:
                        try:
                            await self.t.send({
                                "type": "extension_ui_response",
                                "id": msg["id"],
                                "cancelled": True,
                            })
                        except ProviderError:
                            pass
                else:
                    self._events.put_nowait(msg)
        except ProviderError:
            pass
        finally:
            self.closed = True
            tail = self.t.stderr_tail()
            gone = ProviderError("Pi CLI가 종료되었습니다" + (f": {tail}" if tail else ""))
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(gone)
            self._pending.clear()
            self._events.put_nowait(None)

    def drain_events(self) -> None:
        while True:
            try:
                item = self._events.get_nowait()
            except asyncio.QueueEmpty:
                return
            if item is None:
                self._events.put_nowait(None)
                return

    async def next_event(self, timeout: float) -> dict[str, Any] | None:
        return await asyncio.wait_for(self._events.get(), timeout)

    async def request(self, cmd_type: str, payload: dict[str, Any] | None = None, timeout: float = 60.0) -> Any:
        if self.closed:
            raise ProviderError("Pi CLI가 실행 중이 아닙니다.")
        self._next += 1
        rid = f"ff-{self._next}"
        fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        body: dict[str, Any] = {"id": rid, "type": cmd_type}
        if payload:
            body.update(payload)
        try:
            await self.t.send(body)
        except BaseException:
            self._pending.pop(rid, None)
            raise
        try:
            msg = await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError as exc:
            self._pending.pop(rid, None)
            raise ProviderError(f"Pi CLI가 {timeout:g}초 안에 `{cmd_type}`에 응답하지 않았습니다.") from exc
        if msg.get("success") is not True:
            err = str(msg.get("error") or "error")[:200]
            raise ProviderError(f"Pi `{cmd_type}` 요청 실패: {err}")
        return msg.get("data")

    async def send_abort(self) -> None:
        if self.closed:
            return
        self._next += 1
        rid = f"ff-{self._next}"
        try:
            await self.t.send({"id": rid, "type": "abort"})
        except ProviderError:
            pass

    async def close(self) -> None:
        self.closed = True
        await self.t.close()
        if self._reader:
            self._reader.cancel()


_PoolKey = tuple[tuple[str, ...], str | None]
_CLIENTS: dict[_PoolKey, PiClient] = {}
_LOCKS: dict[_PoolKey, tuple[asyncio.AbstractEventLoop, asyncio.Lock]] = {}


async def shared_client(
    argv: list[str],
    workdir: str | None,
    transport_factory: Callable[[list[str], str | None], Transport] | None = None,
) -> PiClient:
    loop = asyncio.get_running_loop()
    key: _PoolKey = (tuple(argv), workdir)
    if key not in _LOCKS or _LOCKS[key][0] is not loop:
        _LOCKS[key] = (loop, asyncio.Lock())
    async with _LOCKS[key][1]:
        client = _CLIENTS.get(key)
        if client is not None and not client.closed and client.loop is loop:
            return client
        transport = transport_factory(argv, workdir) if transport_factory is not None else ProcessTransport(argv, workdir)
        if hasattr(transport, "start"):
            await transport.start()
        client = PiClient(transport)
        try:
            await client.start()
        except BaseException:
            await client.close()
            raise
        _CLIENTS[key] = client
        return client


async def _evict_client(key: _PoolKey, client: PiClient) -> None:
    if _CLIENTS.get(key) is client:
        _CLIENTS.pop(key, None)
    await client.close()


async def _abort_and_evict(key: _PoolKey, client: PiClient) -> None:
    try:
        await client.send_abort()
    finally:
        await _evict_client(key, client)


async def close_all() -> None:
    """Stop every warm Pi RPC process started by this process."""
    for key, client in list(_CLIENTS.items()):
        _CLIENTS.pop(key, None)
        await client.close()
    _LOCKS.clear()


# ----------------------------------------------------------------------- provider
def build_input(messages: Sequence[Message], images: Sequence[Frame]) -> tuple[str, str, list[dict[str, str]]]:
    """Return `(instructions, message_text, images)`. Images stay in memory as base64 JPEG."""
    instructions = "\n\n".join(m.content for m in messages if m.role == "system" and m.content)
    convo = [m for m in messages if m.role != "system" and m.content]
    if len(convo) == 1:
        text = convo[0].content
    else:
        text = "\n\n".join(f"[{m.role}]\n{m.content}" for m in convo)
    if not text:
        text = "Look at the screen and choose the next commands."
    imgs = [{"type": "image", "data": f.b64(), "mimeType": f.mime} for f in images]
    return instructions, text, imgs


def _extract_assistant_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            block["text"]
            for block in content
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str)
        ]
        return "".join(parts)
    return ""


def _has_tool_call_block(content: Any) -> bool:
    if not isinstance(content, list):
        return False
    return any(
        isinstance(block, dict) and block.get("type") in ("toolCall", "tool_use")
        for block in content
    )


class PiProvider:
    """Plans through the user's own Pi CLI (`pi --mode rpc`)."""

    supports_images = True
    supports_audio_in = False
    coordinate_space = "pixels"

    def __init__(
        self,
        model: str = "",
        *,
        pi_bin: str | None = None,
        workdir: str | None = None,
        thinking: str = "low",
        argv: list[str] | None = None,
        transport_factory: Callable[[list[str], str | None], Transport] | None = None,
        turn_timeout_s: float = 90.0,
        settled_grace_s: float = 0.05,
    ):
        self.pi_provider, self.pi_model = parse_model_spec(model)
        if self.pi_provider and self.pi_model:
            self.model = f"{self.pi_provider}/{self.pi_model}"
        else:
            self.model = self.pi_model
        self.name = f"pi:{self.model or 'default'}"
        self.pi_bin = pi_bin
        self.workdir = workdir
        self.thinking = (thinking or "").strip().lower()
        self._argv = argv
        self._factory = transport_factory
        self.turn_timeout_s = turn_timeout_s
        self.settled_grace_s = settled_grace_s
        self.timing = StreamTiming()

    def _launch(self, system_prompt: str) -> list[str]:
        if self._argv is not None:
            return self._argv
        if not self.pi_bin:
            raise ProviderError(INSTALL_HINT)
        return launch_argv(
            self.pi_bin,
            provider=self.pi_provider,
            model=self.pi_model,
            thinking=self.thinking,
            system_prompt=system_prompt,
        )

    def _update_usage(self, usage: Any) -> None:
        if not isinstance(usage, dict):
            return
        inp = usage.get("input")
        if inp is None:
            inp = usage.get("inputTokens", usage.get("input_tokens"))
        out = usage.get("output")
        if out is None:
            out = usage.get("outputTokens", usage.get("output_tokens"))
        if isinstance(inp, (int, float)) and not isinstance(inp, bool):
            self.timing.input_tokens = int(inp)
        if isinstance(out, (int, float)) and not isinstance(out, bool):
            self.timing.output_tokens = int(out)

    async def _prepare_client(self, argv: list[str]) -> tuple[_PoolKey, PiClient]:
        key: _PoolKey = (tuple(argv), self.workdir)
        if self.workdir:
            Path(self.workdir).mkdir(mode=0o700, parents=True, exist_ok=True)
        client = await shared_client(argv, self.workdir, self._factory)
        if client.needs_new_session:
            client.drain_events()
            ok = False
            try:
                res = await client.request("new_session", {}, timeout=15.0)
                ok = not (isinstance(res, dict) and res.get("cancelled") is True)
            except ProviderError:
                ok = False
            if not ok:
                await _evict_client(key, client)
                client = await shared_client(argv, self.workdir, self._factory)
        client.drain_events()
        return key, client

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        self.timing = StreamTiming()
        instructions, text, imgs = build_input(messages, images)
        argv = await asyncio.to_thread(self._launch, instructions) if self._argv is None else self._argv
        key, client = await self._prepare_client(argv)

        payload: dict[str, Any] = {"message": text}
        if imgs:
            payload["images"] = imgs

        finished = False
        prompt_sent = False
        interrupted = False
        emitted_text = False
        saw_agent_end = False
        grace_deadline: float | None = None
        try:
            prompt_sent = True
            resp = await client.request("prompt", payload, timeout=min(30.0, self.turn_timeout_s))
            self.timing.mark_headers()
            if isinstance(resp, dict) and resp.get("disposition") == "handled":
                finished = True
                return

            loop = asyncio.get_running_loop()
            deadline = loop.time() + self.turn_timeout_s
            while True:
                target = grace_deadline if saw_agent_end and grace_deadline is not None else deadline
                wait_s = target - loop.time()
                if wait_s <= 0:
                    if saw_agent_end:
                        finished = True
                        break
                    raise TimeoutError
                try:
                    event = await client.next_event(wait_s)
                except asyncio.TimeoutError:
                    if saw_agent_end:
                        finished = True
                        break
                    raise TimeoutError
                if event is None:
                    tail = client.t.stderr_tail()
                    raise ProviderError("Pi CLI가 응답 도중 종료되었습니다" + (f": {tail}" if tail else ""))

                etype = event.get("type")
                if etype in ("toolcall_start", "toolcall_end", "tool_execution_start"):
                    raise ProviderError(
                        f"Pi가 허용되지 않은 도구 호출({etype})을 시도하여 단계를 중단했습니다."
                    )
                if etype == "message_update":
                    ame = event.get("assistantMessageEvent")
                    if isinstance(ame, dict):
                        atype = ame.get("type")
                        if atype in ("toolcall_start", "toolcall_end"):
                            raise ProviderError(
                                f"Pi가 허용되지 않은 도구 호출({atype})을 시도하여 단계를 중단했습니다."
                            )
                        partial = ame.get("partial")
                        if isinstance(partial, dict):
                            self._update_usage(partial.get("usage"))
                        if atype == "text_delta":
                            delta = ame.get("delta")
                            if isinstance(delta, str) and delta:
                                self.timing.mark_token()
                                emitted_text = True
                                yield delta
                    self._update_usage(event.get("usage"))
                    msg = event.get("message")
                    if isinstance(msg, dict):
                        self._update_usage(msg.get("usage"))
                elif etype == "message_end":
                    msg = event.get("message")
                    if isinstance(msg, dict):
                        self._update_usage(msg.get("usage"))
                        if msg.get("role") == "assistant":
                            stop_reason = msg.get("stopReason")
                            if stop_reason in ("error", "aborted"):
                                detail = str(msg.get("errorMessage") or stop_reason)[:200]
                                raise ProviderError(f"Pi 응답이 중단되었습니다 ({stop_reason}): {detail}")
                            if stop_reason == "toolUse" or _has_tool_call_block(msg.get("content")):
                                raise ProviderError(
                                    "Pi가 허용되지 않은 도구 호출(toolUse)을 반환하여 단계를 중단했습니다."
                                )
                            if not emitted_text:
                                fallback = _extract_assistant_text(msg.get("content"))
                                if fallback:
                                    self.timing.mark_token()
                                    emitted_text = True
                                    yield fallback
                elif etype in ("agent_start", "auto_retry_start"):
                    saw_agent_end = False
                    grace_deadline = None
                elif etype == "auto_retry_end":
                    if event.get("success") is False:
                        err = str(event.get("finalError") or event.get("error") or "retry failed")[:200]
                        raise ProviderError(f"Pi 자동 재시도에 실패했습니다: {err}")
                elif etype == "agent_end":
                    if not event.get("willRetry"):
                        saw_agent_end = True
                        grace_deadline = min(deadline, loop.time() + self.settled_grace_s)
                    else:
                        saw_agent_end = False
                        grace_deadline = None
                elif etype == "agent_settled":
                    finished = True
                    break
        except TimeoutError as exc:
            raise ProviderError(f"Pi 응답 시간이 {self.turn_timeout_s:g}초를 초과했습니다.") from exc
        except (asyncio.CancelledError, GeneratorExit):
            interrupted = True
            raise
        finally:
            if finished:
                client.needs_new_session = True
            elif prompt_sent and not client.closed:
                if interrupted:
                    try:
                        task = asyncio.ensure_future(_abort_and_evict(key, client))
                        task.add_done_callback(lambda t: t.cancelled() or t.exception())
                    except RuntimeError:
                        pass
                else:
                    await _abort_and_evict(key, client)
            elif not finished:
                await _evict_client(key, client)
            self.timing.mark_done()


def create(model: str, config: Any) -> PiProvider:
    data_dir = Path(getattr(config, "data_dir", "") or Path.home() / ".freefall").expanduser()
    return PiProvider(
        model,
        pi_bin=find_pi(config),
        workdir=str(data_dir / "pi-workdir"),
        thinking=getattr(config, "pi_thinking", "low"),
    )
