import asyncio, concurrent.futures, importlib.util, os, re, sys, tempfile, threading, time, types, unittest
from types import SimpleNamespace as NS

ROOT = os.path.join(os.path.dirname(__file__), "..", "ShizuMusic")
def stub(name, **kw):
    m = types.ModuleType(name); m.__dict__.update(kw); sys.modules[name] = m; return m

# ── flask / werkzeug / requests / config stubs ───────────────────────────────
class HTTPException(Exception):
    code = 500; description = ""
stub("werkzeug"); stub("werkzeug.exceptions", HTTPException=HTTPException)
class BP:
    def __init__(self, *a, **k): pass
    def _d(self, *a, **k): return lambda fn: fn
    get = post = route = errorhandler = _d
def abort(code, msg=""):
    e = HTTPException(msg); e.code = code; raise e
class Redirect:
    def __init__(self, url, code): self.url, self.code, self.headers = url, code, {}
REQ = NS(args={}, headers={}, path="/api/audio/x")
stub("flask", Blueprint=BP, Response=lambda *a, **k: ("resp", a, k), abort=abort,
     jsonify=lambda *a, **k: ("json", k), request=REQ, redirect=lambda url, code=302: Redirect(url, code),
     send_file=lambda p, **k: ("file", p), send_from_directory=lambda *a, **k: ("static", a))
stub("requests", get=lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
DL = tempfile.mkdtemp()
stub("config", BOT_TOKEN="1:A", DOWNLOAD_DIR=DL, SHRUTI_API_URL="https://shruti.invalid", SHRUTI_API_KEY="KEY")

# ── bot-side stubs the routes import lazily ──────────────────────────────────
class MelodyError(Exception):
    def __init__(self, code, msg="", user_text=None):
        super().__init__(code); self.code = code; self.message = msg; self.user_text = user_text or code
    is_auth = False
STATE = {"available": True, "mode": "auto"}
SV = re.compile(r"^sv_[\w-]{3,40}$"); SVURL = re.compile(r"jiosaavn\.com/song/[^/?#]+/([\w-]{3,40})")
class FakeMelody:
    MelodyError = MelodyError
    available = staticmethod(lambda kind="a": STATE["available"])
    mode = staticmethod(lambda: STATE["mode"])
    configured = staticmethod(lambda: True)
    status_lines = staticmethod(lambda: ["State: ready"])
    is_saavn_id = staticmethod(lambda v: bool(SV.match(v or "")))
    id_from_url = staticmethod(lambda u: ("sv_" + SVURL.search(u).group(1)) if SVURL.search(u or "") else None)
    calls = []
    @classmethod
    async def quick_track(cls, q): cls.calls.append(("quick", q)); return cls.result
    @classmethod
    async def search_many(cls, q, n): cls.calls.append(("many", q)); return []
    @classmethod
    async def resolve(cls, track_id=None, query=None, **k):
        cls.calls.append(("resolve", track_id)); return NS(stream_url=f"https://api.example.com/s/{track_id}")
pkg = stub("ShizuMusic"); pkg.__path__ = [ROOT]
upkg = stub("ShizuMusic.utils"); upkg.__path__ = [os.path.join(ROOT, "utils")]
upkg.melody = FakeMelody; sys.modules["ShizuMusic.utils.melody"] = FakeMelody
async def resolve_stream(url, video=False): raise AssertionError("the mini app must not download any more")
stub("ShizuMusic.utils.youtube", resolve_stream=resolve_stream, search_yt_many=None)
stub("ShizuMusic.utils.db", get_db=lambda: None)

spec = importlib.util.spec_from_file_location("ShizuMusic.miniapp", os.path.join(ROOT, "miniapp", "__init__.py"),
                                              submodule_search_locations=[os.path.join(ROOT, "miniapp")])
M = importlib.util.module_from_spec(spec); sys.modules["ShizuMusic.miniapp"] = M; spec.loader.exec_module(M)
R = sys.modules["ShizuMusic.miniapp.resolver"]

LOOP = asyncio.new_event_loop(); threading.Thread(target=LOOP.run_forever, daemon=True).start(); M.LOOP = LOOP
VID = "dQw4w9WgXcQ"; SVID = "sv_AbC123"
def T(title, artist="Arijit Singh", dur=268, id="sv_AbC123"):
    return NS(id=id, title=title, artist=artist, duration=dur, display_title=f"{title} - {artist}", bot_url=f"https://www.jiosaavn.com/song/x/{id[3:]}")
def audio(vid=VID): return M.audio.__wrapped__(1, vid)
def clear_dl():
    for f in os.listdir(DL):
        p = os.path.join(DL, f)
        if os.path.isfile(p): os.remove(p)
start_real = M.start_link_job

class Base(unittest.TestCase):
    def setUp(self):
        clear_dl(); M._ajobs.clear(); M._links.clear(); M._jobs.clear(); M._failed.clear(); R._META.clear(); FakeMelody.calls.clear()
        R._MATCH.clear(); R._match_pending.clear(); R.configure(None, None, None, None)
        STATE.update(available=True, mode="auto"); REQ.args = {}; M.start_link_job = start_real
        FakeMelody.result = T("Kesariya"); R.remember(VID, "Kesariya", "Arijit Singh", 268)
        M.shruti_ok = lambda: False

class Audio(Base):
    def test_cached_file_is_served_without_touching_the_api(self):
        p = os.path.join(DL, f"{VID}.m4a"); open(p, "wb").write(b"x" * 50)
        self.assertEqual(audio(), ("file", os.path.abspath(p))); self.assertEqual(FakeMelody.calls, [])

    def test_youtube_song_redirects_the_browser_to_the_matching_api_stream(self):
        r = audio()
        self.assertEqual((r.code, r.url), (302, "https://api.example.com/s/sv_AbC123"))
        self.assertIn("private", r.headers["Cache-Control"])
        self.assertEqual(FakeMelody.calls[0], ("quick", "Kesariya Arijit Singh"))          # ONE search call, nothing downloaded

    def test_saavn_id_from_search_plays_directly_without_matching(self):
        r = audio(SVID); self.assertEqual((r.code, r.url), (302, "https://api.example.com/s/sv_AbC123"))
        self.assertEqual(FakeMelody.calls, [("resolve", SVID)])

    def test_link_is_cached_so_replays_and_status_polls_cost_nothing(self):
        audio(); n = len(FakeMelody.calls); audio(); audio()
        self.assertEqual(len(FakeMelody.calls), n)
        self.assertEqual(M.status.__wrapped__(1, VID)[1]["cached"], True)

    def test_expired_link_is_looked_up_again(self):
        audio(); M._links[VID] = (M._links[VID][0], 0); M._ajobs.clear(); n = len(FakeMelody.calls)
        audio(); self.assertGreater(len(FakeMelody.calls), n)

    def test_metadata_survives_when_the_song_was_never_listed_this_session(self):
        R._META.clear(); R.configure(load=lambda vid: {"t": "Kesariya", "a": "Arijit Singh", "d": 268})
        try: self.assertEqual(audio().code, 302)
        finally: R.configure(None, None)

    def test_slow_lookup_answers_503_preparing_so_the_app_retries(self):
        class Slow:
            def result(self, t): raise concurrent.futures.TimeoutError()
        M.start_link_job = lambda vid: Slow()
        self.assertEqual(audio(), (("json", {"error": "preparing"}), 503))

    def test_no_match_falls_back_to_the_older_sources_in_auto_mode(self):
        FakeMelody.result = T("Totally Different", "Nobody", 100, "sv_zzzzzz1")
        fallback = os.path.join(DL, "fallback.mp3"); open(fallback, "wb").write(b"x" * 20)
        M.start_job = lambda vid: NS(result=lambda t: fallback, done=lambda: True, exception=lambda: None)
        self.assertEqual(audio(), ("file", os.path.abspath(fallback)))

    def test_only_mode_returns_a_clear_error_instead_of_falling_back(self):
        STATE["mode"] = "only"; FakeMelody.result = T("Totally Different", "Nobody", 100, "sv_zzzzzz1")
        (kind, body), status = audio(); self.assertEqual((kind, status), ("json", 404)); self.assertIn("not available in the music API", body["error"])

    def test_paused_api_uses_the_old_flow_untouched(self):
        STATE["available"] = False
        fallback = os.path.join(DL, "old.mp3"); open(fallback, "wb").write(b"x" * 20)
        M.start_job = lambda vid: NS(result=lambda t: fallback, done=lambda: True, exception=lambda: None)
        self.assertEqual(audio(), ("file", os.path.abspath(fallback))); self.assertEqual(FakeMelody.calls, [])

    def test_quota_error_in_only_mode_is_shown_to_the_user(self):
        STATE["mode"] = "only"
        async def boom(q): raise MelodyError("quota_exceeded", user_text="music API credits are used up")
        orig, FakeMelody.quick_track = FakeMelody.quick_track, staticmethod(boom)
        try: (_, body), status = audio(); self.assertEqual((body["error"], status), ("music API credits are used up", 503))
        finally: FakeMelody.quick_track = orig

    def test_invalid_ids_are_rejected_valid_ones_accepted(self):
        for bad in ("short", "sv_", "sv_a", "../../etc/passwd", "x" * 12):
            with self.assertRaises(HTTPException): audio(bad)
        self.assertTrue(M.VID.match(SVID) and M.VID.match(VID))

class PrepAndDiag(Base):
    def test_prep_resolves_the_link_in_the_background(self):
        started = []
        M.start_link_job = lambda vid: started.append(vid); M.ensure_dl = lambda vid: started.append("SHRUTI")
        M.prep.__wrapped__(1, VID); self.assertEqual(started, [VID])
    def test_diag_reports_the_music_api(self):
        self.assertEqual(M.diag()[1]["music_api"]["mode"], "auto")

class Songs(Base):
    SAAVN = "https://www.jiosaavn.com/song/x/AbC123"
    COVER = "https://c.saavncdn.com/123/Kesariya-500x500.jpg"
    def test_api_search_results_become_mini_app_songs_with_cover_and_clean_title(self):
        o = M.norm({"url": self.SAAVN, "title": "Kesariya - Arijit Singh", "channel": "Arijit Singh", "duration_seconds": 268, "thumbnail": self.COVER})
        self.assertEqual(o, {"id": "sv_AbC123", "t": "Kesariya", "a": "Arijit Singh", "d": 268, "c": self.COVER})
        self.assertEqual(R.lookup("sv_AbC123")["t"], "Kesariya")

    def test_title_and_artist_are_not_swapped_for_api_tracks(self):
        o = M.norm({"url": self.SAAVN, "title": "Tum Hi Ho", "channel": "", "duration_seconds": 262, "thumbnail": ""})
        self.assertEqual((o["t"], o["a"]), ("Tum Hi Ho", "")); self.assertNotIn("c", o)

    def test_untrusted_cover_hosts_are_dropped(self):
        o = M.norm({"url": self.SAAVN, "title": "x - y", "channel": "y", "duration_seconds": 1, "thumbnail": "https://evil.example.com/a.jpg"})
        self.assertNotIn("c", o)
        c = M.clean_song({"id": "sv_AbC123", "t": "x", "a": "y", "d": 3, "c": self.COVER}); self.assertEqual(c["c"], self.COVER)
        self.assertNotIn("c", M.clean_song({"id": "sv_AbC123", "t": "x", "c": "https://evil.example.com/a.jpg"}))

    def test_youtube_results_still_work(self):
        o = M.norm({"url": "https://youtu.be/aaaaaaaaaaa", "title": "Tum Hi Ho (Official Video)", "channel": "Arijit Singh - Topic", "duration_seconds": 262})
        self.assertEqual((o["id"], o["t"]), ("aaaaaaaaaaa", "Tum Hi Ho")); self.assertEqual(R.lookup("aaaaaaaaaaa")["t"], "Tum Hi Ho")

    def test_clean_song_remembers_for_later_playback(self):
        M.clean_song({"id": "bbbbbbbbbbb", "t": "Kesariya", "a": "Arijit Singh", "d": 268}); self.assertEqual(R.lookup("bbbbbbbbbbb")["d"], 268)

    def test_saavn_image_host_is_allowed_in_the_image_proxy_without_google_sizing_suffix(self):
        self.assertTrue(M._IMG_OK.match(self.COVER)); self.assertFalse(M._IMG_OK.match("https://evil.example.com/a.jpg"))


class FailuresAreRemembered(Base):
    """The front end retries a failing song up to 10 times; that must not cost 10 searches."""
    def setUp(self):
        super().setUp(); STATE["mode"] = "only"
        FakeMelody.result = T("Totally Different", "Nobody", 100, "sv_zzzzzz1")       # nothing matches

    def test_ten_retries_cost_one_attempt(self):
        results = [audio() for _ in range(10)]
        for (kind, body), status in results: self.assertEqual((kind, status, body["failed"]), ("json", 404, True))     # 404: not in the API
        quick = [c for c in FakeMelody.calls if c[0] == "quick"]; self.assertEqual(len(quick), 1)
        self.assertLessEqual(len(FakeMelody.calls), 4)                              # 1 quick + the search fallbacks, ONCE

    def test_status_tells_the_player_to_skip(self):
        audio(); body = M.status.__wrapped__(1, VID)[1] if isinstance(M.status.__wrapped__(1, VID), tuple) else M.status.__wrapped__(1, VID)
        payload = body if isinstance(body, dict) else body
        self.assertTrue(payload["failed"]); self.assertIn("not available in the music API", payload["msg"])

    def test_auto_mode_does_not_repeat_the_api_attempt_but_still_uses_the_old_flow(self):
        STATE["mode"] = "auto"; fallback = os.path.join(DL, "fb.mp3"); open(fallback, "wb").write(b"x" * 20)
        M.start_job = lambda vid: NS(result=lambda t: fallback, done=lambda: True, exception=lambda: None)
        for _ in range(3): self.assertEqual(audio(), ("file", os.path.abspath(fallback)))
        self.assertEqual(len([c for c in FakeMelody.calls if c[0] == "quick"]), 1)

    def test_not_found_is_remembered_for_hours_but_credit_or_key_problems_only_briefly(self):
        audio(); self.assertGreater(M._failed[VID][1] - time.time(), 5 * 3600)
        M._failed.clear()
        for code, limit in (("quota_exceeded", 130), ("invalid_key", 130), ("network", 30), ("upstream_blocked", 30)):
            self.assertLessEqual(M._failure_ttl(MelodyError(code)), limit, code)

    def test_a_short_failure_expires_and_the_song_is_tried_again(self):
        async def boom(q): raise MelodyError("quota_exceeded", user_text="music API credits are used up")
        orig, FakeMelody.quick_track = FakeMelody.quick_track, staticmethod(boom)
        try:
            (_, body), status = audio(); self.assertEqual(body["error"], "music API credits are used up")
            n = len(FakeMelody.calls); audio(); self.assertEqual(len(FakeMelody.calls), n)           # remembered
            M._failed[VID] = (M._failed[VID][0], time.time() - 1)                                    # time passes
        finally: FakeMelody.quick_track = orig
        FakeMelody.result = T("Kesariya"); self.assertEqual(audio().code, 302)                        # credits are back -> plays

    def test_paused_api_in_api_only_mode_answers_at_once_and_never_runs_the_old_downloader(self):
        STATE["available"] = False; started = []
        M.start_job = lambda vid: started.append(vid); M.ensure_dl = lambda vid: started.append("shruti")
        FakeMelody._S = NS(reason="credits exhausted")
        (kind, body), status = audio()
        self.assertEqual((kind, status), ("json", 503)); self.assertIn("credits exhausted", body["error"])
        self.assertEqual(started, []); self.assertEqual(FakeMelody.calls, [])

    def test_prep_does_not_start_work_for_a_song_that_just_failed(self):
        audio(); n = len(FakeMelody.calls); started = []
        M.start_link_job = lambda vid: started.append(vid); M.prep.__wrapped__(1, VID)
        self.assertEqual(started, []); self.assertEqual(len(FakeMelody.calls), n)

class MatchesArePersistent(Base):
    def test_a_matched_song_is_never_matched_again(self):
        self.assertEqual(audio().code, 302); self.assertEqual(R.lookup_match(VID), "sv_AbC123")
        M._links.clear(); M._ajobs.clear(); FakeMelody.calls.clear()                  # "Heroku restarted" (link cache gone)
        r = audio(); self.assertEqual((r.code, r.url), (302, "https://api.example.com/s/sv_AbC123"))
        self.assertEqual(FakeMelody.calls, [("resolve", "sv_AbC123")])                 # ONE call: no search, no matching

    def test_a_saved_match_needs_no_title(self):
        R.remember_match(VID, "sv_Saved01"); R._META.clear()
        r = audio(); self.assertEqual(r.url, "https://api.example.com/s/sv_Saved01"); self.assertEqual(FakeMelody.calls, [("resolve", "sv_Saved01")])

    def test_a_stale_saved_match_is_dropped_and_the_song_is_matched_again(self):
        R.remember_match(VID, "sv_Old0001")
        orig = FakeMelody.resolve.__func__
        async def flaky(cls, track_id=None, query=None, **k):
            if track_id == "sv_Old0001": raise MelodyError("not_found")
            return await orig(cls, track_id=track_id, query=query, **k)
        FakeMelody.resolve = classmethod(flaky)
        try: r = audio()
        finally: FakeMelody.resolve = classmethod(orig)
        self.assertEqual(r.code, 302); self.assertEqual(R.lookup_match(VID), "sv_AbC123")

    def test_matches_are_saved_to_and_loaded_from_the_database(self):
        saved = {}
        R.configure(match_save=lambda items: saved.update({k: v for k, v in items}), match_load=lambda vid: saved.get(vid))
        R._flusher_started = True
        audio(); R.flush_now(); self.assertEqual(saved[VID], "sv_AbC123")
        R._MATCH.clear(); self.assertEqual(R.lookup_match(VID), "sv_AbC123")            # restart: read back from the DB

if __name__ == "__main__":
    unittest.main()
