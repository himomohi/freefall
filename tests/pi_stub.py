"""A stand-in for the Pi CLI (`pi --mode rpc`), for tests only. No model, no network.

Environment:
  PI_STUB_LOG         JSONL file: argv, cwd, env, path, and every JSONL message received
  PI_STUB_MODE        stream (default) | legacy | u2028 | handled | prompt-error |
                      new-session-fail-once | toolcall-start | toolcall-end |
                      tool-exec-start | update-toolcall | fallback-text | msg-error |
                      msg-aborted | retry-fail | ui-dialog | hang | no-model |
                      probe-fail | no-no-tools | minimal-help | version-fail
  PI_STUB_FLAG_FILE   Optional path used by `new-session-fail-once`
"""
import json
import os
import sys

MODE = os.environ.get("PI_STUB_MODE", "stream")
LOG = os.environ.get("PI_STUB_LOG")
FLAG_FILE = os.environ.get("PI_STUB_FLAG_FILE")

FULL_HELP = """Usage: pi [options]
  --mode <mode>
  --no-session
  --no-tools
  --no-extensions
  --no-mcp
  --no-skills
  --no-prompt-templates
  --no-themes
  --no-context-files
  --no-approve
  --provider <provider>
  --model <id>
  --thinking <level>
  --system-prompt <prompt>
"""


def log(entry):
    if LOG:
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def out(msg, ensure_ascii=False):
    sys.stdout.write(json.dumps(msg, ensure_ascii=ensure_ascii) + "\n")
    sys.stdout.flush()


def read():
    line = sys.stdin.buffer.readline()
    if not line:
        return None
    msg = json.loads(line.decode("utf-8"))
    log({"in": msg})
    return msg


def cli():
    args = sys.argv[1:]
    log({"argv": args, "cwd": os.getcwd(), "env": sorted(os.environ), "path": os.environ.get("PATH", "")})
    if args == ["--version"]:
        if MODE == "version-fail":
            print("stub: broken", file=sys.stderr)
            return 1
        print("1.2.3")
        return 0
    if args == ["--help"]:
        if MODE == "no-no-tools":
            print("Usage: pi [options]\n  --mode <mode>\n  --no-session\n")
        elif MODE == "minimal-help":
            print("Usage: pi [options]\n  --mode <mode>\n  --no-session\n  --no-tools\n")
        else:
            print(FULL_HELP)
        return 0
    if "--mode" in args and args[args.index("--mode") + 1] == "rpc":
        if "--no-tools" not in args:
            print("stub: refusing to start without --no-tools", file=sys.stderr)
            return 3
        return serve()
    print(f"stub: unsupported {args}", file=sys.stderr)
    return 2


def serve():
    while True:
        msg = read()
        if msg is None:
            return 0
        mtype = msg.get("type")
        rid = msg.get("id")
        if mtype == "get_state":
            if MODE == "probe-fail":
                print("stub: probe failed", file=sys.stderr)
                return 1
            model = None if MODE == "no-model" else {"provider": "anthropic", "id": "claude-sonnet-4-5"}
            out({"id": rid, "type": "response", "command": "get_state", "success": True, "data": {"model": model}})
        elif mtype == "new_session":
            if MODE == "new-session-fail-once" and FLAG_FILE and not os.path.exists(FLAG_FILE):
                with open(FLAG_FILE, "w", encoding="utf-8") as fh:
                    fh.write("failed")
                out({
                    "id": rid,
                    "type": "response",
                    "command": "new_session",
                    "success": False,
                    "error": "cannot reset",
                })
                continue
            out({
                "id": rid,
                "type": "response",
                "command": "new_session",
                "success": True,
                "data": {"cancelled": False},
            })
        elif mtype == "abort":
            out({"id": rid, "type": "response", "command": "abort", "success": True, "data": {}})
        elif mtype == "prompt":
            if MODE == "prompt-error":
                out({"id": rid, "type": "response", "command": "prompt", "success": False, "error": "bad prompt"})
                continue
            if MODE == "handled":
                out({
                    "id": rid,
                    "type": "response",
                    "command": "prompt",
                    "success": True,
                    "data": {"disposition": "handled"},
                })
                continue
            out({"id": rid, "type": "response", "command": "prompt", "success": True, "data": {}})
            if MODE == "hang":
                continue
            out({"type": "agent_start"})
            if MODE == "toolcall-start":
                out({"type": "toolcall_start", "toolName": "bash"})
                continue
            if MODE == "toolcall-end":
                out({"type": "toolcall_end", "toolName": "bash"})
                continue
            if MODE == "tool-exec-start":
                out({"type": "tool_execution_start", "toolName": "bash"})
                continue
            if MODE == "update-toolcall":
                out({"type": "message_update", "assistantMessageEvent": {"type": "toolcall_start"}})
                continue
            if MODE == "ui-dialog":
                out({"type": "extension_ui_request", "id": "ui-1", "method": "confirm", "title": "Allow?"})
                ui_reply = read()
                log({"ui_reply": ui_reply})
                out({
                    "type": "message_update",
                    "assistantMessageEvent": {"type": "text_delta", "delta": "after-ui\n"},
                })
                out({"type": "agent_end", "willRetry": False})
                out({"type": "agent_settled"})
                continue
            if MODE == "u2028":
                out({
                    "type": "message_update",
                    "assistantMessageEvent": {"type": "text_delta", "delta": "a\u2028b\u2029c\n"},
                }, ensure_ascii=False)
                out({"type": "agent_end", "willRetry": False})
                out({"type": "agent_settled"})
                continue
            if MODE == "fallback-text":
                out({
                    "type": "message_end",
                    "message": {
                        "role": "user",
                        "content": [{"type": "text", "text": "USER ECHO"}],
                    },
                })
                out({
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "stopReason": "stop",
                        "usage": {"input": 55, "output": 12},
                        "content": [{"type": "text", "text": "wait 1\ndone \"fallback\"\n"}],
                    },
                })
                out({"type": "agent_end", "willRetry": False})
                out({"type": "agent_settled"})
                continue
            if MODE == "msg-error":
                out({
                    "type": "message_end",
                    "message": {"role": "assistant", "stopReason": "error", "errorMessage": "quota exceeded"},
                })
                continue
            if MODE == "msg-aborted":
                out({
                    "type": "message_end",
                    "message": {"role": "assistant", "stopReason": "aborted"},
                })
                continue
            if MODE == "retry-fail":
                out({"type": "agent_end", "willRetry": True})
                out({"type": "auto_retry_start", "attempt": 1})
                out({"type": "auto_retry_end", "success": False, "finalError": "rate limited"})
                continue
            for delta in ("press cmd+t\n", 'done "ok"\n'):
                out({
                    "type": "message_update",
                    "assistantMessageEvent": {"type": "text_delta", "delta": delta},
                })
            out({
                "type": "message_end",
                "message": {
                    "role": "assistant",
                    "stopReason": "stop",
                    "usage": {"input": 321, "output": 45},
                    "content": [{"type": "text", "text": 'press cmd+t\ndone "ok"\n'}],
                },
            })
            out({"type": "agent_end", "willRetry": False})
            if MODE != "legacy":
                out({"type": "agent_settled"})
        else:
            out({"id": rid, "type": "response", "command": mtype, "success": False, "error": f"stub: {mtype}"})


if __name__ == "__main__":
    sys.exit(cli())
