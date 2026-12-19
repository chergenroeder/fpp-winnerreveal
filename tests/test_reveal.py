"""End to end: the daemon against a fake fppd, a fake results feed and a fake Show Marquee.

Run from the plugin folder:  python3 -m unittest discover -s tests
"""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TMP = tempfile.mkdtemp(prefix="wr-test-")
os.environ.update(MEDIADIR=TMP, LOGDIR=os.path.join(TMP, "logs"), WR_SHM_DIR=os.path.join(TMP, "shm"),
                  WR_API_PORT="0")
os.makedirs(os.environ["WR_SHM_DIR"], exist_ok=True)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from fake_fpp import FakeFPP  # noqa: E402
import winnerreveal as wr  # noqa: E402
from reveal.sequence import build_screens, lineup_places  # noqa: E402

TOKEN = "t" * 40
FEED = {"title": "Guess the lights", "closed": True, "answer": 14210, "eligible_entries": 31, "standings": [
    {"place": 1, "name": "The Smith Family", "guess": 14300, "diff": 90},
    {"place": 2, "name": "The Hergenroeder Family", "guess": 14100, "diff": 110},
    {"place": 3, "name": "The Lee Family", "guess": 14500, "diff": 290},
    {"place": 4, "name": "The Park Family", "guess": 13800, "diff": 410},
]}


class _Stub:
    """A tiny JSON server: the results feed and Show Marquee's API."""

    def __init__(self):
        self.feed = dict(FEED)
        self.marquee_output = True
        self.marquee_log = []
        self.scroller_output = True
        self.scroller_log = []
        stub = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, code, data):
                b = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path == "/api/reveal/lights":
                    if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                        return self._json(404, {"error": "Not found"})
                    return self._json(200, stub.feed)
                if self.path == "/api/plugin/showmarquee/config":
                    return self._json(200, {"global": {"enable_output": stub.marquee_output}})
                if self.path == "/api/plugin/matrixscroller/config":
                    return self._json(200, {"global": {"enable_output": stub.scroller_output}, "panels": []})
                self._json(404, {})

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0) or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                if self.path == "/api/plugin/showmarquee/output":
                    stub.marquee_output = bool(body["enable_output"])
                    stub.marquee_log.append(stub.marquee_output)
                    return self._json(200, {"enable_output": stub.marquee_output})
                if self.path == "/api/plugin/matrixscroller/output":
                    stub.scroller_output = bool(body["enable"])
                    stub.scroller_log.append(stub.scroller_output)
                    return self._json(200, {"status": "ok"})
                self._json(404, {})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


class RevealTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fpp = FakeFPP(os.environ["WR_SHM_DIR"], {"Matrix": (192, 96)}).start()
        cls.stub = _Stub()
        wr.MARQUEE_API = cls.stub.base + "/api/plugin/showmarquee"
        wr.SCROLLER_API = cls.stub.base + "/api/plugin/matrixscroller"
        cls.d = wr.RevealDaemon()
        wr._daemon = cls.d
        server = wr._Server(("127.0.0.1", 0), wr.ApiHandler)
        cls.api = f"http://127.0.0.1:{server.server_address[1]}{wr.API_PREFIX}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        threading.Thread(target=cls.d.run, daemon=True).start()
        wr.FEED_POLL_S = 0.5
        threading.Thread(target=cls.d._poll_feed, daemon=True).start()

    def call(self, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.api + "/" + path, data=data, method="POST" if data is not None else "GET",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def wait(self, cond, timeout=5.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if cond():
                return True
            time.sleep(0.05)
        return False

    def setUp(self):
        self.call("testmode", {"test_mode": False})
        self.call("stop", {})
        self.wait(lambda: self.d.state == "idle")
        self.stub.feed = dict(FEED)
        self.stub.marquee_output = True
        self.stub.marquee_log.clear()
        self.stub.scroller_output = True
        self.stub.scroller_log.clear()
        self.fpp.clears.clear()
        self.fpp.playing = ""
        self.fpp.started.clear()
        code, _ = self.call("config", {
            "global": {"model": "Matrix", "fpp_host": self.fpp.host, "end": "off", "end_playlist": "", "stop_on_playlist": True, "pause_marquee": True,
                       "pause_scroller": True, "after": "restore"},
            "feed": {"url": self.stub.base + "/api/reveal/lights", "token": TOKEN},
            "sequence": {"intro": {"seconds": 0.5}, "third": {"seconds": 0.5}, "second": {"seconds": 0.5},
                         "total": {"count_seconds": 0.5, "hold_seconds": 0.5}, "winner": {"seconds": 0.5}}})
        self.assertEqual(code, 200)

    # ── fetching ──
    def test_fetch_fills_lineup_and_keeps_absent(self):
        code, r = self.call("fetch", {})
        self.assertEqual(code, 200, r)
        self.assertEqual(r["lineup"]["total"], 14210)
        self.assertEqual([p["name"] for p in r["lineup"]["places"]],
                         ["The Smith Family", "The Hergenroeder Family", "The Lee Family"])
        # The winner isn't here: untick, and the next family moves up
        lu = r["lineup"]
        lu["rows"][0]["present"] = False
        _, lu2 = self.call("lineup", lu)
        self.assertEqual([p["name"] for p in lu2["places"]],
                         ["The Hergenroeder Family", "The Lee Family", "The Park Family"])
        # A fetch again keeps them unticked
        _, r = self.call("fetch", {})
        self.assertFalse(r["lineup"]["rows"][0]["present"])

    def test_fetch_wrong_token(self):
        self.call("config", {"feed": {"token": "wrong" * 10}})
        code, r = self.call("fetch", {})
        self.assertEqual(code, 400)
        self.assertIn("404", r["error"])

    def test_fetch_before_close_changes_nothing(self):
        self.call("lineup", {"rows": [{"name": "Kept", "guess": 1}], "total": 2})
        self.stub.feed = {"closed": False, "answer": None, "standings": []}
        code, r = self.call("fetch", {})
        self.assertEqual(code, 400)
        self.assertIn("hasn't closed", r["error"])
        _, lu = self.call("lineup")
        self.assertEqual(lu["rows"][0]["name"], "Kept")

    def test_token_not_in_config_or_page(self):
        _, c = self.call("config")
        self.assertTrue(c["feed"]["token_set"])
        self.assertNotIn(TOKEN, json.dumps(c))
        with open(wr.CONFIG_PATH) as f:
            self.assertNotIn(TOKEN, f.read())
        self.assertEqual(os.stat(wr.TOKEN_PATH).st_mode & 0o777, 0o600)

    # ── playing ──
    def test_auto_play_draws_then_restores_marquee(self):
        self.call("fetch", {})
        before = self.fpp.frames["Matrix"]
        code, r = self.call("play", {"mode": "auto"})
        self.assertEqual(code, 200, r)
        self.assertEqual(r["screens"], ["intro", "third", "second", "total", "winner"])
        self.assertTrue(self.wait(lambda: self.fpp.state["Matrix"] == 1))
        self.assertFalse(self.stub.marquee_output)
        self.assertTrue(self.wait(lambda: self.d.state == "idle", 10))
        self.assertGreater(self.fpp.frames["Matrix"], before + 20)
        self.assertEqual(self.fpp.state["Matrix"], 0)
        self.assertEqual(self.stub.marquee_log, [False, True])
        self.assertEqual(self.stub.scroller_log, [False, True])
        self.assertIn("Matrix", self.fpp.clears)   # any scrolling text effect stopped first

    def test_takes_model_back_from_another_plugin(self):
        self.call("fetch", {})
        self.call("config", {"global": {"end": "hold"}})
        self.call("play", {"mode": "step"})
        self.assertTrue(self.wait(lambda: self.fpp.state["Matrix"] == 1))
        # Another plugin turns the model off and starts a text effect on it
        n = len(self.fpp.clears)
        self.fpp.state["Matrix"] = 0
        self.fpp.effect["Matrix"] = True
        self.assertTrue(self.wait(lambda: self.fpp.state["Matrix"] == 1 and not self.fpp.effect["Matrix"], 4))
        self.assertGreater(len(self.fpp.clears), n)

    def test_scroller_not_touched_when_option_off(self):
        self.call("fetch", {})
        self.call("config", {"global": {"pause_scroller": False}})
        self.call("play", {"mode": "auto"})
        self.assertTrue(self.wait(lambda: self.d.state != "idle"))
        self.assertTrue(self.wait(lambda: self.d.state == "idle", 10))
        self.assertEqual(self.stub.scroller_log, [])
        self.call("config", {"global": {"pause_scroller": True}})

    def test_marquee_left_off_if_it_was_off(self):
        self.call("fetch", {})
        self.stub.marquee_output = False
        self.call("play", {"mode": "auto"})
        self.assertTrue(self.wait(lambda: self.d.state != "idle"))
        self.assertTrue(self.wait(lambda: self.d.state == "idle", 10))
        self.assertEqual(self.stub.marquee_log, [])

    def test_step_mode_waits_for_next(self):
        self.call("fetch", {})
        self.call("play", {"mode": "step"})
        self.assertTrue(self.wait(lambda: self.d.state == "waiting"))
        self.assertEqual(self.call("status")[1]["screen"], "intro")
        time.sleep(0.5)
        self.assertEqual(self.call("status")[1]["screen"], "intro")
        for want in ("third", "second", "total", "winner"):
            self.call("next", {})
            self.assertTrue(self.wait(lambda: self.call("status")[1]["screen"] == want), want)
        self.call("next", {})
        self.assertTrue(self.wait(lambda: self.d.state == "idle"))
        self.assertEqual(self.fpp.state["Matrix"], 0)
        self.assertTrue(self.stub.marquee_output)

    def test_hold_keeps_winner_until_stop(self):
        self.call("fetch", {})
        self.call("config", {"global": {"end": "hold"}})
        self.call("play", {"mode": "auto"})
        self.assertTrue(self.wait(lambda: self.d.state == "waiting", 10))
        self.assertEqual(self.call("status")[1]["screen"], "winner")
        self.assertEqual(self.fpp.state["Matrix"], 1)
        self.call("stop", {})
        self.assertTrue(self.wait(lambda: self.d.state == "idle"))
        self.assertEqual(self.fpp.state["Matrix"], 0)
        self.assertTrue(self.stub.marquee_output)

    def test_end_starts_playlist(self):
        self.call("fetch", {})
        code, r = self.call("config", {"global": {"end": "playlist"}})
        self.assertEqual(code, 400)                       # needs a playlist
        self.call("config", {"global": {"end": "playlist", "end_playlist": "Main Show"}})
        self.fpp.playing = "Winner Reveal"                # run from its own playlist...
        self.call("play", {"mode": "auto"})
        self.assertTrue(self.wait(lambda: self.d.state == "playing"))
        self.fpp.playing = ""                             # ...which ends at once
        self.assertTrue(self.wait(lambda: self.d.state == "idle", 10))
        self.assertEqual(self.fpp.started, ["Main Show"])
        self.assertEqual(self.fpp.state["Matrix"], 0)
        self.assertTrue(self.stub.marquee_output and self.stub.scroller_output)
        self.call("config", {"global": {"end": "off"}})

    def test_playlists_on_main_show_player(self):
        """This player is a remote: playlists live on the main player."""
        show = FakeFPP(os.environ["WR_SHM_DIR"] + "-show", {}).start()
        os.makedirs(os.environ["WR_SHM_DIR"] + "-show", exist_ok=True)
        show.playlists = {"Main Show", "Winner Reveal", "Pre-Show"}
        self.fpp.playlists = set()                        # a remote has none
        try:
            self.assertEqual(self.call("config", {"global": {"show_host": "bad host!"}})[0], 400)
            self.call("config", {"global": {"show_host": show.host, "end": "playlist", "end_playlist": "Main Show"}})
            self.assertEqual(self.call("playlists")[1], ["Main Show", "Pre-Show", "Winner Reveal"])
            self.call("fetch", {})
            # Started the way the main player's URL command does it: POST with ?mode= and no body
            req = urllib.request.Request(self.api + "/play?mode=auto", data=b"", method="POST")
            with urllib.request.urlopen(req, timeout=5) as r:
                self.assertEqual(r.status, 200)
            self.assertTrue(self.wait(lambda: self.d.state != "idle"))
            self.assertTrue(self.wait(lambda: self.d.state == "idle", 10))
            self.assertEqual(show.started, ["Main Show"])
            self.assertEqual(self.fpp.started, [])
            # Hold: ends when the main player starts the show
            self.call("config", {"global": {"end": "hold"}})
            show.playing = ""
            self.call("play", {"mode": "auto"})
            self.assertTrue(self.wait(lambda: self.d.state == "waiting", 10))
            show.playing = "Main Show"
            self.assertTrue(self.wait(lambda: self.d.state == "idle", 4))
        finally:
            self.call("config", {"global": {"show_host": "", "end": "off"}})
            self.fpp.playlists = {"Main Show", "Winner Reveal"}
            show.stop()

    def test_winner_screen_ends_early_when_show_starts(self):
        self.call("fetch", {})
        self.call("config", {"sequence": {"winner": {"seconds": 30}}})
        try:
            self.call("play", {"mode": "auto"})
            self.assertTrue(self.wait(lambda: self.call("status")[1]["screen"] == "winner", 10))
            self.fpp.playing = "Main Show"                # the family presses the button
            self.assertTrue(self.wait(lambda: self.d.state == "idle", 4))
            self.assertEqual(self.fpp.state["Matrix"], 0)
            self.assertTrue(self.stub.scroller_output)
        finally:
            self.call("config", {"sequence": {"winner": {"seconds": 0.5}}})

    def test_after_turns_on_only_the_chosen_one(self):
        self.call("fetch", {})
        for after, marquee_before, want_marquee, want_scroller in (
                ("scroller", True, False, True),   # both were on: only Scroller comes back
                ("scroller", False, False, True),
                ("marquee", False, True, False),
                ("none", True, False, False),
                ("restore", True, True, True)):
            self.stub.marquee_output, self.stub.scroller_output = marquee_before, True
            self.call("config", {"global": {"after": after}})
            self.call("play", {"mode": "auto"})
            self.assertTrue(self.wait(lambda: self.d.state != "idle"))
            self.assertTrue(self.wait(lambda: self.d.state == "idle", 10))
            self.assertEqual((self.stub.marquee_output, self.stub.scroller_output), (want_marquee, want_scroller), after)
        self.assertEqual(self.call("config", {"global": {"after": "both"}})[0], 400)
        self.call("config", {"global": {"after": "restore"}})

    def test_stop_does_not_start_playlist(self):
        self.call("fetch", {})
        self.call("config", {"global": {"end": "playlist", "end_playlist": "Main Show"}})
        self.call("play", {"mode": "step"})
        self.assertTrue(self.wait(lambda: self.d.state == "waiting"))
        self.call("stop", {})
        self.assertTrue(self.wait(lambda: self.d.state == "idle"))
        time.sleep(0.3)
        self.assertEqual(self.fpp.started, [])
        self.call("config", {"global": {"end": "off"}})

    def test_held_winner_ends_when_show_starts(self):
        self.call("fetch", {})
        self.call("config", {"global": {"end": "hold"}})
        self.fpp.playing = "Winner Reveal"
        self.call("play", {"mode": "auto"})
        self.assertTrue(self.wait(lambda: self.d.state == "playing"))
        self.fpp.playing = ""
        self.assertTrue(self.wait(lambda: self.d.state == "waiting", 10))
        time.sleep(1.5)
        self.assertEqual(self.d.state, "waiting")         # nothing started: the winner stays up
        self.fpp.playing = "Main Show"                    # the winning family starts the show
        self.assertTrue(self.wait(lambda: self.d.state == "idle", 4))
        self.assertEqual(self.fpp.state["Matrix"], 0)
        self.assertTrue(self.stub.marquee_output and self.stub.scroller_output)

    def test_play_refused_without_lineup(self):
        self.call("lineup/clear", {})
        code, r = self.call("play", {"mode": "auto"})
        self.assertEqual(code, 400)
        self.assertIn("No families", r["error"])

    def test_preview(self):
        self.call("fetch", {})
        code, p = self.call("preview?w=192&h=96")
        self.assertEqual(code, 200)
        self.assertEqual([s["key"] for s in p["screens"]], ["intro", "third", "second", "total", "winner"])


    # ── test mode ──
    def test_test_mode_keeps_real_lineup_apart(self):
        _, real = self.call("fetch", {})
        code, r = self.call("testmode", {"test_mode": True})
        self.assertEqual((code, r), (200, {"test_mode": True}))
        _, lu = self.call("lineup")
        self.assertTrue(lu["test"])
        self.assertEqual(len(lu["places"]), 3)            # made-up families to start
        self.assertTrue(all(p["name"].endswith(" Family") and p["name"].split()[1] in wr.TEST_NAMES
                            for p in lu["places"]))
        self.call("config", {"global": {"test_randomize": False}})
        # Typed-in test names are saved to the test lineup only
        _, lu = self.call("lineup", {"rows": [{"name": "Grandma Test", "guess": 50}], "total": 49})
        self.assertEqual(lu["places"][0]["name"], "Grandma Test")
        # Fetch only checks the connection
        code, r = self.call("fetch", {})
        self.assertEqual(code, 200, r)
        self.assertIn("Connected", r["message"])
        self.assertEqual(r["lineup"]["places"][0]["name"], "Grandma Test")
        # Play uses the test names
        self.call("config", {"global": {"end": "hold"}})
        self.call("play", {"mode": "auto"})
        self.assertTrue(self.wait(lambda: self.d.state == "waiting", 10))
        self.call("stop", {})
        # Off again: the real lineup is untouched
        self.call("testmode", {"test_mode": False})
        _, lu = self.call("lineup")
        self.assertFalse(lu["test"])
        self.assertEqual(lu["rows"], real["lineup"]["rows"])
        # Back on: the test names were kept
        self.call("testmode", {"test_mode": "toggle"})
        self.assertEqual(self.call("lineup")[1]["places"][0]["name"], "Grandma Test")
        # Randomizing on play (the default) replaces them every time
        self.call("config", {"global": {"test_randomize": True, "end": "off"}})
        seen = set()
        for _ in range(3):
            code, r = self.call("play", {"mode": "auto"})
            self.assertEqual(code, 200, r)
            lu = self.call("lineup")[1]
            seen.add((lu["total"], tuple(x["name"] for x in lu["rows"])))
            self.call("stop", {})
            self.wait(lambda: self.d.state == "idle")
        self.assertEqual(len(seen), 3)
        self.assertNotIn("Grandma Test", str(seen))
        # The real lineup still untouched
        self.call("testmode", {"test_mode": False})
        self.assertEqual(self.call("lineup")[1]["rows"], real["lineup"]["rows"])
        # Random names only in test mode
        self.assertEqual(self.call("lineup/random", {})[0], 400)

    def test_test_mode_polls_feed(self):
        self.stub.feed = {"closed": False, "answer": None, "eligible_entries": 7, "standings": []}
        self.d.feed_check = {"at": None, "ok": None, "message": ""}
        self.call("testmode", {"test_mode": True})
        self.assertTrue(self.wait(lambda: self.d.feed_check.get("ok") is True, 5))
        st = self.call("status")[1]
        self.assertTrue(st["test_mode"])
        self.assertIn("7 eligible entries", st["feed_check"]["message"])
        self.assertIn("still open", st["feed_check"]["message"])
        # A wrong token shows up on the next poll
        self.call("config", {"feed": {"token": "wrong" * 10}})
        self.assertTrue(self.wait(lambda: self.d.feed_check.get("ok") is False, 5))
        self.assertIn("404", self.d.feed_check["message"])
        self.call("config", {"feed": {"token": TOKEN}})

    def test_check_connection_outside_test_mode(self):
        code, c = self.call("feed/check", {})
        self.assertEqual(code, 200)
        self.assertTrue(c["ok"])
        self.assertIn("4 families ready", c["message"])


class LineupTest(unittest.TestCase):
    def test_random_test_lineup(self):
        for _ in range(50):
            lu = wr.random_test_lineup()
            self.assertTrue(5000 <= lu["total"] <= 60000)
            self.assertEqual(len({r["name"] for r in lu["rows"]}), 5)
            self.assertEqual(len({r["guess"] for r in lu["rows"]}), 5)
            self.assertEqual(len(lineup_places(lu)), 3)

    def test_closest_present_first_ties_keep_order(self):
        lu = {"total": 100, "rows": [{"name": "A", "guess": 110}, {"name": "B", "guess": 90},
                                     {"name": "C", "guess": 100, "present": False}, {"name": "D", "guess": 105},
                                     {"name": "", "guess": 100}]}
        self.assertEqual([p["name"] for p in lineup_places(lu)], ["D", "A", "B"])

    def test_fewer_than_three(self):
        screens, problems = build_screens(wr.load_defaults(), {"total": 5, "rows": [{"name": "A", "guess": 4}]})
        self.assertEqual([s.key for s in screens], ["intro", "total", "winner"])
        self.assertEqual(problems, [])

    def test_clean_lineup(self):
        lu = wr.clean_lineup({"rows": [{"name": "  The   Smith  Family ", "guess": "12,345"}, {"name": "", "guess": ""}],
                              "total": "14,210"})
        self.assertEqual(lu["rows"], [{"name": "The Smith Family", "guess": 12345, "present": True}])
        self.assertEqual(lu["total"], 14210)


if __name__ == "__main__":
    unittest.main()
