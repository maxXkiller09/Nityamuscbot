import asyncio, datetime as dt, importlib.util, logging, os, sys, tempfile, time, types, unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "ShizuMusic", "utils")
def stub(name, **kw):
    m = types.ModuleType(name); m.__dict__.update(kw); sys.modules[name] = m; return m

class ClientError(Exception): pass
aiohttp = stub("aiohttp", ClientError=ClientError, ClientTimeout=lambda **k: k, TCPConnector=lambda **k: None, ClientSession=None)
class _AF:
    def __init__(self, path, mode): self.f = open(path, mode)
    async def __aenter__(self): return self
    async def __aexit__(self, *a): self.f.close()
    async def write(self, b): self.f.write(b)
stub("aiofiles", open=lambda p, m="rb": _AF(p, m))
KEY = "ShrutiBotsSECRETKEY123456"
cfg = stub("config", SHRUTI_API_URL="https://api.shrutibots.in", SHRUTI_API_KEY=KEY, SHRUTI_MODE="auto",
           SHRUTI_STREAM_TIMEOUT=30, OWNER_ID=1, DOWNLOAD_DIR=tempfile.mkdtemp())
pkg = stub("ShizuMusic"); pkg.__path__ = []
upkg = stub("ShizuMusic.utils"); upkg.__path__ = []
def load(name, f):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, f))
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m
upkg.mediacheck = load("ShizuMusic.utils.mediacheck", "mediacheck.py")
S = load("ShizuMusic.utils.shruti", "shruti.py")

class Content:
    def __init__(self, data): self.data = data
    async def iter_chunked(self, n):
        for i in range(0, len(self.data), n): yield self.data[i:i + n]

class Resp:
    def __init__(self, status=200, body=None, raw=b"", ctype="audio/mpeg", cd=None, length=None):
        self.status, self._body = status, body
        self.headers = {"Content-Type": "application/json" if body is not None else ctype}
        if cd: self.headers["Content-Disposition"] = cd
        self.content = Content(raw); self.content_length = len(raw) if length is None else length
    async def json(self, content_type=None):
        if self._body is None: raise ValueError("not json")
        return self._body
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False

class Session:
    closed = False
    def __init__(self): self.script, self.calls = [], []
    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        item = self.script.pop(0)
        if isinstance(item, Exception): raise item
        return item
SESS = Session(); aiohttp.ClientSession = lambda *a, **k: SESS

MP3 = b"ID3\x03\x00" + b"\x00" * 20000
def ok(raw=MP3, **kw): return Resp(200, None, raw, **kw)
def err(status, detail): return Resp(status, {"detail": detail})
def run(c):
    loop = asyncio.new_event_loop()
    try: return loop.run_until_complete(c)
    finally: loop.close()

class Base(unittest.TestCase):
    def setUp(self):
        SESS.script, SESS.calls = [], []; S._S.__init__(); S._session = None
        cfg.SHRUTI_API_KEY, cfg.SHRUTI_API_URL, cfg.SHRUTI_MODE = KEY, "https://api.shrutibots.in", "auto"
        self.tmp = tempfile.mkdtemp(); self.alerts = []
        async def nosleep(_): pass
        self._sleep, S.asyncio.sleep = S.asyncio.sleep, nosleep
        async def alert(kind, text, every=0): self.alerts.append(kind)
        self._alert, S._alert_owner = S._alert_owner, alert
    def tearDown(self): S.asyncio.sleep, S._alert_owner = self._sleep, self._alert
    def fetch(self, vid="dQw4w9WgXcQ", **kw): return run(S.fetch(vid, directory=self.tmp, **kw))

class Download(Base):
    def test_audio_download_uses_the_documented_request_and_saves_the_file(self):
        SESS.script = [ok(cd='attachment; filename="dQw4w9WgXcQ.mp3"')]
        path = self.fetch()
        url, params = SESS.calls[0]
        self.assertEqual(url, "https://api.shrutibots.in/download")
        self.assertEqual(params, {"url": "dQw4w9WgXcQ", "type": "audio", "api_key": KEY})
        self.assertEqual(os.path.basename(path), "dQw4w9WgXcQ.mp3"); self.assertEqual(open(path, "rb").read(), MP3)
        self.assertEqual(os.listdir(self.tmp), ["dQw4w9WgXcQ.mp3"]); self.assertEqual(S._S.used_today, 1)

    def test_video_download_asks_for_type_video(self):
        SESS.script = [ok(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 20000, ctype="video/mp4")]
        path = self.fetch(video=True); self.assertEqual(SESS.calls[0][1]["type"], "video"); self.assertTrue(path.endswith(".mp4"))

    def test_extension_comes_from_the_file_name_then_the_content_type(self):
        self.assertEqual(S.pick_ext('attachment; filename="x.m4a"', "audio/mpeg", False), "m4a")
        self.assertEqual(S.pick_ext("attachment; filename*=UTF-8''x.webm", None, False), "webm")
        self.assertEqual(S.pick_ext(None, "audio/mp4; charset=x", False), "m4a")
        self.assertEqual(S.pick_ext('attachment; filename="x.exe"', "audio/ogg", False), "opus")      # unknown extension is ignored
        self.assertEqual((S.pick_ext(None, None, False), S.pick_ext(None, None, True)), ("mp3", "mp4"))

    def test_only_youtube_ids_are_accepted_and_nothing_is_requested_otherwise(self):
        for bad in ("sv_AbC123", "short", "", "../../x", "x" * 12):
            with self.assertRaises(S.ShrutiError) as c: self.fetch(bad)
            self.assertEqual(c.exception.code, "not_youtube")
        self.assertEqual(SESS.calls, [])

    def test_bad_responses_leave_nothing_behind(self):
        cases = {"json with 200": ok(b'{"x":1}' * 5000, ctype="application/json"),
                 "html": ok(b"<html>" + b" " * 20000, ctype="audio/mpeg"),
                 "tiny": ok(b"ID3" + b"x" * 100), "truncated": ok(MP3, length=len(MP3) + 500)}
        for name, resp in cases.items():
            SESS.script = [resp, resp]; S._S.__init__()
            with self.assertRaises(S.ShrutiError, msg=name) as c: self.fetch()
            self.assertEqual(c.exception.code, "download_failed", name); self.assertEqual(os.listdir(self.tmp), [], name)

class KeyProtection(Base):
    """A wrong / missing key gets the server's IP blocked after ~20 requests in 10 s: never repeat one."""
    def test_missing_or_implausible_keys_send_nothing(self):
        for k in ("", "   ", "short", "PASTE_YOUR_KEY_HERE", "has space inside key 12345"):
            cfg.SHRUTI_API_KEY = k; S._S.__init__()
            self.assertFalse(S.configured(), k); self.assertFalse(S.available(), k)
            with self.assertRaises(S.ShrutiError): self.fetch()
        self.assertEqual(SESS.calls, [])

    def test_a_rejected_key_is_tried_exactly_once_then_the_engine_is_off_for_hours(self):
        SESS.script = [err(401, "API key required")] * 5
        with self.assertRaises(S.ShrutiError) as c: self.fetch()
        self.assertEqual(c.exception.code, "auth"); self.assertEqual(len(SESS.calls), 1)          # no retry
        self.assertGreater(S._S.disabled_until - time.time(), 5 * 3600); self.assertEqual(self.alerts, ["auth"])
        for _ in range(10):                                                                       # a burst of plays cannot hammer the API
            with self.assertRaises(S.ShrutiError): self.fetch()
        self.assertEqual(len(SESS.calls), 1)

    def test_403_pauses_for_hours_too_and_alerts(self):
        SESS.script = [err(403, "IP blocked")] * 3
        with self.assertRaises(S.ShrutiError) as c: self.fetch()
        self.assertEqual((c.exception.code, len(SESS.calls)), ("forbidden", 1)); self.assertFalse(S.available()); self.assertEqual(self.alerts, ["forbidden"])

    def test_the_key_never_appears_in_messages_or_logs(self):
        self.assertEqual(S._scrub(f"GET /download?url=x&api_key={KEY}&type=audio"), "GET /download?url=x&api_key=***&type=audio")
        self.assertNotIn(KEY, S._scrub(f"boom {KEY}")); self.assertEqual(S._scrub("no secret here"), "no secret here")
        SESS.script = [ClientError(f"Cannot connect to host x?api_key={KEY}")] * 2
        with self.assertRaises(S.ShrutiError) as c: self.fetch()
        self.assertNotIn(KEY, str(c.exception)); self.assertNotIn("api_key", str(c.exception))

    def test_the_old_domain_is_flagged_once(self):
        cfg.SHRUTI_API_URL = "https://api.shrutibots.site"; S._warned_old_domain = False
        records = []
        class H(logging.Handler):
            def emit(self, r): records.append(r.getMessage())
        h = H(); S.LOGGER.addHandler(h)
        try: S.base_url(); S.base_url()
        finally: S.LOGGER.removeHandler(h)
        self.assertEqual(len(records), 1); self.assertIn("api.shrutibots.in", records[0])

class QuotaAndRates(Base):
    def test_quota_answer_pauses_until_the_reset_and_stops_asking(self):
        SESS.script = [err(429, "Daily quota exhausted")] * 3
        with self.assertRaises(S.ShrutiError) as c: self.fetch()
        self.assertEqual(c.exception.code, "quota"); self.assertEqual(self.alerts, ["quota"])
        self.assertAlmostEqual(S._S.disabled_until - time.time(), S.seconds_until_quota_reset() + 60, delta=3)
        with self.assertRaises(S.ShrutiError) as c2: self.fetch()
        self.assertIn("quota", c2.exception.message); self.assertEqual(len(SESS.calls), 1)

    def test_reset_time_is_midnight_ist(self):
        t = lambda y, m, d, h, mi: dt.datetime(y, m, d, h, mi, tzinfo=dt.timezone.utc).timestamp()
        self.assertEqual(S.seconds_until_quota_reset(t(2026, 11, 28, 18, 29)), 60)          # 23:59 IST
        self.assertEqual(S.seconds_until_quota_reset(t(2026, 11, 28, 20, 0)), 81000)        # 01:30 IST -> 22.5 h
        self.assertEqual(S.seconds_until_quota_reset(t(2026, 11, 28, 18, 30)), 86400)       # exactly midnight -> next one

    def test_per_ip_rate_limit_pauses_five_minutes_plus(self):
        SESS.script = [err(429, "Too many requests")]
        with self.assertRaises(S.ShrutiError) as c: self.fetch()
        self.assertEqual(c.exception.code, "rate_limited"); self.assertTrue(300 <= S._S.disabled_until - time.time() <= 400)

    def test_a_server_error_is_retried_once_and_then_works(self):
        SESS.script = [err(500, "Download failed"), ok()]; self.fetch(); self.assertEqual(len(SESS.calls), 2)

    def test_a_persistent_server_error_gives_up_after_two_tries_without_pausing_the_engine(self):
        SESS.script = [err(500, "Download failed")] * 2
        with self.assertRaises(S.ShrutiError) as c: self.fetch()
        self.assertEqual((c.exception.code, len(SESS.calls)), ("download_failed", 2)); self.assertTrue(S.available())

    def test_repeated_server_errors_pause_briefly(self):
        for _ in range(2):
            SESS.script = [err(502, "bad gateway")] * 2
            with self.assertRaises(S.ShrutiError): self.fetch()
        self.assertFalse(S.available())

    def test_a_bad_video_id_is_not_retried_and_does_not_pause(self):
        SESS.script = [err(400, "Invalid video URL or ID")] * 2
        with self.assertRaises(S.ShrutiError) as c: self.fetch()
        self.assertEqual((c.exception.code, len(SESS.calls)), ("bad_id", 1)); self.assertTrue(S.available())

    def test_network_errors_are_retried_once(self):
        SESS.script = [ClientError("x"), ok()]; self.fetch(); self.assertEqual(len(SESS.calls), 2)
        SESS.script = [ClientError("x")] * 2
        with self.assertRaises(S.ShrutiError) as c: self.fetch()
        self.assertEqual(c.exception.code, "network")

class KeyCheckAndStatus(Base):
    def test_key_check_uses_the_free_autoplay_endpoint(self):
        SESS.script = [Resp(200, {"tracks": []})]
        self.assertEqual(run(S.check_key()), (True, "key accepted"))
        self.assertTrue(SESS.calls[0][0].endswith("/autoplay")); self.assertEqual(SESS.calls[0][1]["api_key"], KEY)

    def test_key_check_with_a_bad_key_is_one_request_and_pauses_the_engine(self):
        SESS.script = [err(401, "Invalid API key")] * 3
        ok_, msg = run(S.check_key()); self.assertFalse(ok_); self.assertIn("auth", msg)
        self.assertEqual(len(SESS.calls), 1); self.assertFalse(S.available())

    def test_key_check_without_a_key_sends_nothing(self):
        cfg.SHRUTI_API_KEY = ""; self.assertEqual(run(S.check_key()), (False, "SHRUTI_API_KEY is not set")); self.assertEqual(SESS.calls, [])

    def test_health_needs_no_key(self):
        SESS.script = [Resp(200, {"ok": True})]; self.assertEqual(run(S.health()), (True, "HTTP 200"))
        self.assertEqual(SESS.calls[0][1], {})

    def test_modes_and_status(self):
        S.set_mode("off"); self.assertFalse(S.available()); self.assertIn("switched off", S.status_lines()[0])
        S.set_mode("auto"); self.assertTrue(S.available()); self.assertIn("ready", S.status_lines()[0])
        S._pause(60, "test"); self.assertIn("paused", S.status_lines()[0]); S.set_mode("auto"); self.assertTrue(S.available())   # /api on clears a pause
        cfg.SHRUTI_API_KEY = ""; self.assertIn("not configured", S.status_lines()[0])
        self.assertNotIn(KEY, "\n".join(S.status_lines()))

if __name__ == "__main__":
    unittest.main()
