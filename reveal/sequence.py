"""The reveal: which screens show, in what order, and how each one moves.

  lineup_places()  the families shown: the closest present guesses, in order
  build_screens()  intro, 3rd place, 2nd place, the light count, the winner
  Screen.frame(t)  one panel-sized image t seconds into the screen

Every screen starts with a short fade in. The light count runs up from 0 with
an ease-out, so it slows as it nears the real total, then flashes. The winner
screen cycles its title colours over twinkling lights.
"""

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from PIL import Image

from . import draw as D

FADE_IN = 0.3

PLACE_KEYS = ("first", "second", "third")


def fmt_int(n) -> str:
    try:
        return f"{int(n):,}"
    except (TypeError, ValueError):
        return str(n)


def lineup_places(lineup: dict) -> List[dict]:
    """Present families, closest guess first (ties keep the feed's order,
    which is earliest entry first). [{name, guess, diff}] up to three."""
    total = lineup.get("total")
    rows = [r for r in (lineup.get("rows") or [])
            if r.get("present", True) and str(r.get("name") or "").strip() and _is_int(r.get("guess"))]
    if _is_int(total):
        keyed = [(abs(int(r["guess"]) - int(total)), i, r) for i, r in enumerate(rows)]
        keyed.sort(key=lambda k: (k[0], k[1]))
        rows = [dict(r, diff=d) for d, _, r in keyed]
    return [{"name": str(r["name"]).strip(), "guess": int(r["guess"]), "diff": r.get("diff")} for r in rows[:3]]


def _is_int(v) -> bool:
    try:
        int(v)
        return not isinstance(v, bool) and str(v).strip() != ""
    except (TypeError, ValueError):
        return False


@dataclass
class Screen:
    key: str
    blocks: List[Tuple[str, str]]
    seconds: float
    effect: str = ""                 # "", "sparkle", "count", "winner"
    count_to: int = 0
    count_seconds: float = 0.0
    colors: Dict[str, D.Color] = field(default_factory=dict)
    _layout: Optional[D.Layout] = None
    _over: float = 0.0

    def prepare(self, w: int, h: int, font_path: Optional[str], min_readable: int = 7):
        self._layout = D.fit(self.blocks, w, h, font_path, min_readable=min_readable)
        self._over = D.overflow(self._layout, w, font_path)
        self._w, self._h, self._font = w, h, font_path

    @property
    def glides(self) -> bool:
        return self._over > 0

    def run_seconds(self) -> float:
        """How long the screen shows in Auto mode: long enough to read a gliding line once."""
        s = self.seconds
        if self.glides:
            s = max(s, FADE_IN + D.glide_seconds(self._over))
        return s

    def frame(self, t: float) -> Image.Image:
        w, h = self._w, self._h
        img = Image.new("RGB", (w, h))
        layout = self._layout
        colors = dict(self.colors)
        if self.effect in ("sparkle", "winner"):
            _sparkles(img, t, colors.get("sparkle", (255, 255, 255)), dense=self.effect == "winner")
        if self.effect == "count":
            k = min(1.0, t / self.count_seconds) if self.count_seconds > 0 else 1.0
            eased = 1 - (1 - k) ** 3
            n = int(round(self.count_to * eased))
            shown = fmt_int(n)
            layout = D.Layout(layout.size, [D.Line([(r, shown if r == "number" else txt) for r, txt in ln.pieces])
                                            for ln in layout.lines])
            if k >= 1.0:
                after = t - self.count_seconds
                if after < 1.2 and int(after * 6) % 2 == 1:
                    colors["number"] = (255, 255, 255)
        if self.effect == "winner":
            cycle = [colors.get("winner", (255, 215, 0)), (255, 0, 0), (0, 255, 0)]
            colors["winner"] = cycle[int(t * 3) % len(cycle)]
        fade = min(1.0, t / FADE_IN) if FADE_IN else 1.0
        if fade < 1.0:
            colors = {k: D.scale(c, fade) for k, c in colors.items()}
        _text_over(img, layout, w, h, self._font, colors, max(0.0, t - FADE_IN))
        return img


def _text_over(img, layout, w, h, font_path, colors, t):
    """Text drawn over the sparkles."""
    text = D.render(layout, w, h, font_path, colors, t)
    mask = text.convert("L").point(lambda v: 255 if v else 0)
    img.paste(text, (0, 0), mask)


def _sparkles(img: Image.Image, t: float, color: D.Color, dense: bool):
    """Twinkling dots that change about 8 times a second."""
    w, h = img.size
    rng = random.Random(int(t * 8))
    n = max(2, (w * h) // (40 if dense else 90))
    px = img.load()
    palette = [(255, 0, 0), (0, 255, 0), (255, 215, 0), (255, 255, 255)] if dense else [color]
    for _ in range(n):
        c = palette[rng.randrange(len(palette))]
        px[rng.randrange(w), rng.randrange(h)] = D.scale(c, rng.uniform(0.25, 0.7))


def build_screens(cfg: dict, lineup: dict) -> Tuple[List[Screen], List[str]]:
    """The screens to play, and why it can't play (empty when it can)."""
    seq = cfg.get("sequence") or {}
    colors = {k: D.parse_color(v) for k, v in (seq.get("colors") or {}).items()}
    places = lineup_places(lineup)
    total = lineup.get("total")
    problems = []
    if not places:
        problems.append("No families to show: fetch the results or type them in, and tick Present.")
    guess_fmt = str(seq.get("guess_text") or "Guess: {guess}")

    def guess_text(p):
        return guess_fmt.replace("{guess}", fmt_int(p["guess"]))

    screens: List[Screen] = []
    intro = seq.get("intro") or {}
    if intro.get("enabled", True) and str(intro.get("text") or "").strip():
        screens.append(Screen("intro", [("title", str(intro["text"]).strip())], float(intro.get("seconds", 4)),
                              "sparkle", colors=dict(colors)))
    for idx, key, color_key in ((2, "third", "third"), (1, "second", "second")):
        s = seq.get(key) or {}
        if not s.get("enabled", True) or len(places) <= idx:
            continue
        p = places[idx]
        screens.append(Screen(key, [(color_key, str(s.get("title") or "")), ("name", p["name"]),
                                    ("guess", guess_text(p))], float(s.get("seconds", 6)), colors=dict(colors)))
    t = seq.get("total") or {}
    if t.get("enabled", True):
        if _is_int(total):
            cs = float(t.get("count_seconds", 6))
            screens.append(Screen("total", [("title", str(t.get("title") or "")), ("number", fmt_int(total))],
                                  cs + float(t.get("hold_seconds", 4)), "count", count_to=int(total),
                                  count_seconds=cs, colors=dict(colors)))
        else:
            problems.append("The light count isn't set: fetch it or type it in (or turn off the light count screen).")
    win = seq.get("winner") or {}
    if places:
        p = places[0]
        screens.append(Screen("winner", [("winner", str(win.get("title") or "")), ("name", p["name"]),
                                         ("guess", guess_text(p))], float(win.get("seconds", 15)), "winner",
                              colors=dict(colors)))
    outro = seq.get("outro") or {}
    if outro.get("enabled") and str(outro.get("text") or "").strip():
        screens.append(Screen("outro", [("title", str(outro["text"]).strip())], float(outro.get("seconds", 5)),
                              "sparkle", colors=dict(colors)))
    return screens, problems
