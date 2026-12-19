"""Draw the reveal's screens on a panel of any size (Pillow).

A screen is a list of blocks, each (role, text): a title, a name, a guess, a
number. fit() finds the largest font size at which the blocks fit the panel,
trying them one per line (long ones wrapped at spaces) and, on a wide short
panel, all on one line. When nothing fits at a readable size, the blocks go on
one line and scroll across instead.

Digits are drawn in fixed-width boxes, so a number that counts up keeps one
width and doesn't jitter.
"""

import threading
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

MIN_SIZE = 5
LINE_GAP = 1
ONE_LINE_SEP = "  "

Color = Tuple[int, int, int]

_font_cache: Dict[Tuple[Optional[str], int], ImageFont.FreeTypeFont] = {}
_font_lock = threading.Lock()


def load_font(path: Optional[str], size: int):
    size = max(MIN_SIZE, int(size))
    key = (path, size)
    with _font_lock:
        font = _font_cache.get(key)
        if font is None:
            font = None
            if path:
                try:
                    font = ImageFont.truetype(path, size)
                except OSError:
                    font = None
            if font is None:
                font = ImageFont.load_default(size)
            _font_cache[key] = font
        return font


def parse_color(value, fallback: Color = (255, 255, 255)) -> Color:
    s = str(value or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        except ValueError:
            pass
    return fallback


def scale(c: Color, k: float) -> Color:
    k = max(0.0, min(1.0, k))
    return int(c[0] * k), int(c[1] * k), int(c[2] * k)


# ── Measuring ────────────────────────────────────────────────────────────────

def _digit_w(font) -> float:
    return max(font.getlength(d) for d in "0123456789")


def text_width(text: str, font) -> float:
    """Width with every digit in a fixed-width box."""
    dw = _digit_w(font)
    return sum(dw if ch.isdigit() else font.getlength(ch) for ch in text)


def draw_text(draw: ImageDraw.ImageDraw, x: float, baseline: float, text: str, font, color: Color):
    dw = _digit_w(font)
    for ch in text:
        if ch.isdigit():
            draw.text((x + (dw - font.getlength(ch)) / 2, baseline), ch, fill=color, font=font, anchor="ls")
            x += dw
        else:
            draw.text((x, baseline), ch, fill=color, font=font, anchor="ls")
            x += font.getlength(ch)
    return x


def _wrap(text: str, font, max_w: int) -> Optional[List[str]]:
    """Greedy word wrap; None if one word alone is too wide."""
    words = text.split()
    if not words:
        return [""]
    lines: List[str] = []
    cur = ""
    for w in words:
        trial = f"{cur} {w}" if cur else w
        if text_width(trial, font) <= max_w:
            cur = trial
        else:
            if not cur:
                return None
            lines.append(cur)
            cur = w
            if text_width(cur, font) > max_w:
                return None
    lines.append(cur)
    return lines


# ── Layout ───────────────────────────────────────────────────────────────────

@dataclass
class Line:
    pieces: List[Tuple[str, str]]   # (role, text) on one baseline


@dataclass
class Layout:
    size: int
    lines: List[Line]

    @property
    def scroll(self) -> bool:
        return getattr(self, "_overflow", 0) > 0


def _line_h(font) -> int:
    a, d = font.getmetrics()
    return a + d


def _stack_h(n: int, lh: int) -> int:
    return n * lh + LINE_GAP * (n - 1)


def _fit_still(blocks, w, h, font_path, top) -> Optional[Layout]:
    """Largest size where everything fits without moving."""
    for size in range(top, MIN_SIZE - 1, -1):
        font = load_font(font_path, size)
        lh = _line_h(font)
        lines: List[Line] = []
        ok = True
        for role, text in blocks:
            wrapped = _wrap(text, font, w)
            if wrapped is None:
                ok = False
                break
            lines += [Line([(role, s)]) for s in wrapped]
        if ok and _stack_h(len(lines), lh) <= h:
            return Layout(size, lines)
        one = ONE_LINE_SEP.join(t for _, t in blocks)
        if lh <= h and text_width(one, font) <= w:
            return Layout(size, [Line(list(_join(blocks)))])
    return None


def _fit_glide(blocks, w, h, font_path, top, glide_role) -> Optional[Layout]:
    """One line per block; the glide_role block may be wider than the panel
    (it slides across to show its end); the others must fit."""
    for size in range(top, MIN_SIZE - 1, -1):
        font = load_font(font_path, size)
        if _stack_h(len(blocks), _line_h(font)) > h:
            continue
        if all(role == glide_role or text_width(text, font) <= w for role, text in blocks):
            return Layout(size, [Line([(r, t)]) for r, t in blocks])
    return None


def fit(blocks: Sequence[Tuple[str, str]], w: int, h: int, font_path: Optional[str],
        max_size: Optional[int] = None, min_readable: int = 7, glide_role: str = "name") -> Layout:
    """Still if readable; else the name glides on its own line; else one gliding line."""
    blocks = [(r, t) for r, t in blocks if t]
    if not blocks:
        return Layout(MIN_SIZE, [])
    top = min(max_size or h, h)
    readable = min(min_readable, h)
    still = _fit_still(blocks, w, h, font_path, top)
    if still is not None and still.size >= readable:
        return still
    if any(r == glide_role for r, _ in blocks):
        glide = _fit_glide(blocks, w, h, font_path, top, glide_role)
        if glide is not None and glide.size >= readable:
            return glide
    size = top
    while size > MIN_SIZE and _line_h(load_font(font_path, size)) > h:
        size -= 1
    one = Layout(size, [Line(list(_join(blocks)))])
    if still is not None and still.size >= size:
        return still
    return one


def _join(blocks):
    for i, (role, text) in enumerate(blocks):
        if i:
            yield ("sep", ONE_LINE_SEP)
        yield (role, text)


GLIDE_PX_PER_S = 20
GLIDE_HOLD = 1.0      # seconds the line rests at each end


def overflow(layout: Layout, w: int, font_path: Optional[str]) -> float:
    """How far the widest line sticks out past the panel (0 if none)."""
    font = load_font(font_path, layout.size)
    widest = max((sum(text_width(t, font) for _, t in ln.pieces) for ln in layout.lines), default=0)
    return max(0.0, widest - w)


def glide_seconds(over: float) -> float:
    """One trip: rest, slide to the end, rest."""
    return GLIDE_HOLD * 2 + over / GLIDE_PX_PER_S if over > 0 else 0.0


def glide_offset(over: float, t: float) -> float:
    """Left shift at time t for a line over px too wide: rest, slide, rest, jump back."""
    if over <= 0:
        return 0.0
    period = glide_seconds(over)
    p = t % period
    return max(0.0, min(over, (p - GLIDE_HOLD) * GLIDE_PX_PER_S))


def render(layout: Layout, w: int, h: int, font_path: Optional[str], colors: Dict[str, Color],
           t: float = 0.0, img: Optional[Image.Image] = None) -> Image.Image:
    """The layout centered on a w x h image; a line wider than the panel glides."""
    img = img or Image.new("RGB", (w, h))
    if not layout.lines:
        return img
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"
    font = load_font(font_path, layout.size)
    ascent, descent = font.getmetrics()
    lh = ascent + descent
    y = (h - _stack_h(len(layout.lines), lh)) // 2
    for ln in layout.lines:
        lw = sum(text_width(t_, font) for _, t_ in ln.pieces)
        x = (w - lw) / 2 if lw <= w else -glide_offset(lw - w, t)
        for role, text in ln.pieces:
            x = draw_text(draw, x, y + ascent, text, font, colors.get(role, (255, 255, 255)))
        y += lh + LINE_GAP
    return img
