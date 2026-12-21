"""Korean localization tests: instant commands, language directives, and Pi CLI checks."""

import pytest

from freefall import instant
from freefall.brain import prompt
from freefall.cli import APP_PROVIDERS, _key_vendor, _pi_plan_state, doctor_fixes, pi_plan_check
from freefall.config import Config
from freefall.live.agent import LIVE_PROMPT
from freefall.providers import pi


@pytest.mark.parametrize(
    "text, kind, extra",
    [
        # Scroll
        ("아래로 스크롤", "scroll", dict(dy=360)),
        ("아래로 스크롤 5", "scroll", dict(dy=600)),
        ("밑으로 스크롤 3번", "scroll", dict(dy=360)),
        ("스크롤 아래", "scroll", dict(dy=360)),
        ("스크롤 다운 2", "scroll", dict(dy=240)),
        ("아래로 조금 스크롤", "scroll", dict(dy=120)),
        ("아래로 살짝 스크롤", "scroll", dict(dy=120)),
        ("아래로 많이 스크롤", "scroll", dict(dy=960)),
        ("조금 내려", "scroll", dict(dy=120)),
        ("위로 스크롤", "scroll", dict(dy=-360)),
        ("위로 스크롤 2", "scroll", dict(dy=-240)),
        ("스크롤 위", "scroll", dict(dy=-360)),
        ("스크롤 업 3", "scroll", dict(dy=-360)),
        ("위로 조금 스크롤", "scroll", dict(dy=-120)),
        ("위로 살짝 스크롤", "scroll", dict(dy=-120)),
        ("위로 많이 스크롤", "scroll", dict(dy=-960)),
        ("조금 올려", "scroll", dict(dy=-120)),
        # Tabs
        ("다음 탭", "press", dict(keys=("control", "tab"))),
        ("다음 탭으로", "press", dict(keys=("control", "tab"))),
        ("다음 탭으로 이동", "press", dict(keys=("control", "tab"))),
        ("이전 탭", "press", dict(keys=("control", "shift", "tab"))),
        ("앞 탭", "press", dict(keys=("control", "shift", "tab"))),
        ("이전 탭으로 이동", "press", dict(keys=("control", "shift", "tab"))),
        # Zoom
        ("확대", "press", dict(keys=("cmd", "="))),
        ("화면 확대", "press", dict(keys=("cmd", "="))),
        ("줌 인", "press", dict(keys=("cmd", "="))),
        ("축소", "press", dict(keys=("cmd", "-"))),
        ("화면 축소", "press", dict(keys=("cmd", "-"))),
        ("줌 아웃", "press", dict(keys=("cmd", "-"))),
        # Click
        ("클릭", "click", dict(count=1, button="left")),
        ("여기 클릭", "click", dict(count=1, button="left")),
        ("더블 클릭", "click", dict(count=2, button="left")),
        ("더블클릭", "click", dict(count=2, button="left")),
        ("두 번 클릭", "click", dict(count=2, button="left")),
        ("우클릭", "click", dict(count=1, button="right")),
        ("오른쪽 클릭", "click", dict(count=1, button="right")),
        # Open + normalization
        ("사파리 열어", "open", dict(text="Safari")),
        ("사파리 앱 열어줘", "open", dict(text="Safari")),
        ("파인더 열어줘", "open", dict(text="Finder")),
        ("터미널 실행해줘", "open", dict(text="Terminal")),
        ("메모 열어", "open", dict(text="Notes")),
        ("시스템 설정 열어줘", "open", dict(text="System Settings")),
        ("다운로드 폴더 열어줘", "open", dict(text="Downloads")),
        ("바탕화면 열어줘", "open", dict(text="Desktop")),
        ("데스크톱 열어", "open", dict(text="Desktop")),
        ("문서 폴더 열어", "open", dict(text="Documents")),
        ("열기 사파리", "open", dict(text="Safari")),
        ("열기 ~/Projects", "open", dict(text="~/Projects")),
        # Type (quoted & unquoted, preserving punctuation/polite words inside quotes)
        ('"안녕하세요, 잘 지내요?" 입력', "type", dict(text="안녕하세요, 잘 지내요?")),
        ("'제발 입력해줘' 입력해줘", "type", dict(text="제발 입력해줘")),
        ('입력 "hello, world"', "type", dict(text="hello, world")),
        ('입력 "안녕해줘"', "type", dict(text="안녕해줘")),
        ("입력 반갑습니다", "type", dict(text="반갑습니다")),
        # Press + key aliases
        ("엔터 눌러", "press", dict(keys=("return",))),
        ("리턴 눌러줘", "press", dict(keys=("return",))),
        ("이스케이프 눌러줘", "press", dict(keys=("escape",))),
        ("이에스씨 눌러", "press", dict(keys=("escape",))),
        ("스페이스 눌러줘", "press", dict(keys=("space",))),
        ("스페이스바 눌러", "press", dict(keys=("space",))),
        ("탭 눌러줘", "press", dict(keys=("tab",))),
        ("백스페이스 눌러줘", "press", dict(keys=("delete",))),
        ("커맨드+t 눌러줘", "press", dict(keys=("cmd", "t"))),
        ("컨트롤+옵션+시프트+a 눌러줘", "press", dict(keys=("control", "option", "shift", "a"))),
        ("cmd+shift+t 눌러줘", "press", dict(keys=("cmd", "shift", "t"))),
        # Polite wrappers
        ("프리폴 아래로 스크롤 해줘", "scroll", dict(dy=360)),
        ("제발 좀 다음 탭으로 이동해 주세요!", "press", dict(keys=("control", "tab"))),
        ("프리폴, 화면 확대 해", "press", dict(keys=("cmd", "="))),
        ("좀 사파리를 열어 주세요.", "open", dict(text="Safari")),
        ("프리폴 엔터를 눌러 줘", "press", dict(keys=("return",))),
    ],
)
def test_korean_instant_commands(text, kind, extra):
    matched = instant.match(text)
    assert matched is not None and matched.kind == kind, (text, matched)
    for key, expected in extra.items():
        assert getattr(matched, key) == expected


@pytest.mark.parametrize(
    "text, scale",
    [
        ("다시", 1.0),
        ("한 번 더", 1.0),
        ("한번 더", 1.0),
        ("계속", 1.0),
        ("더 스크롤", 1.0),
        ("조금 더", 0.5),
        ("살짝 더", 0.5),
        ("약간 더", 0.5),
        ("한번 더 해줘", 1.0),
        ("조금 더 해주세요", 0.5),
    ],
)
def test_korean_repeat_within_window(text, scale):
    last = (10.0, 0, 360)
    matched = instant.match(text, last_scroll=last, now=20.0)
    assert matched is not None and matched.kind == "repeat" and matched.scale == scale
    assert instant.match(text, last_scroll=last, now=26.0) is None
    assert instant.match(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "설정 열고 다크모드 켜줘",
        "안나에게 답장 입력해줘",
        "입력 안나에게 답장",
        "사파리 열어 그리고 메모 열어줘",
        "스크롤하고 다음 탭으로 이동해줘",
        "다운로드 폴더 열어서 파일 찾아줘",
        "입력 완료한 다음 엔터 눌러줘",
        "클릭한 후에 확대해줘",
        "사파리 열어줘?",
        "확대, 축소",
        "클릭; 우클릭",
        "위로 내려줘",
        "아래로 올려줘",
        "파란 버튼 눌러줘",
        "아래로 스크롤 999",
        "새 탭 열어줘",
        '"a" 그리고 "b" 입력',
    ],
)
def test_korean_tasky_phrases_rejected(text):
    assert instant.match(text) is None, text


def test_korean_language_directives_in_prompts():
    for text in (prompt.system_prompt(), prompt.system_prompt(guide=True), LIVE_PROMPT):
        assert "Korean" in text and "한국어" in text
    assert 'click X Y' in prompt.system_prompt()
    assert 'done "summary"' in prompt.system_prompt()
    assert 'say "short answer"' in prompt.system_prompt(guide=True)
    assert 'point X Y "label"' in prompt.system_prompt(guide=True)


def test_pi_vendor_needs_no_key_and_is_registered():
    assert _key_vendor("pi:") is None
    assert _key_vendor("pi:anthropic/claude-sonnet-4-5") is None
    assert APP_PROVIDERS["pi"] == "pi"


def test_pi_plan_check_states_and_selection():
    sel = Config(provider="pi:")
    other = Config(provider="openai:gpt-6-luna")

    # not found
    line, fix = pi_plan_check(sel, find=lambda _: None)
    assert "찾을 수 없음" in line and fix == pi.INSTALL_HINT
    line, fix = pi_plan_check(other, find=lambda _: None)
    assert "찾을 수 없음" in line and fix is None

    # ready
    line, fix = pi_plan_check(sel, find=lambda _: "/opt/bin/pi", status=lambda _: ("ready", "anthropic/claude-sonnet-4-5"))
    assert "/opt/bin/pi" in line and "준비됨" in line and "anthropic/claude-sonnet-4-5" in line
    assert "선택됨" in line and fix is None
    line, fix = pi_plan_check(other, find=lambda _: "/opt/bin/pi", status=lambda _: ("ready", "anthropic/claude-sonnet-4-5"))
    assert "--provider pi:" in line and fix is None

    # no-model
    line, fix = pi_plan_check(sel, find=lambda _: "/opt/bin/pi", status=lambda _: ("no-model", None))
    assert "모델 미설정" in line and fix is not None and pi.SETUP_HINT in fix
    line, fix = pi_plan_check(other, find=lambda _: "/opt/bin/pi", status=lambda _: ("no-model", None))
    assert "모델 미설정" in line and fix is None

    # installed
    line, fix = pi_plan_check(sel, find=lambda _: "/opt/bin/pi", status=lambda _: ("installed", "1.2.3"))
    assert "설치됨" in line and "v1.2.3" in line and fix is None
    state, _, _ = _pi_plan_state(sel, find=lambda _: "/opt/bin/pi", status=lambda _: ("installed", "1.2.3"))
    assert state == "installed"

    # unknown
    line, fix = pi_plan_check(sel, find=lambda _: "/opt/bin/pi", status=lambda _: ("unknown", None))
    assert "상태 확인 불가" in line and fix is not None and pi.SETUP_HINT in fix
    line, fix = pi_plan_check(other, find=lambda _: "/opt/bin/pi", status=lambda _: ("unknown", None))
    assert "상태 확인 불가" in line and fix is None


def test_doctor_fixes_mentions_pi_when_no_model_reachable(monkeypatch):
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    perms = [("Screen Recording", "ok", ""), ("Accessibility", "ok", ""), ("Microphone", "ok", "")]
    fixes = doctor_fixes(perms, set(), set(), Config())
    assert len(fixes) == 1 and "pi:" in fixes[0] and "No model is reachable" in fixes[0]
    assert doctor_fixes(perms, set(), {"pi"}, Config(provider="pi:", decider="local")) == []


def test_cmd_doctor_treats_ready_and_installed_pi_as_usable(monkeypatch, capsys):
    from freefall import cli

    monkeypatch.setattr(cli, "_perm_checks", lambda: [("Screen Recording", "ok", ""), ("Accessibility", "ok", ""), ("Microphone", "ok", "")])
    monkeypatch.setattr(cli, "app_selection", lambda: (None, None))
    monkeypatch.setattr(cli, "pointer_check", lambda cfg: ("off", None))
    monkeypatch.setattr(cli, "chatgpt_plan_check", lambda cfg: ("Codex CLI not found", None))
    monkeypatch.setattr(cli, "_port_open", lambda host, port: False)
    async def no_local(cfg):
        return [("ollama", "not running")]
    monkeypatch.setattr(cli, "_local_servers", no_local)
    monkeypatch.setattr(cli, "_config_from_args", lambda args: Config(provider="pi:", decider="local"))
    monkeypatch.setattr(pi, "find_pi", lambda cfg: "/opt/bin/pi")
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    args = cli.build_parser().parse_args(["doctor"])
    for st in ("ready", "installed"):
        monkeypatch.setattr(pi, "pi_status", lambda bin_path, _st=st: (_st, "anthropic/claude" if _st == "ready" else "1.0.0"))
        assert cli.cmd_doctor(args) == 0
        out = capsys.readouterr().out
        assert "No model is reachable" not in out and "모두 정상입니다" in out

    monkeypatch.setattr(pi, "pi_status", lambda bin_path: ("no-model", None))
    assert cli.cmd_doctor(args) == 0
    out = capsys.readouterr().out
    assert "No model is reachable" in out and "모델 미설정" in out
