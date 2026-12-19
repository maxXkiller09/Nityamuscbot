import asyncio, importlib.util, os, sys, tempfile, time, types, unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "ShizuMusic", "utils")

# ── stub environment ──────────────────────────────────────────────────────────
class ClientError(Exception): pass
aiohttp = types.ModuleType("aiohttp")
aiohttp.ClientError = ClientError
aiohttp.ClientTimeout = lambda **k: k
aiohttp.TCPConnector = lambda **k: None
aiohttp.ClientSession = None   # set below
sys.modules["aiohttp"] = aiohttp

aiofiles = types.ModuleType("aiofiles")
class _AF:
    def __init__(self, path, mode): self.f = open(path, mode)
    async def __aenter__(self): return self
    async def __aexit__(self, *a): self.f.close()
    async def write(self, b): self.f.write(b)
aiofiles.open = lambda p, m="rb": _AF(p, m)
sys.modules["aiofiles"] = aiofiles

cfg = types.ModuleType("config")
cfg.MELODY_API_URL = "https://api.example.com"; cfg.MELODY_API_KEY = "KEY123"
cfg.MELODY_MODE = "auto"; cfg.MELODY_SEARCH = 1; cfg.MELODY_VIDEO_QUALITY = 360
cfg.MELODY_DOWNLOAD_TIMEOUT = 30; cfg.OWNER_ID = 1
cfg.DOWNLOAD_DIR = tempfile.mkdtemp()
sys.modules["config"] = cfg

_pkg = types.ModuleType("ShizuMusic"); _pkg.__path__ = []
_upkg = types.ModuleType("ShizuMusic.utils"); _upkg.__path__ = []
sys.modules["ShizuMusic"], sys.modules["ShizuMusic.utils"] = _pkg, _upkg
_mspec = importlib.util.spec_from_file_location("ShizuMusic.utils.mediacheck", os.path.join(ROOT, "mediacheck.py"))
_mc = importlib.util.module_from_spec(_mspec); sys.modules["ShizuMusic.utils.mediacheck"] = _mc; _mspec.loader.exec_module(_mc)
_upkg.mediacheck = _mc

spec = importlib.util.spec_from_file_location("melody", os.path.join(ROOT, "melody.py"))
M = importlib.util.module_from_spec(spec); sys.modules["melody"] = M; spec.loader.exec_module(M)

# ── fake HTTP layer (mirrors the real API envelope) ───────────────────────────
class Content:
    def __init__(self, data): self.data = data
    async def iter_chunked(self, n):
        for i in range(0, len(self.data), n): yield self.data[i:i + n]
    async def read(self, n): return self.data[:n]

class Resp:
    def __init__(self, status=200, body=None, headers=None, raw=b"", ctype="application/json", length=None):
        self.status, self._body, self.headers = status, body, dict(headers or {})
        self.headers.setdefault("Content-Type", ctype)
        self.content = Content(raw); self.content_length = len(raw) if length is None else length
    async def json(self, content_type=None):
        if self._body is None: raise ValueError("not json")
        return self._body
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False

class Session:
    closed = False
    def __init__(self, *a, **k): self.script, self.calls = [], []
    def get(self, url, **kw):
        self.calls.append((url, kw))
        item = self.script.pop(0)
        if isinstance(item, Exception): raise item
        return item
SESS = Session()
aiohttp.ClientSession = lambda *a, **k: SESS

def ok(data, left=99, limit=100):
    return Resp(200, {"ok": True, "data": data, "credits": {"cost": 1, "used": limit - left, "limit": limit, "left": left}},
                {"X-Credits-Left": str(left), "X-Credits-Limit": str(limit), "X-Plan": "Free"})
def fail(status, code, msg="x", **h):
    return Resp(status, {"ok": False, "error": {"code": code, "message": msg}}, h)

SONG = {"id": "sv_AbC123", "title": "Kesariya", "artist": "Arijit Singh", "duration": 268, "thumbnail": "http://t/x.jpg",
        "views": 5, "source": "jiosaavn", "url": "https://www.jiosaavn.com/song/x/AbC123", "youtube_url": None,
        "duration_text": "4:28",
        "audio": {"stream_url": "https://api.example.com/s/TOK", "download_url": "https://api.example.com/d/TOK",
                  "mime": "audio/mp4", "bitrate_kbps": 320, "filesize": 9000, "expires_in": 21600}}
AUDIO = b"A" * 20000

def run(c):
    loop = asyncio.new_event_loop()
    try: return loop.run_until_complete(c)
    finally: loop.close()

class Base(unittest.TestCase):
    def setUp(self):
        SESS.script, SESS.calls = [], []
        M._S.__init__(); M._playable.clear()
        cfg.MELODY_MODE = "auto"
        async def nosleep(_): pass
        self._sleep, M.asyncio.sleep = M.asyncio.sleep, nosleep
        self.tmp = tempfile.mkdtemp()
    def tearDown(self): M.asyncio.sleep = self._sleep

class IdTests(unittest.TestCase):
    def test_ids(self):
        self.assertTrue(M.is_saavn_id("sv_AbC123")); self.assertFalse(M.is_saavn_id("dQw4w9WgXcQ"))
        self.assertTrue(M.is_api_id("dQw4w9WgXcQ")); self.assertFalse(M.is_api_id("https://x"))
        url = M.saavn_page_url("sv_AbC123")
        self.assertEqual(M.id_from_url(url), "sv_AbC123")
        self.assertIsNone(M.id_from_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))
    def test_track(self):
        t = M.Track.from_api(SONG)
        self.assertEqual(t.bot_url, "https://www.jiosaavn.com/song/x/AbC123")
        self.assertEqual(t.display_title, "Kesariya - Arijit Singh")
        yt = M.Track.from_api({"id": "dQw4w9WgXcQ", "title": "A - B", "artist": "B", "duration": 10,
                               "youtube_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "url": "x"})
        self.assertEqual(yt.display_title, "A - B")            # artist already in title
        self.assertEqual(yt.bot_url, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    def test_ext(self):
        self.assertEqual((M.ext_for("audio/mp4", "a"), M.ext_for("audio/mpeg; x=1", "a"), M.ext_for("", "v"), M.ext_for("", "a")),
                         ("m4a", "mp3", "mp4", "m4a"))

class RequestTests(Base):
    def test_song_by_query_sends_key_and_caches(self):
        SESS.script = [ok(SONG)]
        p = run(M.resolve(query="kesariya"))
        url, kw = SESS.calls[0]
        self.assertEqual(url, "https://api.example.com/api/v1/song")
        self.assertEqual(kw["params"], {"q": "kesariya"}); self.assertEqual(kw["headers"]["X-API-Key"], "KEY123")
        self.assertEqual((p.track.id, p.stream_url), ("sv_AbC123", "https://api.example.com/s/TOK"))
        run(M.resolve(track_id="sv_AbC123"))                   # cached: no second HTTP call
        self.assertEqual(len(SESS.calls), 1)
        self.assertEqual((M._S.credits_left, M._S.credits_limit, M._S.plan), (99, 100, "Free"))

    def test_video_uses_quality_param(self):
        d = {**SONG, "id": "dQw4w9WgXcQ", "video": {"stream_url": "https://api.example.com/s/V", "mime": "video/mp4", "expires_in": 100}}
        SESS.script = [ok(d)]
        run(M.resolve(track_id="dQw4w9WgXcQ", video=True))
        self.assertTrue(SESS.calls[0][0].endswith("/api/v1/video")); self.assertEqual(SESS.calls[0][1]["params"]["quality"], 360)

    def test_429_honours_retry_after_then_succeeds(self):
        SESS.script = [fail(429, "rate_limited", **{"Retry-After": "2"}), ok(SONG)]
        self.assertEqual(run(M.resolve(query="x")).track.id, "sv_AbC123")

    def test_5xx_retried(self):
        SESS.script = [fail(502, "upstream_error"), ok(SONG)]
        self.assertEqual(run(M.resolve(query="x")).track.title, "Kesariya")

    def test_network_error_after_retries_pauses_after_three_calls(self):
        for _ in range(3):
            SESS.script = [ClientError(), ClientError(), ClientError()]
            with self.assertRaises(M.MelodyError) as c: run(M.resolve(query="x"))
            self.assertEqual(c.exception.code, "network")
        self.assertFalse(M.available())

    def test_invalid_key_pauses_30_min(self):
        SESS.script = [fail(401, "invalid_key", "This API key is not valid.")]
        with self.assertRaises(M.MelodyError) as c: run(M.resolve(query="x"))
        self.assertTrue(c.exception.is_auth); self.assertIn("owner", c.exception.user_text)
        self.assertFalse(M.available()); self.assertGreater(M._S.disabled_until - time.time(), 1700)

    def test_quota_exceeded_pauses_and_sets_zero(self):
        SESS.script = [fail(402, "quota_exceeded", "No credits left", **{"X-Credits-Left": "0", "X-Credits-Limit": "100"})]
        with self.assertRaises(M.MelodyError): run(M.resolve(query="x"))
        self.assertFalse(M.available()); self.assertEqual(M._S.credits_left, 0)

    def test_plan_required_blocks_video_only(self):
        SESS.script = [fail(403, "plan_required", "no video")]
        with self.assertRaises(M.MelodyError): run(M.resolve(track_id="dQw4w9WgXcQ", video=True))
        self.assertTrue(M.available("a")); self.assertFalse(M.available("v"))

    def test_not_configured_and_off(self):
        cfg.MELODY_API_KEY = ""
        try:
            self.assertFalse(M.configured()); self.assertFalse(M.available())
            with self.assertRaises(M.MelodyError): run(M.resolve(query="x"))
        finally: cfg.MELODY_API_KEY = "KEY123"
        M.set_mode("off"); self.assertFalse(M.available()); M.set_mode("auto"); self.assertTrue(M.available())

    def test_bad_response_shapes(self):
        SESS.script = [Resp(200, {"ok": True, "data": {"id": "x", "title": "t"}})]   # no audio block
        with self.assertRaises(M.MelodyError) as c: run(M.resolve(query="x"))
        self.assertEqual(c.exception.code, "bad_response")
        SESS.script = [Resp(200, None)]                                               # not JSON at all
        with self.assertRaises(M.MelodyError): run(M.resolve(query="y", use_cache=False))

    def test_low_credit_flag(self):
        SESS.script = [ok(SONG, left=4, limit=100)]
        run(M.resolve(query="x"))
        self.assertTrue(M._S.low_alerted)

    def test_search_many_drops_durationless(self):
        items = [{**SONG, "id": "sv_a111", "duration": None}, {**SONG, "id": "sv_b222"}]
        SESS.script = [ok({"query": "q", "count": 2, "results": items})]
        out = run(M.search_many("q", 5))
        self.assertEqual([t.id for t in out], ["sv_b222"])
        self.assertEqual(SESS.calls[0][1]["params"], {"q": "q", "limit": 5})

class DownloadTests(Base):
    def test_fetch_writes_atomically(self):
        SESS.script = [ok(SONG), Resp(200, None, raw=AUDIO, ctype="audio/mp4")]
        path = run(M.fetch("sv_AbC123", directory=self.tmp))
        self.assertTrue(path.endswith("sv_AbC123.m4a")); self.assertEqual(open(path, "rb").read(), AUDIO)
        self.assertEqual(os.listdir(self.tmp), ["sv_AbC123.m4a"])      # no .part left
        self.assertNotIn("headers", SESS.calls[1][1])                 # API key NOT sent to the stream URL

    def test_expired_link_is_re_resolved_once(self):
        SESS.script = [ok(SONG), Resp(403, None, ctype="text/plain"), ok(SONG), Resp(200, None, raw=AUDIO, ctype="audio/mp4")]
        self.assertTrue(os.path.isfile(run(M.fetch("sv_AbC123", directory=self.tmp))))
        self.assertEqual(sum(1 for u, _ in SESS.calls if u.endswith("/api/v1/song")), 2)

    def test_truncated_download_leaves_nothing(self):
        SESS.script = [ok(SONG), Resp(200, None, raw=AUDIO, ctype="audio/mp4", length=len(AUDIO) + 500)] * 2
        with self.assertRaises(M.MelodyError) as c: run(M.fetch("sv_AbC123", directory=self.tmp))
        self.assertEqual(c.exception.code, "stream_truncated"); self.assertEqual(os.listdir(self.tmp), [])

    def test_error_page_instead_of_audio_is_rejected(self):
        SESS.script = [ok(SONG), Resp(200, {"ok": False}, raw=b"{}" * 5000, ctype="application/json")]
        with self.assertRaises(M.MelodyError) as c: run(M.fetch("sv_AbC123", directory=self.tmp))
        self.assertEqual(c.exception.code, "stream_bad_type")

    def test_error_page_with_http_200_and_audio_content_type_is_rejected(self):
        # the exact "looks like a success but is not media" case behind the JSONDecodeError
        html = b"<html><body>Bad gateway</body></html>" + b" " * 20000
        SESS.script = [ok(SONG), Resp(200, None, raw=html, ctype="audio/mp4")] * 2
        with self.assertRaises(M.MelodyError) as c: run(M.fetch("sv_AbC123", directory=self.tmp))
        self.assertEqual(c.exception.code, "stream_bad_type"); self.assertIn("not media", c.exception.message)
        self.assertEqual(os.listdir(self.tmp), [])             # nothing left that could be reused

    def test_real_m4a_header_is_accepted(self):
        data = b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 20000
        SESS.script = [ok(SONG), Resp(200, None, raw=data, ctype="audio/mp4")]
        self.assertTrue(run(M.fetch("sv_AbC123", directory=self.tmp)).endswith(".m4a"))

    def test_tiny_file_rejected(self):
        SESS.script = [ok(SONG), Resp(200, None, raw=b"x" * 100, ctype="audio/mp4")] * 2
        with self.assertRaises(M.MelodyError): run(M.fetch("sv_AbC123", directory=self.tmp))
        self.assertEqual(os.listdir(self.tmp), [])

class SelfTest(Base):
    def test_happy_path(self):
        SESS.script = [Resp(200, {"ok": True, "service": "musics API"}),
                       ok({"plan": "Free", "left": 99, "quota": 100}),
                       ok({"query": "k", "count": 1, "results": [SONG]}),
                       ok(SONG), Resp(206, None, raw=AUDIO, ctype="audio/mp4")]
        steps = run(M.self_test())
        self.assertTrue(all(s for s, _ in steps), steps); self.assertEqual(len(steps), 5)

    def test_bad_key_is_reported_clearly(self):
        SESS.script = [Resp(200, {"ok": True, "service": "x"}), fail(401, "invalid_key", "This API key is not valid.")]
        steps = run(M.self_test())
        self.assertFalse(steps[-1][0]); self.assertIn("invalid_key", steps[-1][1])

class BaseUrlTests(Base):
    def _base(self, raw):
        old = cfg.MELODY_API_URL; cfg.MELODY_API_URL = raw
        try: return M.base_url()
        finally: cfg.MELODY_API_URL = old

    def test_trailing_api_paths_are_removed(self):
        for raw in ("https://a.herokuapp.com", "https://a.herokuapp.com/", "https://a.herokuapp.com/api",
                    "https://a.herokuapp.com/api/", "https://a.herokuapp.com/api/v1", "https://a.herokuapp.com/api/v1/",
                    "  https://a.herokuapp.com/api/v1  "):
            self.assertEqual(self._base(raw), "https://a.herokuapp.com", raw)
        self.assertEqual(self._base("https://host.com/sub/path"), "https://host.com/sub/path")

    def test_request_uses_the_normalised_url(self):
        old = cfg.MELODY_API_URL; cfg.MELODY_API_URL = "https://a.herokuapp.com/api/v1"
        try:
            SESS.script = [ok(SONG)]; run(M.resolve(query="x"))
        finally: cfg.MELODY_API_URL = old
        self.assertEqual(SESS.calls[0][0], "https://a.herokuapp.com/api/v1/song")

    def test_405_pauses_with_a_url_hint(self):
        SESS.script = [Resp(405, None)]
        with self.assertRaises(M.MelodyError) as c: run(M.resolve(query="x"))
        self.assertIn("MELODY_API_URL", c.exception.user_text)
        self.assertFalse(M.available())


class YoutubeBlocked(Base):
    def test_upstream_blocked_for_a_youtube_id_pauses_youtube_ids_only(self):
        SESS.script = [fail(502, "upstream_blocked", "The music source is rate-limiting this server.")] * 3
        with self.assertRaises(M.MelodyError) as c: run(M.resolve(track_id="dQw4w9WgXcQ"))
        self.assertEqual(c.exception.code, "upstream_blocked")
        self.assertFalse(M.available_for("dQw4w9WgXcQ")); self.assertTrue(M.available_for("sv_AbC123"))
        self.assertTrue(M.available_for(None)); self.assertTrue(M.available())

    def test_block_expires(self):
        M._S.yt_blocked_until = time.time() + 1; self.assertFalse(M.available_for("dQw4w9WgXcQ"))
        M._S.yt_blocked_until = time.time() - 1; self.assertTrue(M.available_for("dQw4w9WgXcQ"))

    def test_saavn_failures_do_not_start_the_youtube_block(self):
        SESS.script = [fail(502, "upstream_blocked")] * 3
        with self.assertRaises(M.MelodyError): run(M.resolve(track_id="sv_AbC123"))
        self.assertTrue(M.available_for("dQw4w9WgXcQ"))

    def test_text_queries_never_start_the_block(self):
        SESS.script = [fail(502, "upstream_blocked")] * 3
        with self.assertRaises(M.MelodyError): run(M.resolve(query="kesariya"))
        self.assertTrue(M.available_for("dQw4w9WgXcQ"))

    def test_respects_the_global_pause(self):
        M._pause(60, "test"); self.assertFalse(M.available_for("sv_AbC123"))


class Defaults(Base):
    def test_default_mode_is_auto_and_garbage_values_fall_back_to_it(self):
        saved = cfg.MELODY_MODE; del cfg.MELODY_MODE
        try:
            self.assertEqual(M.mode(), "auto")
            cfg.MELODY_MODE = "banana"; self.assertEqual(M.mode(), "auto")
            cfg.MELODY_MODE = "only"; self.assertEqual(M.mode(), "only")
        finally: cfg.MELODY_MODE = saved

    def test_shipped_config_points_at_the_new_shruti_domain_and_has_no_default_key(self):
        text = open(os.path.join(os.path.dirname(__file__), "..", "config.py"), encoding="utf-8").read()
        self.assertIn('"https://api.shrutibots.in"', text); self.assertNotIn('"https://api.shrutibots.site"', text)
        self.assertIn('os.environ.get("SHRUTI_API_KEY", "")', text); self.assertNotIn("ShrutiBots", text)
        self.assertIn('os.getenv("MELODY_MODE", "auto")', text); self.assertIn('os.getenv("YT_ENGINES", "shruti,melody")', text)
        self.assertIn('_int_env("YTDLP_FALLBACK", 0)', text)


if __name__ == "__main__":
    unittest.main()
