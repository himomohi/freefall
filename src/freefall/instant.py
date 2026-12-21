"""Instant commands: a small English grammar matched before any model call.

    open <app or folder>       -> open "<name>"
    scroll up|down [N]         -> scroll X Y 0 DY   (N notches of 3 lines, default 3)
    next tab | previous tab    -> press control+tab | press control+shift+tab
    zoom in | zoom out         -> press cmd+= | press cmd+-
    press <key chord>          -> press <chord>
    click | double click | right click   -> at the pointer
    type <text>                -> type "<text>"
    again | a little more      -> within 15 s of a scroll: the same scroll
                                  (a little more: half of it)

A match becomes ordinary command lines. The session runs them through the
safety gate and its mode (dry-run, background, drive) exactly like lines a
model wrote. Anything else, including a phrase that only looks like one of
these ("open the settings and turn on dark mode", "type a reply to Anna"),
returns None and goes to the model as before. No model, network or key is
needed for a match.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .act.keys import parse_combo
from .commands import MAX_TYPE_CHARS, quote

REPEAT_WINDOW_S = 15.0
NOTCH_PX = 120  # one scroll notch: 3 lines of 40 px in screenshot space
DEFAULT_NOTCHES = 3
MAX_NOTCHES = 30
MAX_OPEN_CHARS = 60

# Words that make a phrase a task for the model rather than an instant command.
_TASKY = re.compile(r"\b(and|then|in|into|on|onto|to|with|for|from|at|about|after|before|until|so|that|which|if)\b|[,;:!?]", re.I)
_ARTICLE = re.compile(r"^(a|an|the|my|some|this|that|new)\b", re.I)
_OPEN_NAME = re.compile(r"^[\w .'&+~/-]+$")
_POLITE = re.compile(r"^(?:please\s+|hey\s+freefall[,\s]+|freefall[,\s]+|can you\s+|could you\s+)+", re.I)
_SCROLL = re.compile(
    r"^scroll\s+(up|down)(?:\s+(?:by\s+)?(\d{1,3})(?:\s+(?:times|notches|steps|lines))?|\s+(a\s+(?:little\s+)?bit|a\s+little|a\s+lot|more))?$",
    re.I,
)
_TAB = re.compile(r"^(?:(?:go|switch)\s+to\s+)?(?:the\s+)?(next|previous|prev)\s+tab$", re.I)
_ZOOM = re.compile(r"^zoom\s+(in|out)$", re.I)
_CLICK = re.compile(r"^(double[\s-]?click|right[\s-]?click|click)(?:\s+(?:here|there|it|that))?$", re.I)
_REPEAT = re.compile(
    r"^(?:(again|once\s+more|one\s+more\s+time|keep\s+going|keep\s+scrolling|scroll\s+more|more)"
    r"|((?:a\s+)?(?:little|tiny|bit|wee)(?:\s+bit)?\s+more))$",
    re.I,
)

# Korean instant commands (matched after English grammar, never corrupting quoted text).
_KO_POLITE_LEAD = re.compile(r"^(?:(?:프리폴|헤이\s*프리폴|제발|좀)[,\s]+)+")
_KO_POLITE_TAIL = re.compile(
    r"(?:\s*(?:해\s*줘|해\s*주세요|줘|주세요)|\s+해|(?<=(?:실행|입력|클릭|확대|축소|이동))해|(?<=스크롤)해)$"
)
_KO_TASKY = re.compile(r"(?:그리고|하고|해서|다음에|한\s*다음|후에|열고|누르고|에게|한테)|[,;?]")
_KO_TYPE_QUOTED_POST = re.compile(r'^("[^"]*"|\'[^\']*\'|“[^”]*”)\s*입력$')
_KO_TYPE_PREFIX = re.compile(r"^입력\s+(.+)$")
_KO_SCROLL_DIR_VERB = re.compile(
    r"^(?:(?P<amt1>조금|살짝|약간|많이)\s+)?(?P<dir>아래로?|밑으로?|위로?)\s+"
    r"(?:(?P<amt2>조금|살짝|약간|많이)\s+)?스크롤(?:\s+(?:(?P<num>\d{1,3})(?:\s*(?:번|줄|칸))?|(?P<amt3>조금|살짝|약간|많이)))?$"
)
_KO_SCROLL_VERB_DIR = re.compile(
    r"^스크롤\s+(?P<dir>아래로?|밑으로?|다운|위로?|업)"
    r"(?:\s+(?:(?P<num>\d{1,3})(?:\s*(?:번|줄|칸))?|(?P<amt>조금|살짝|약간|많이)))?$"
)
_KO_SCROLL_MOVE = re.compile(
    r"^(?:(?P<amt>조금|살짝|약간|많이)|(?P<dir>아래로|밑으로|위로)|스크롤)\s*(?P<mv>내려|올려)$"
)
_KO_TAB = re.compile(r"^(?P<dir>다음|이전|앞)\s*탭(?:으로(?:\s*이동)?)?$")
_KO_ZOOM = re.compile(r"^(?P<in>(?:화면\s*)?확대|줌\s*인)$|^(?P<out>(?:화면\s*)?축소|줌\s*아웃)$")
_KO_CLICK = re.compile(
    r"^(?:여기\s+)?(?:(?P<double>더블\s*클릭|두\s*번\s*클릭)|(?P<right>우\s*클릭|오른쪽\s*클릭)|(?P<left>클릭))$"
)
_KO_REPEAT = re.compile(r"^(?:(?P<full>다시|한\s*번\s*더|계속|더\s*스크롤)|(?P<half>(?:조금|살짝|약간)\s*더(?:\s*스크롤)?))$")
_KO_PRESS = re.compile(r"^(?P<chord>.+?)(?:\s*키)?(?:을|를)?\s*눌러$")
_KO_OPEN_PREFIX = re.compile(r"^열기\s+(.+)$")
_KO_OPEN_SUFFIX = re.compile(r"^(.+?)(?:을|를)?\s+(?:열어|실행)$")
_KO_KEYS = {
    "엔터": "return",
    "리턴": "return",
    "이스케이프": "escape",
    "이에스씨": "escape",
    "스페이스": "space",
    "스페이스바": "space",
    "탭": "tab",
    "백스페이스": "backspace",
    "커맨드": "cmd",
    "컨트롤": "control",
    "옵션": "option",
    "시프트": "shift",
}
_KO_OPEN_NAMES = {
    "사파리": "Safari",
    "파인더": "Finder",
    "터미널": "Terminal",
    "메모": "Notes",
    "시스템 설정": "System Settings",
    "다운로드": "Downloads",
    "바탕화면": "Desktop",
    "데스크톱": "Desktop",
    "문서": "Documents",
}
_OPEN_GENERIC = {
    "tab", "window", "it", "this", "that", "up", "a new tab", "new tab",
    "탭", "새 탭", "창", "새 창", "이거", "그거", "저거", "이것", "그것", "저것",
}


class InstantError(ValueError):
    """A matched command that cannot run here; the message is for the user."""


@dataclass(frozen=True)
class Intent:
    kind: str  # open | scroll | press | click | type | repeat
    text: str = ""  # open: the name; type: the text
    keys: tuple[str, ...] = ()
    dx: int = 0
    dy: int = 0
    button: str = "left"
    count: int = 1
    scale: float = 1.0  # repeat: 1 = again, 0.5 = a little more


def _clean(text: str) -> str:
    s = text.strip().replace("’", "'")
    s = _POLITE.sub("", s)
    s = re.sub(r"\s+please$", "", s, flags=re.I)
    return s.rstrip(" .!").strip()


def _clean_ko(text: str) -> str:
    s = text.strip().replace("’", "'")
    s = _KO_POLITE_LEAD.sub("", s).strip()
    s = s.rstrip(" .!").strip()
    if s and s[-1] not in "\"'”":
        s = _KO_POLITE_TAIL.sub("", s).strip()
    return s


def _ko_notches(num: str | None, amt: str | None) -> int | None:
    if num:
        n = int(num)
        return n if 1 <= n <= MAX_NOTCHES else None
    if amt == "많이":
        return 8
    if amt in ("조금", "살짝", "약간"):
        return 1
    return DEFAULT_NOTCHES


def _match_ko(text: str, *, last_scroll: tuple[float, int, int] | None = None, now: float | None = None) -> Intent | None:
    s = _clean_ko(text)
    if not s:
        return None

    # Quoted type is checked before _KO_TASKY so commas/questions inside quotes are preserved.
    m = _KO_TYPE_QUOTED_POST.match(s)
    if m:
        body = _quoted(m.group(1))
        if body and len(body) <= MAX_TYPE_CHARS and "\n" not in body and body.isprintable():
            return Intent("type", text=body)
        return None

    m = _KO_TYPE_PREFIX.match(s)
    if m:
        rest = m.group(1).strip()
        q = _quoted(rest)
        if q is not None:
            body = q
        else:
            body = rest
            if _ARTICLE.match(body) or _TASKY.search(body) or _KO_TASKY.search(body):
                return None
        if body and len(body) <= MAX_TYPE_CHARS and "\n" not in body and body.isprintable():
            return Intent("type", text=body)
        return None

    if _KO_TASKY.search(s):
        return None

    m = _KO_SCROLL_DIR_VERB.match(s)
    if m:
        sign = -1 if m.group("dir").startswith("위") else 1
        notches = _ko_notches(m.group("num"), m.group("amt1") or m.group("amt2") or m.group("amt3"))
        if notches is None:
            return None
        return Intent("scroll", dy=sign * notches * NOTCH_PX)

    m = _KO_SCROLL_VERB_DIR.match(s)
    if m:
        d = m.group("dir")
        sign = -1 if (d.startswith("위") or d == "업") else 1
        notches = _ko_notches(m.group("num"), m.group("amt"))
        if notches is None:
            return None
        return Intent("scroll", dy=sign * notches * NOTCH_PX)

    m = _KO_SCROLL_MOVE.match(s)
    if m:
        sign = 1 if m.group("mv") == "내려" else -1
        d = m.group("dir")
        if d and ((d.startswith("위") and sign > 0) or (not d.startswith("위") and sign < 0)):
            return None
        notches = _ko_notches(None, m.group("amt"))
        return Intent("scroll", dy=sign * notches * NOTCH_PX)

    m = _KO_TAB.match(s)
    if m:
        keys = ("control", "tab") if m.group("dir") == "다음" else ("control", "shift", "tab")
        return Intent("press", keys=keys)

    m = _KO_ZOOM.match(s)
    if m:
        return Intent("press", keys=("cmd", "=") if m.group("in") else ("cmd", "-"))

    m = _KO_CLICK.match(s)
    if m:
        if m.group("double"):
            return Intent("click", count=2)
        if m.group("right"):
            return Intent("click", button="right")
        return Intent("click")

    m = _KO_REPEAT.match(s)
    if m and last_scroll is not None and now is not None:
        t, dx, dy = last_scroll
        if 0 <= now - t <= REPEAT_WINDOW_S and (dx or dy):
            return Intent("repeat", dx=dx, dy=dy, scale=0.5 if m.group("half") else 1.0)

    m = _KO_PRESS.match(s)
    if m:
        chord = m.group("chord").strip()
        words = chord.replace("+", " ").split()
        if not words or len(words) > 5:
            return None
        mapped = [_KO_KEYS.get(w, w) for w in words]
        keys = parse_combo("+".join(mapped))
        if keys is None:
            return None
        return Intent("press", keys=tuple(keys))

    m = _KO_OPEN_PREFIX.match(s) or _KO_OPEN_SUFFIX.match(s)
    if m:
        name = re.sub(r"\s+(?:앱|애플리케이션|폴더|app|application|folder)$", "", m.group(1).strip(), flags=re.I).strip()
        name = _KO_OPEN_NAMES.get(name, name)
        if (
            not name
            or len(name) > MAX_OPEN_CHARS
            or len(name.split()) > 4
            or not _OPEN_NAME.match(name)
            or _ARTICLE.match(name)
            or _TASKY.search(name)
            or _KO_TASKY.search(name)
            or name.lower() in _OPEN_GENERIC
        ):
            return None
        return Intent("open", text=name)

    return None


def _quoted(s: str) -> str | None:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'“":
        return s[1:-1]
    if len(s) >= 2 and s[0] == "“" and s[-1] == "”":
        return s[1:-1]
    return None


def match(text: str, *, last_scroll: tuple[float, int, int] | None = None, now: float | None = None) -> Intent | None:
    """The instant command `text` asks for, or None (send it to the model).

    `last_scroll` is (time, dx, dy) of the last scroll that ran in this
    session; "again" and "a little more" match only within 15 s of it.
    """
    if not isinstance(text, str) or "\n" in text.strip() or len(text) > MAX_TYPE_CHARS + 16:
        return None
    s = _clean(text)
    if not s:
        return None
    low = s.lower()
    verb, _, rest = s.partition(" ")
    verb = verb.lower()
    rest = rest.strip()

    if verb == "type" and rest:
        q = _quoted(rest)
        if q is not None:
            body = q
        else:
            # Unquoted: literal text only when it does not read like a task
            # ("type a reply to Anna" goes to the model; quote it to type it).
            body = rest
            if _ARTICLE.match(body) or _TASKY.search(body):
                return None
        if not body or len(body) > MAX_TYPE_CHARS or "\n" in body or not body.isprintable():
            return None
        return Intent("type", text=body)

    if verb == "open" and rest:
        name = re.sub(r"^(the|my)\s+", "", rest, flags=re.I).strip()
        name = re.sub(r"\s+(app|application)$", "", name, flags=re.I).strip()
        name = re.sub(r"\s+folder$", "", name, flags=re.I).strip()
        if (
            not name
            or len(name) > MAX_OPEN_CHARS
            or len(name.split()) > 4
            or not _OPEN_NAME.match(name)
            or _ARTICLE.match(name)
            or _TASKY.search(name)
            or name.lower() in {"tab", "window", "it", "this", "that", "up", "a new tab", "new tab"}
        ):
            return None
        return Intent("open", text=name)

    m = _SCROLL.match(low)
    if m:
        sign = 1 if m.group(1) == "down" else -1
        notches = DEFAULT_NOTCHES
        if m.group(2):
            notches = int(m.group(2))
            if not 1 <= notches <= MAX_NOTCHES:
                return None
        elif m.group(3):
            word = m.group(3)
            notches = 8 if "lot" in word else DEFAULT_NOTCHES if word == "more" else 1
        return Intent("scroll", dy=sign * notches * NOTCH_PX)

    m = _TAB.match(low)
    if m:
        keys = ("control", "tab") if m.group(1) == "next" else ("control", "shift", "tab")
        return Intent("press", keys=keys)

    m = _ZOOM.match(low)
    if m:
        return Intent("press", keys=("cmd", "=") if m.group(1) == "in" else ("cmd", "-"))

    if verb == "press" and rest:
        chord = re.sub(r"^(the\s+)", "", rest, flags=re.I)
        chord = re.sub(r"\s+(key|keys)$", "", chord, flags=re.I).strip()
        words = chord.replace("+", " ").split()
        if not words or len(words) > 5:
            return None
        keys = parse_combo("+".join(words))
        if keys is None:
            return None
        return Intent("press", keys=tuple(keys))

    m = _CLICK.match(low)
    if m:
        word = m.group(1).replace("-", "").replace(" ", "")
        if word == "doubleclick":
            return Intent("click", count=2)
        if word == "rightclick":
            return Intent("click", button="right")
        return Intent("click")

    m = _REPEAT.match(low)
    if m and last_scroll is not None and now is not None:
        t, dx, dy = last_scroll
        if 0 <= now - t <= REPEAT_WINDOW_S and (dx or dy):
            return Intent("repeat", dx=dx, dy=dy, scale=0.5 if m.group(2) else 1.0)
    return _match_ko(text, last_scroll=last_scroll, now=now)


def _scaled(v: int, k: float) -> int:
    """`v` times `k`, at least one 40 px line, same direction."""
    if not v:
        return 0
    return int(math.copysign(max(40, round(abs(v) * k)), v))


def plan(intent: Intent, width: int, height: int, pointer: tuple[int, int] | None = None) -> list[str]:
    """Command lines for `intent` on a frame of `width` x `height` pixels.

    `pointer` is the user's pointer in that frame's pixels, or None when it
    is unknown or outside the frame. Scrolls land at the pointer when known
    (the pointer then does not jump), else at the frame centre. A click
    needs the pointer.
    """
    if width <= 0 or height <= 0:
        raise InstantError("아직 화면 프레임이 없습니다.")
    if pointer is not None and not (0 <= pointer[0] < width and 0 <= pointer[1] < height):
        pointer = None
    x, y = pointer if pointer is not None else (width // 2, height // 2)
    k = intent.kind
    if k == "scroll":
        return [f"scroll {x} {y} {intent.dx} {intent.dy}"]
    if k == "repeat":
        return [f"scroll {x} {y} {_scaled(intent.dx, intent.scale)} {_scaled(intent.dy, intent.scale)}"]
    if k == "press":
        return ["press " + "+".join(intent.keys)]
    if k == "type":
        return ["type " + quote(intent.text)]
    if k == "open":
        return ["open " + quote(intent.text)]
    if k == "click":
        if pointer is None:
            raise InstantError("클릭할 곳에 포인터(pointer)를 올린 뒤 말하기 키를 누르고 “클릭”이라고 말해 주세요: "
                               "포인터가 Freefall이 보는 화면 밖에 있습니다.")
        if intent.count == 2:
            return [f"double {x} {y}"]
        return [f"click {x} {y}" + (" right" if intent.button == "right" else "")]
    raise InstantError(f"알 수 없는 즉시 명령입니다: {k!r}")


def pointer_in_frame(gx: float, gy: float, frame, displays: dict) -> tuple[int, int] | None:
    """Global Quartz point -> pixels of `frame`, or None when outside it.

    A cropped frame (target-app capture) carries `region` [x, y, w, h] in
    global points; a whole-display frame maps through its display's origin
    and size from `session.create`.
    """
    if not (isinstance(gx, (int, float)) and isinstance(gy, (int, float)) and math.isfinite(gx) and math.isfinite(gy)):
        return None
    region = frame.meta.get("region")
    if isinstance(region, list) and len(region) == 4 and all(isinstance(v, (int, float)) for v in region):
        ox, oy, w_pt, h_pt = region
    else:
        d = displays.get(frame.meta.get("display"))
        if not d:
            return None
        try:
            ox, oy = float(d["origin"][0]), float(d["origin"][1])
            w_pt, h_pt = float(d["width_pt"]), float(d["height_pt"])
        except (KeyError, IndexError, TypeError, ValueError):
            return None
    if not (w_pt > 0 and h_pt > 0):
        return None
    lx, ly = gx - ox, gy - oy
    if not (0 <= lx < w_pt and 0 <= ly < h_pt):
        return None
    return int(lx * frame.width / w_pt), int(ly * frame.height / h_pt)
