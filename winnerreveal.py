#!/usr/bin/env python3
"""
fpp-winnerreveal daemon

Plays a contest winner reveal on one FPP pixel-overlay model: an intro, 3rd
place, 2nd place, the real number counting up, then the winner. Keeps the
settings and the lineup (the families and their guesses), fetches the lineup
from a results feed on request, and serves a REST API on 127.0.0.1:32341 that
FPP's web server proxies to (api.php) and the FPP command scripts call.
"""

import copy
import re
import json
import logging
import logging.handlers
import os
import signal
import subprocess
import sys
import threading
import time
import base64
import io
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import List, Optional

from reveal.fonts import FontIndex
from reveal.output import OutputError, OverlayOutput, model_name_problem
from reveal.sequence import build_screens, lineup_places

# ── Paths ────────────────────────────────────────────────────────────────────
PLUGIN_NAME = "fpp-winnerreveal"
PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
MEDIA_DIR = os.environ.get("MEDIADIR", "/home/fpp/media")
LOG_DIR = os.environ.get("LOGDIR", os.path.join(MEDIA_DIR, "logs"))
CONFIG_PATH = os.path.join(MEDIA_DIR, "config", f"plugin.{PLUGIN_NAME}.json")
DEFAULT_CFG = os.path.join(PLUGIN_DIR, "config.json")
# Names and the feed's token live in plugindata/, not config/: FPP's crash
# bundles and settings backups copy config/.
DATA_DIR = os.path.join(MEDIA_DIR, "plugindata", PLUGIN_NAME)
LINEUP_PATH = os.path.join(DATA_DIR, "lineup.json")
TEST_LINEUP_PATH = os.path.join(DATA_DIR, "test_lineup.json")   # test mode's own names
FEED_POLL_S = 30            # how often test mode checks the results feed
# Made-up holiday family names for public tests: obviously not real entrants
TEST_NAMES = ["Snowflake", "Jingle", "Tinsel", "Gingerbread", "Mistletoe", "Candycane", "Sleighbell",
              "Frostbite", "Peppermint", "Twinkle", "Evergreen", "Snowdrift", "Hollyberry", "Cocoa",
              "Sugarplum", "Nutcracker", "Icicle", "Garland", "Reindeer", "Wreath", "Stocking", "Nog",
              "Chestnut", "Fruitcake", "Blizzard", "Yuletide", "Snowglobe", "Marshmallow", "Pinecone", "Starlight"]


def random_test_lineup(rng=None) -> dict:
    """Made-up families and a made-up light count, different every time."""
    import random
    rng = rng or random.SystemRandom()
    total = rng.randrange(5000, 60001)
    names = rng.sample(TEST_NAMES, 5)
    spread = max(200, total // 6)
    guesses = set()
    while len(guesses) < 5:
        guesses.add(max(1, total + rng.randint(-spread, spread)))
    rows = [{"name": f"The {n} Family", "guess": g, "present": True} for n, g in zip(names, guesses)]
    return {"total": total, "rows": rows, "source": "test"}


TOKEN_PATH = os.path.join(DATA_DIR, "feed_token")
LOG_PATH = os.path.join(LOG_DIR, f"plugin-{PLUGIN_NAME}.log")
API_HOST = os.environ.get("WR_API_HOST", "127.0.0.1")
API_PORT = int(os.environ.get("WR_API_PORT", "32341"))
API_PREFIX = "/api/plugin/winnerreveal"
MARQUEE_API = os.environ.get("WR_MARQUEE_API", "http://127.0.0.1:32330/api/plugin/showmarquee")
SCROLLER_API = os.environ.get("WR_SCROLLER_API", "http://127.0.0.1:32329/api/plugin/matrixscroller")

MAX_ROWS = 20
NAME_MAX = 60


def _git_commit() -> str:
    try:
        r = subprocess.run(["git", "-C", PLUGIN_DIR, "rev-parse", "--short", "HEAD"],
                           capture_output=True, text=True, timeout=3)
        return r.stdout.strip() if r.returncode == 0 else "unknown"
    except Exception:
        return "unknown"


GIT_COMMIT = _git_commit()

os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s",
                    handlers=[logging.handlers.WatchedFileHandler(LOG_PATH)])
log = logging.getLogger("winnerreveal")
sys.excepthook = lambda t, e, tb: log.critical("Uncaught exception", exc_info=(t, e, tb))
threading.excepthook = lambda a: a.exc_type is SystemExit or log.critical(
    "Uncaught exception in thread", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))


# ── Helpers ──────────────────────────────────────────────────────────────────

def http_json(url: str, method: str = "GET", body=None, headers=None, timeout: float = 2.0):
    """(status or None, parsed JSON or text)."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=dict(headers or {}))
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(1024 * 1024)
            try:
                return r.status, json.loads(raw)
            except ValueError:
                return r.status, raw.decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(4096).decode(errors="replace")
    except Exception as e:  # noqa: BLE001
        return None, str(e)


def get_fpp_models(host: str) -> List[dict]:
    code, data = http_json(f"http://{host}/api/overlays/models")
    return [{"name": m["Name"], "width": m.get("width"), "height": m.get("height")}
            for m in (data if isinstance(data, list) else []) if isinstance(m, dict) and m.get("Name")]


FONTS = FontIndex([os.path.join(PLUGIN_DIR, "fonts"), os.path.join(MEDIA_DIR, "fonts"),
                   "/usr/share/fonts/", "/usr/local/share/fonts/"])


def _deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def _atomic_write(path: str, text: str, mode: int = 0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def load_defaults() -> dict:
    with open(DEFAULT_CFG) as f:
        return json.load(f)


def load_config() -> dict:
    cfg = load_defaults()
    try:
        with open(CONFIG_PATH) as f:
            cfg = _deep_merge(cfg, json.load(f))
    except FileNotFoundError:
        pass
    except Exception as e:
        log.error("Could not read %s (%s); using defaults", CONFIG_PATH, e)
    return cfg


def _int_or_none(v) -> Optional[int]:
    if v is None or isinstance(v, bool) or str(v).strip() == "":
        return None
    try:
        return int(str(v).replace(",", "").strip())
    except ValueError:
        return None


def clean_lineup(body: dict) -> dict:
    rows = []
    for r in (body.get("rows") or [])[:MAX_ROWS]:
        if not isinstance(r, dict):
            continue
        name = " ".join(str(r.get("name") or "").split())[:NAME_MAX]
        guess = _int_or_none(r.get("guess"))
        if not name and guess is None:
            continue
        rows.append({"name": name, "guess": guess, "present": bool(r.get("present", True))})
    return {"rows": rows, "total": _int_or_none(body.get("total")),
            "source": str(body.get("source") or "manual")[:20], "fetched_at": body.get("fetched_at")}


def show_host(g: dict) -> str:
    """The player that runs the playlists: the main show player when this one is
    a remote, else the same player that draws."""
    return str(g.get("show_host") or "").strip() or str(g.get("fpp_host") or "localhost")


def validate_config(cfg: dict) -> List[str]:
    errs = []
    g = cfg.get("global") or {}
    sh = str(g.get("show_host") or "").strip()
    if sh and not re.fullmatch(r"[A-Za-z0-9.\-]+(:\d{1,5})?", sh):
        errs.append("main show player: type a host name or IP address only, e.g. FPP-Show.local or 192.168.1.20")
    if g.get("model") and model_name_problem(str(g["model"])):
        errs.append("matrix: " + model_name_problem(str(g["model"])))
    try:
        fps = float(g.get("fps", 20))
        if not 1 <= fps <= 60:
            errs.append("frames per second must be 1 to 60")
    except (TypeError, ValueError):
        errs.append("frames per second must be a number")
    if g.get("after", "restore") not in ("restore", "scroller", "marquee", "none"):
        errs.append("after must be restore, scroller, marquee or none")
    if g.get("end") not in ("off", "hold", "playlist"):
        errs.append("end must be off, hold or playlist")
    if g.get("end") == "playlist" and not str(g.get("end_playlist") or "").strip():
        errs.append("choose the playlist to start when the reveal ends")
    seq = cfg.get("sequence") or {}
    for key in ("intro", "third", "second", "winner", "outro"):
        try:
            s = float((seq.get(key) or {}).get("seconds", 1))
            if not 0.5 <= s <= 600:
                errs.append(f"{key}: seconds must be 0.5 to 600")
        except (TypeError, ValueError):
            errs.append(f"{key}: seconds must be a number")
    t = seq.get("total") or {}
    for k in ("count_seconds", "hold_seconds"):
        try:
            if not 0 <= float(t.get(k, 1)) <= 600:
                errs.append(f"light count: {k} must be 0 to 600")
        except (TypeError, ValueError):
            errs.append(f"light count: {k} must be a number")
    url = str((cfg.get("feed") or {}).get("url") or "")
    if url and not url.startswith(("https://", "http://")):
        errs.append("results feed address must start with https://")
    return errs


# ── Daemon ───────────────────────────────────────────────────────────────────

class RevealDaemon:
    IDLE_S = 0.25

    def __init__(self):
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self.cfg = load_config()
        self.lineup = self._load_lineup(LINEUP_PATH)
        self.test_lineup = self._load_lineup(TEST_LINEUP_PATH, random_test_lineup())
        self.feed_check = {"at": None, "ok": None, "message": "Not checked yet."}
        self._last_poll = 0.0
        # Playback, owned by the loop thread; requests arrive through _request
        self._request: Optional[dict] = None
        self.state = "idle"          # idle | playing | waiting | error
        self.mode = "auto"
        self.screen_index = -1
        self.screen_keys: List[str] = []
        self.error = ""
        self.last_fetch = {"at": None, "ok": None, "message": ""}
        log.info("winnerreveal @ %s starting as uid %d", GIT_COMMIT, os.geteuid())

    # ── settings ──
    def get_config(self) -> dict:
        with self._lock:
            return copy.deepcopy(self.cfg)

    def config_for_page(self) -> dict:
        cfg = self.get_config()
        cfg.setdefault("feed", {})["token_set"] = bool(self._token())
        return cfg

    def update_config(self, new: dict) -> List[str]:
        new = copy.deepcopy(new)
        feed = new.get("feed") or {}
        token = feed.pop("token", None)
        clear = feed.pop("clear_token", False)
        feed.pop("token_set", None)
        with self._lock:
            merged = _deep_merge(self.cfg, new)
        errs = validate_config(merged)
        if errs:
            return errs
        _atomic_write(CONFIG_PATH, json.dumps(merged, indent=2))
        if clear:
            try:
                os.remove(TOKEN_PATH)
            except FileNotFoundError:
                pass
        elif token:
            _atomic_write(TOKEN_PATH, str(token).strip(), 0o600)
        with self._lock:
            self.cfg = merged
        log.info("Settings saved")
        return []

    @staticmethod
    def _token() -> str:
        try:
            with open(TOKEN_PATH) as f:
                return f.read().strip()
        except OSError:
            return ""

    # ── test mode ──
    def test_mode(self) -> bool:
        with self._lock:
            return bool(self.cfg["global"].get("test_mode", False))

    def set_test_mode(self, value) -> dict:
        cur = self.test_mode()
        new = (not cur) if value == "toggle" else value
        if not isinstance(new, bool):
            return {"error": "test_mode must be true, false or \"toggle\""}
        if new != cur:
            if self.state != "idle":
                self.stop_reveal()
            errs = self.update_config({"global": {"test_mode": new}})
            if errs:
                return {"error": "; ".join(errs)}
            log.info("Test mode %s", "on" if new else "off")
            if new:
                self._last_poll = 0.0     # check the feed straight away
                self._wake.set()
        return {"test_mode": new}

    # ── lineup (the real one, or test mode's own) ──
    @staticmethod
    def _load_lineup(path: str, default: Optional[dict] = None) -> dict:
        try:
            with open(path) as f:
                return clean_lineup(json.load(f))
        except FileNotFoundError:
            return clean_lineup(default or {})
        except Exception as e:
            log.error("Could not read %s: %s", path, e)
            return clean_lineup(default or {})

    def _active(self, test: Optional[bool] = None):
        test = self.test_mode() if test is None else test
        return ("test_lineup", TEST_LINEUP_PATH, random_test_lineup()) if test else ("lineup", LINEUP_PATH, None)

    def get_lineup(self, test: Optional[bool] = None) -> dict:
        attr, _, _ = self._active(test)
        with self._lock:
            lu = copy.deepcopy(getattr(self, attr))
        lu["places"] = lineup_places(lu)
        lu["test"] = attr == "test_lineup"
        return lu

    def set_lineup(self, body: dict, test: Optional[bool] = None) -> dict:
        attr, path, _ = self._active(test)
        lu = clean_lineup(body)
        if attr == "test_lineup":
            lu["source"] = "test"
        _atomic_write(path, json.dumps(lu, indent=2), 0o600)
        with self._lock:
            setattr(self, attr, lu)
        return self.get_lineup(attr == "test_lineup")

    def randomize_test(self) -> dict:
        """New made-up test names and light count (test lineup only)."""
        lu = self.set_lineup(random_test_lineup(), test=True)
        log.info("Test names randomized")
        return lu

    def clear_lineup(self) -> dict:
        attr, path, default = self._active()
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        with self._lock:
            setattr(self, attr, clean_lineup(default or {}))
        log.info("%s cleared", "Test lineup" if default else "Lineup")
        return self.get_lineup()

    # ── results feed ──
    def check_feed(self) -> dict:
        """Ask the results feed how it's doing, without changing any lineup."""
        url = str((self.get_config().get("feed") or {}).get("url") or "").strip()
        data = self._get_feed(url, self._token())
        if "error" in data:
            result = {"ok": False, "message": data["error"]}
        else:
            entries = data.get("eligible_entries")
            parts = ["Connected, token accepted."]
            parts.append("Voting is closed." if data.get("closed") else "Voting is still open.")
            if isinstance(entries, int):
                parts.append(f"{entries} eligible {'entry' if entries == 1 else 'entries'} so far.")
            parts.append(f"Light count set: {int(data['answer']):,}." if _int_or_none(data.get("answer")) is not None
                         else "Light count not set yet.")
            n = len(data.get("standings") or [])
            parts.append(f"{n} families ready to fetch." if n else "No standings yet (they appear once voting closes and the light count is set).")
            result = {"ok": True, "message": " ".join(parts), "closed": bool(data.get("closed")),
                      "eligible_entries": entries, "answer_set": data.get("answer") is not None, "standings": n}
        result["at"] = datetime.now().isoformat(timespec="seconds")
        if result["ok"] != self.feed_check.get("ok") or result["message"] != self.feed_check.get("message"):
            (log.info if result["ok"] else log.warning)("Feed check: %s", result["message"])
        self.feed_check = result
        return result

    def _get_feed(self, url: str, token: str) -> dict:
        """The feed's JSON, or {"error": why}."""
        if not url:
            return {"error": "Set the results feed address first."}
        if not token:
            return {"error": "Set the results feed token first."}
        code, data = http_json(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                               timeout=10)
        if code is None:
            return {"error": f"Couldn't reach the results feed: {data}"}
        if code == 404:
            return {"error": "The results feed said 404: check the address and token (and that REVEAL_TOKEN is set on the site)."}
        if code == 429:
            return {"error": "The results feed is refusing for a few minutes after too many wrong tokens."}
        if code != 200 or not isinstance(data, dict):
            return {"error": f"The results feed answered {code}."}
        return data

    def _poll_feed(self):
        """Background: in test mode, check the feed every FEED_POLL_S seconds."""
        while not self._stop.wait(1.0):
            if self.test_mode() and time.monotonic() - self._last_poll >= FEED_POLL_S:
                self._last_poll = time.monotonic()
                try:
                    self.check_feed()
                except Exception as e:  # noqa: BLE001
                    log.error("Feed check failed: %s", e)

    def fetch(self) -> dict:
        """Replace the real lineup with the results feed's standings, keeping any
        family already marked absent as absent. In test mode, only checks the
        connection: the test names stay."""
        if self.test_mode():
            c = self.check_feed()
            if not c["ok"]:
                return {"error": c["message"]}
            return {"message": "Test mode: " + c["message"] + " Your test names were kept.",
                    "lineup": self.get_lineup()}
        url = str((self.get_config().get("feed") or {}).get("url") or "").strip()
        result = self._fetch(url, self._token())
        self.last_fetch = {"at": datetime.now().isoformat(timespec="seconds"),
                           "ok": "error" not in result, "message": result.get("error") or result.get("message", "")}
        (log.error if "error" in result else log.info)("Fetch: %s", self.last_fetch["message"])
        return result

    def _fetch(self, url: str, token: str) -> dict:
        data = self._get_feed(url, token)
        if "error" in data:
            return data
        standings = data.get("standings") if isinstance(data.get("standings"), list) else []
        if not standings:
            why = ("voting hasn't closed yet" if not data.get("closed") else
                   "the real light count isn't set in the site's admin yet" if data.get("answer") is None else
                   "there are no eligible entries")
            return {"error": f"The site has no standings yet: {why}. Nothing changed."}
        with self._lock:
            absent = {r["name"].lower() for r in self.lineup["rows"] if not r["present"] and r["name"]}
        rows = []
        for s in standings[:MAX_ROWS]:
            if not isinstance(s, dict):
                continue
            name = " ".join(str(s.get("name") or "").split())[:NAME_MAX]
            rows.append({"name": name, "guess": _int_or_none(s.get("guess")),
                         "present": name.lower() not in absent})
        lu = self.set_lineup({"rows": rows, "total": _int_or_none(data.get("answer")), "source": "site",
                              "fetched_at": datetime.now().isoformat(timespec="seconds")}, test=False)
        unnamed = sum(1 for r in rows if not r["name"])
        msg = f"Fetched {len(rows)} families and the light count ({lu['total']:,})."
        if unnamed:
            msg += f" {unnamed} have no name (erased after the contest?): type them in or untick them."
        return {"message": msg, "lineup": lu}

    # ── playback requests (from the API and FPP commands) ──
    def play(self, mode: str = "auto") -> dict:
        mode = "step" if str(mode).lower() == "step" else "auto"
        cfg = self.get_config()
        if self.test_mode() and cfg["global"].get("test_randomize", True):
            self.randomize_test()     # a public test never shows the same names twice
        screens, problems = build_screens(cfg, self.get_lineup())
        if not cfg["global"].get("model"):
            problems.insert(0, "Choose the matrix (overlay model) first.")
        if problems:
            log.error("Play refused: %s", " ".join(problems))
            return {"error": " ".join(problems)}
        self._ask({"do": "play", "mode": mode})
        return {"status": "playing", "mode": mode, "screens": [s.key for s in screens]}

    def next(self) -> dict:
        self._ask({"do": "next"})
        return {"status": "ok"}

    def stop_reveal(self) -> dict:
        self._ask({"do": "stop"})
        return {"status": "stopping"}

    def _ask(self, req: dict):
        with self._lock:
            self._request = req
        self._wake.set()

    def _take_request(self) -> Optional[dict]:
        with self._lock:
            req, self._request = self._request, None
        return req

    def status(self) -> dict:
        cfg = self.get_config()
        lu = self.get_lineup()
        screens, problems = build_screens(cfg, lu)
        return {"state": self.state, "mode": self.mode, "error": self.error, "commit": GIT_COMMIT,
                "screen": self.screen_keys[self.screen_index] if 0 <= self.screen_index < len(self.screen_keys) else None,
                "screens": [s.key for s in screens], "ready_problems": problems,
                "auto_seconds": round(sum(s.seconds for s in screens), 1),
                "places": lu["places"], "total": lu["total"], "last_fetch": self.last_fetch,
                "test_mode": self.test_mode(), "feed_check": self.feed_check,
                "model": cfg["global"].get("model", ""), "uid": os.geteuid()}

    # ── Show Marquee / Matrix Scroller hand-off ──
    # Each: (config setting, name, status URL, output URL, body for on/off).
    # Both keep enable_output under "global" in their config.
    @staticmethod
    def _others():
        return (("pause_marquee", "Show Marquee", f"{MARQUEE_API}/config", f"{MARQUEE_API}/output",
                 lambda on: {"enable_output": on}),
                ("pause_scroller", "Matrix Scroller", f"{SCROLLER_API}/config", f"{SCROLLER_API}/output",
                 lambda on: {"enable": on}))

    def _pause_others(self, cfg: dict) -> List[str]:
        """Turn off the other matrix plugins that are on; returns which were turned off."""
        paused = []
        for key, name, cfg_url, out_url, body in self._others():
            if not cfg["global"].get(key, True):
                continue
            code, data = http_json(cfg_url, timeout=1.5)
            if code != 200 or not isinstance(data, dict):
                continue      # not installed or not running
            if not bool((data.get("global") or {}).get("enable_output", True)):
                continue      # already off: leave it off afterwards too
            c, resp = http_json(out_url, "POST", body(False), timeout=2)
            log.info("%s output off (%s)", name, c)
            if c == 200:
                paused.append(key)
        return paused

    def _after_reveal(self, paused: List[str], after: str):
        """Turn the other matrix plugins back on as chosen: "restore" whichever
        the reveal turned off, only "scroller" or only "marquee", or "none".
        Only one of them should run at a time, so a named one is the only one."""
        if after == "restore":
            return self._resume_others(paused)
        want = {"scroller": "pause_scroller", "marquee": "pause_marquee"}.get(after)
        for key, name, cfg_url, out_url, body in self._others():
            if key != want:
                continue
            code, data = http_json(cfg_url, timeout=1.5)
            if code != 200 or not isinstance(data, dict):
                log.warning("%s isn't running: can't turn it on after the reveal", name)
                continue
            if not bool((data.get("global") or {}).get("enable_output", True)):
                c, resp = http_json(out_url, "POST", body(True), timeout=2)
                log.info("%s output on after the reveal (%s)", name, c)

    def _resume_others(self, paused: List[str]):
        for key, name, cfg_url, out_url, body in self._others():
            if key in paused:
                c, resp = http_json(out_url, "POST", body(True), timeout=2)
                log.info("%s output back on (%s)", name, c)

    # ── FPP playlists ──
    @staticmethod
    def _fpp_playlist(host: str) -> Optional[str]:
        """The playlist FPP is playing now ("" if none), or None if FPP didn't answer."""
        code, st = http_json(f"http://{host}/api/fppd/status", timeout=1)
        if code != 200 or not isinstance(st, dict):
            return None
        if str(st.get("status_name") or "") not in ("playing", "paused"):
            return ""
        return str((st.get("current_playlist") or {}).get("playlist") or "")

    @staticmethod
    def _start_playlist(host: str, name: str):
        from urllib.parse import quote
        code, resp = http_json(f"http://{host}/api/playlist/{quote(name, safe='')}/start", timeout=3)
        (log.info if code == 200 else log.error)("Start playlist '%s': %s", name, code if code == 200 else resp)

    def get_playlists(self) -> List[str]:
        code, data = http_json(f"http://{show_host(self.get_config()['global'])}/api/playlists", timeout=3)
        return sorted([str(x) for x in data if isinstance(x, str)], key=str.lower) if isinstance(data, list) else []

    # ── preview ──
    def preview(self, width: int, height: int) -> dict:
        from reveal.sequence import FADE_IN
        cfg = self.get_config()
        screens, problems = build_screens(cfg, self.get_lineup())
        font = FONTS.resolve(str((cfg.get("sequence") or {}).get("font") or ""))[0]
        out = []
        for s in screens:
            s.prepare(width, height, font, int(cfg["sequence"].get("min_font_size", 7)))
            t = s.count_seconds + 1.5 if s.effect == "count" else FADE_IN + 0.01
            buf = io.BytesIO()
            s.frame(t).save(buf, "PNG")
            out.append({"key": s.key, "seconds": round(s.run_seconds(), 1), "glides": s.glides,
                        "png": base64.b64encode(buf.getvalue()).decode()})
        return {"width": width, "height": height, "screens": out, "problems": problems}

    # ── loop ──
    def _wait(self, s: float):
        self._wake.wait(s)
        self._wake.clear()

    def run(self):
        out: Optional[OverlayOutput] = None
        screens = []
        idx = 0
        started = 0.0
        paused: Optional[List[str]] = None     # other plugins turned off for this reveal
        next_check = 0.0
        cfg = self.get_config()

        started_during = ""          # the playlist that was playing when the reveal started
        next_fpp_check = 0.0

        def finish(reason: str, natural: bool = False):
            """End the reveal. natural: it ran to its end (not Stop), so the
            "start a playlist" ending applies."""
            nonlocal out, screens, paused
            if out is not None:
                out.close(turn_off=True)
            out, screens = None, []
            if paused is not None:
                self._after_reveal(paused, cfg["global"].get("after", "restore"))
            paused = None
            log.info("Reveal finished (%s)", reason)
            g = cfg["global"]
            if natural and g.get("end") == "playlist" and str(g.get("end_playlist") or "").strip():
                self._start_playlist(show_host(g), str(g["end_playlist"]).strip())
            self.state, self.screen_index, self.screen_keys = "idle", -1, []

        while not self._stop.is_set():
            req = self._take_request()
            if req and req["do"] == "stop":
                if out is not None or screens:
                    finish("stopped")
            elif req and req["do"] == "play":
                if out is not None:
                    out.close(turn_off=False)
                    out = None
                cfg = self.get_config()
                g = cfg["global"]
                self.error = ""
                if paused is None:
                    paused = self._pause_others(cfg)
                    if paused:
                        time.sleep(1.2)   # let them blank and let go of the model
                try:
                    cand = OverlayOutput(str(g.get("fpp_host") or "localhost"), str(g.get("model") or ""))
                    cand.open()
                    # Stop any effect still running on the model (Matrix Scroller's
                    # scrolling text), or it would draw over the reveal
                    http_json(f"http://{cand.host}/api/overlays/model/{cand.enc}/clear")
                    out = cand
                    next_check = time.monotonic() + 1.0
                except OutputError as e:
                    self.error = str(e)
                    self.state = "error"
                    log.error("Output: %s", e)
                    if paused:
                        self._resume_others(paused)
                    paused = None
                    continue
                screens, problems = build_screens(cfg, self.get_lineup())
                font = FONTS.resolve(str(cfg["sequence"].get("font") or ""))[0]
                for s in screens:
                    s.prepare(out.width, out.height, font, int(cfg["sequence"].get("min_font_size", 7)))
                started_during = self._fpp_playlist(show_host(g)) or ""
                next_fpp_check = time.monotonic() + 2.0
                self.mode = req["mode"]
                self.screen_keys = [s.key for s in screens]
                idx, started = 0, time.monotonic()
                self.screen_index, self.state = 0, "playing"
                log.info("Reveal started (%s%s mode, %dx%d, screens: %s)",
                         "TEST lineup, " if self.test_mode() else "", self.mode, out.width, out.height,
                         ", ".join(self.screen_keys))
            elif req and req["do"] == "next" and screens:
                if idx + 1 >= len(screens):
                    finish("last screen, Next", natural=True)
                    continue
                idx, started = idx + 1, time.monotonic()
                self.screen_index, self.state = idx, "playing"

            if out is None or not screens:
                self._wait(self.IDLE_S)
                continue

            fps = min(60.0, max(1.0, float(cfg["global"].get("fps", 20) or 20)))
            screen = screens[idx]
            t = time.monotonic() - started
            if self.mode == "auto" and t >= screen.run_seconds():
                if idx + 1 < len(screens):
                    idx, started, t = idx + 1, time.monotonic(), 0.0
                    self.screen_index = idx
                    screen = screens[idx]
                elif cfg["global"].get("end", "off") in ("off", "playlist"):
                    finish("done", natural=True)
                    continue
                else:
                    self.state = "waiting"
            elif self.mode == "step" and t >= screen.run_seconds():
                self.state = "waiting"
            # On the winner screen, or waiting (Step waiting for Next): when another
            # playlist starts, e.g. the main show, the reveal gets out of its way
            if (self.state == "waiting" or idx == len(screens) - 1) and cfg["global"].get("stop_on_playlist", True) \
                    and time.monotonic() >= next_fpp_check:
                next_fpp_check = time.monotonic() + 1.0
                now_pl = self._fpp_playlist(show_host(cfg["global"]))
                if now_pl and now_pl != started_during:
                    finish(f"playlist '{now_pl}' started")
                    continue
                if now_pl is not None and now_pl != started_during:
                    started_during = now_pl      # the reveal's own playlist ended
            try:
                # Something else (another plugin on the same model) may turn the
                # model off or start an effect on it: take it back
                if time.monotonic() >= next_check:
                    next_check = time.monotonic() + 1.0
                    code, info = http_json(f"http://{out.host}/api/overlays/model/{out.enc}", timeout=1)
                    if code == 200 and isinstance(info, dict):
                        if info.get("effectRunning"):
                            log.warning("An effect started on '%s' during the reveal; stopping it", out.model)
                            http_json(f"http://{out.host}/api/overlays/model/{out.enc}/clear")
                        if int(info.get("isActive", 1) or 0) == 0 and out.model_on:
                            log.warning("'%s' was turned off during the reveal; turning it back on", out.model)
                            out._on = False
                out.wait_picked_up(0.2)
                out.write_rgb(screen.frame(t).tobytes())
                out.on()
            except OutputError as e:
                self.error = str(e)
                log.error("Output: %s", e)
                finish("error")
                self.state = "error"
                continue
            self._wait(1.0 / fps)
        if out is not None:
            finish("shutting down")

    def shutdown(self):
        self._stop.set()
        self._wake.set()


# ── REST API ─────────────────────────────────────────────────────────────────

_daemon: Optional[RevealDaemon] = None


class ApiHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        log.debug("HTTP %s", fmt % args)

    def _send(self, code: int, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        if n == 0:
            return {}
        if n > 256 * 1024:
            return None
        try:
            return json.loads(self.rfile.read(n))
        except Exception:
            return None

    def _route(self):
        path, _, query = self.path.partition("?")
        path = path.rstrip("/")
        if not path.startswith(API_PREFIX + "/"):
            return None, {}
        q = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
        return path[len(API_PREFIX) + 1:], q

    def _result(self, r: dict):
        self._send(400 if "error" in r else 200, r)

    def do_GET(self):
        route, q = self._route()
        d = _daemon
        if route == "status":
            self._send(200, d.status())
        elif route == "config":
            self._send(200, d.config_for_page())
        elif route == "lineup":
            self._send(200, d.get_lineup())
        elif route == "models":
            self._send(200, get_fpp_models(str(d.get_config()["global"].get("fpp_host") or "localhost")))
        elif route == "playlists":
            self._send(200, d.get_playlists())
        elif route == "fonts":
            self._send(200, sorted(FONTS.all().keys(), key=str.lower))
        elif route == "preview":
            try:
                w = max(8, min(512, int(q.get("w", 192))))
                h = max(8, min(512, int(q.get("h", 96))))
            except ValueError:
                return self._send(400, {"error": "w and h must be numbers"})
            self._send(200, d.preview(w, h))
        elif route == "version":
            self._send(200, {"commit": GIT_COMMIT})
        else:
            self._send(404, {"error": "Not found"})

    def do_POST(self):
        route, q = self._route()
        d = _daemon
        body = self._body()
        if not isinstance(body, dict):
            return self._send(400, {"error": "Body must be a JSON object"})
        if route == "config":
            errs = d.update_config(body)
            self._send(400, {"error": "; ".join(errs)}) if errs else self._send(200, {"status": "saved"})
        elif route == "lineup":
            self._send(200, d.set_lineup(body))
        elif route == "lineup/random":
            if not d.test_mode():
                return self._send(400, {"error": "Random names are only for test mode."})
            self._send(200, d.randomize_test())
        elif route == "lineup/clear":
            self._send(200, d.clear_lineup())
        elif route == "fetch":
            self._result(d.fetch())
        elif route == "feed/check":
            self._send(200, d.check_feed())
        elif route == "testmode":
            self._result(d.set_test_mode(body.get("test_mode")))
        elif route == "play":
            # The mode may come in the body or the address (?mode=step), so a
            # plain URL command on another player can start it
            self._result(d.play(body.get("mode") or q.get("mode") or "auto"))
        elif route == "next":
            self._result(d.next())
        elif route == "stop":
            self._result(d.stop_reveal())
        elif route == "daemon/stop":
            self._send(200, {"status": "stopping"})
            threading.Thread(target=lambda: (time.sleep(0.5), os.kill(os.getpid(), signal.SIGTERM)), daemon=True).start()
        elif route == "daemon/restart":
            self._send(200, {"status": "restarting"})
            threading.Thread(target=lambda: (time.sleep(0.5), os.execv(sys.executable, [sys.executable] + sys.argv)),
                             daemon=True).start()
        else:
            self._send(404, {"error": "Not found"})


class _Server(HTTPServer):
    allow_reuse_address = True


def main():
    global _daemon
    _daemon = RevealDaemon()
    server = _Server((API_HOST, API_PORT), ApiHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=_daemon._poll_feed, daemon=True, name="feed-poll").start()
    log.info("REST API listening on %s:%d", API_HOST, API_PORT)

    def on_signal(sig, frame):
        log.info("Received signal %d, shutting down", sig)
        _daemon.shutdown()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    _daemon.run()
    log.info("Stopped")


if __name__ == "__main__":
    main()
