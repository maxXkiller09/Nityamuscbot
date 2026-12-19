import asyncio, importlib.util, logging, os, sys, time, types, unittest
from types import SimpleNamespace as NS

ROOT = os.path.join(os.path.dirname(__file__), "..", "ShizuMusic")

class Auto(types.ModuleType):
    """A module whose every attribute is a harmless class (for imports the test does not care about)."""
    def __getattr__(self, name):
        if name.startswith("__"): raise AttributeError(name)
        cls = type(name, (), {"__init__": lambda self, *a, **k: None, "__getattr__": lambda self, n: (lambda *a, **k: None)})
        setattr(self, name, cls); return cls
def auto(name, **kw):
    m = Auto(name); m.__path__ = []; m.__dict__.update(kw); sys.modules[name] = m; return m

class TelegramServerError(Exception): pass
class FloodWait(Exception): value = 1
class MessageNotModified(Exception): pass
class NoActiveGroupCall(Exception): pass
auto("ntgcalls", TelegramServerError=TelegramServerError)
auto("pyrogram"); auto("pyrogram.enums", ParseMode=NS(HTML="html"))
auto("pyrogram.errors", FloodWait=FloodWait, MessageNotModified=MessageNotModified)
auto("pyrogram.raw"); auto("pyrogram.raw.functions"); auto("pyrogram.raw.functions.phone"); auto("pyrogram.types")
auto("pytgcalls"); auto("pytgcalls.exceptions", NoActiveGroupCall=NoActiveGroupCall); auto("pytgcalls.types")
auto("config")
pkg = auto("ShizuMusic", LOGGER=logging.getLogger("t"), assistant=NS(), bot=NS(), call_py=NS())
pkg.__path__ = [ROOT]
for name in ("core", "utils", "modules"):
    m = auto(f"ShizuMusic.{name}"); m.__path__ = []
for name in ("core.queue", "utils.buttons", "utils.formatters", "utils.media", "utils.thumbnail", "utils.ui",
             "utils.youtube", "utils.history_db", "database"):
    auto(f"ShizuMusic.{name}")
_ms = importlib.util.spec_from_file_location("ShizuMusic.utils.mediacheck", os.path.join(ROOT, "utils", "mediacheck.py"))
MC = importlib.util.module_from_spec(_ms); sys.modules["ShizuMusic.utils.mediacheck"] = MC; _ms.loader.exec_module(MC)
async def _file_problem(path): return False, "ffprobe says no"
MC.probe = _file_problem
ENVFIX = auto("ShizuMusic.utils.envfix")
sys.modules["ShizuMusic.utils"].rich = auto("ShizuMusic.utils.rich")
sys.modules["ShizuMusic.utils"].screens = auto("ShizuMusic.utils.screens")

spec = importlib.util.spec_from_file_location("ShizuMusic.core.player", os.path.join(ROOT, "core", "player.py"))
P = importlib.util.module_from_spec(spec); sys.modules["ShizuMusic.core.player"] = P; spec.loader.exec_module(P)

def run(c):
    loop = asyncio.new_event_loop()
    try: return loop.run_until_complete(c)
    finally:
        loop.run_until_complete(asyncio.sleep(0.05)); loop.close()

class Msg:
    def __init__(self, name): self.name = name
    def __repr__(self): return f"<{self.name}>"

class Base(unittest.TestCase):
    STREAM_DELAY = 0.30
    POST_DELAY = 0.30
    def setUp(self):
        self.log = []; self.t0 = None; self.stream_results = [("ok", None)]; self.deleted = []; self.notified = []
        self.post_msg = Msg("post")
        P._player_messages.clear(); self.song = {"url": "https://www.jiosaavn.com/song/x/AbC123", "title": "Kesariya", "id": "s1"}
        async def start_stream(chat_id, path, is_video):
            self.log.append(("stream_start", time.time() - self.t0, path)); await asyncio.sleep(self.STREAM_DELAY)
            return self.stream_results.pop(0)
        async def rich_post(chat_id, song, banner, video):
            self.log.append(("post_start", time.time() - self.t0, banner, video)); await asyncio.sleep(self.POST_DELAY)
            return self.rich_result if hasattr(self, "rich_result") else self.post_msg
        async def classic(*a, **k): self.log.append(("classic_post",)); return Msg("classic")
        async def safe_delete(m): self.deleted.append(m)
        async def notify(chat_id, text): self.notified.append(text)
        async def banner(song, label): return "/tmp/banner.jpg"
        async def resolve_fast(url): self.log.append(("fast", url)); return "https://api.example.com/s/TOK"
        async def resolve_stream(url, video=False): self.log.append(("full", url, video)); return "/dl/x.m4a"
        async def post_player(*a, **k): self.log.append(("post_player_refresh",))
        async def noop(*a, **k): return None
        self.popped = []
        P.short = lambda t, n=None: t
        P._start_stream, P._rich_player_post, P._send_post = start_stream, rich_post, classic
        P._safe_delete, P._notify, P.get_banner = safe_delete, notify, banner
        P.resolve_fast, P.resolve_stream, P._post_player = resolve_fast, resolve_stream, post_player
        P.pop_current = lambda chat_id: self.popped.append(chat_id)
        P.set_position = lambda *a, **k: None
        P._start_progress = lambda chat_id, m: self.log.append(("progress", m))
        P._preload_next = lambda chat_id: None
        P.refresh_queue_posts = noop; P._log_now_playing = lambda *a: None; P._record_stats = lambda *a: None
        P._caption = lambda *a: "caption"; P.build_kb = lambda *a: None
        P.pick_player_video = lambda: None; P.has_rich_file_id = lambda v: True
        P.kick_warm = lambda v: self.log.append(("warm", v)); P._rich_on = lambda: True; P._effects_on = lambda chat_id: False
        P.purge_media = lambda url, video=False: self.log.append(("purge", url))
        MC.probe = _file_problem; P._heal_state.update(at=0.0, ok=False); P._ffmpeg_alerted["at"] = 0.0

    def play(self, replay=False, status_msg=None):
        self.t0 = time.time()
        return run(P._play_one(-100, self.song, status_msg, replay))
    def names(self): return [e[0] for e in self.log]

class Speed(Base):
    def test_player_post_is_built_while_the_stream_starts_not_after_it(self):
        t = time.time(); self.assertEqual(self.play(), "ok"); took = time.time() - t
        post = next(e for e in self.log if e[0] == "post_start"); stream = next(e for e in self.log if e[0] == "stream_start")
        self.assertLess(post[1], 0.15)                                   # post begins immediately...
        self.assertLess(abs(post[1] - stream[1]), 0.15)                  # ...together with the stream start
        self.assertLess(took, 0.30 + 0.30 - 0.1)                         # NOT stream-time + post-time (0.6 s) like before

    def test_music_api_stream_url_is_played_directly(self):
        self.play(); self.assertEqual(self.log[0], ("fast", self.song["url"]))
        self.assertEqual(next(e for e in self.log if e[0] == "stream_start")[2], "https://api.example.com/s/TOK")

    def test_fast_start_can_be_switched_off(self):
        P.config.FAST_START = 0
        try: self.play(); self.assertEqual(self.log[0][0], "full")
        finally: P.config.FAST_START = 1

    def test_effects_and_video_still_use_the_full_download(self):
        P._effects_on = lambda c: True; self.play(); self.assertEqual(self.log[0][0], "full")
        self.setUp(); self.song["video"] = True; self.play(); self.assertEqual(self.log[0], ("full", self.song["url"], True))

class PostLifecycle(Base):
    def test_post_is_registered_and_old_messages_are_removed(self):
        old, status, queued = Msg("old"), Msg("status"), Msg("queued")
        P._player_messages[-100] = old; self.song["queue_msg"] = queued
        self.play(status_msg=status)
        self.assertIs(P._player_messages[-100], self.post_msg)
        self.assertEqual(set(map(repr, self.deleted)), {"<old>", "<status>", "<queued>"}); self.assertIn("progress", self.names())

    def test_when_the_stream_fails_the_already_sent_post_is_deleted(self):
        self.stream_results = [("skip", "<b>boom</b>")]
        self.assertEqual(self.play(), "skip")
        self.assertEqual(self.deleted, [self.post_msg]); self.assertEqual(self.notified, ["<b>boom</b>"]); self.assertEqual(self.popped, [-100])
        self.assertNotIn(-100, P._player_messages); self.assertNotIn("progress", self.names())

    def test_abort_status_also_cleans_up(self):
        self.stream_results = [("abort", None)]
        self.assertEqual(self.play(), "abort"); self.assertEqual(self.deleted, [self.post_msg]); self.assertEqual(self.popped, [])

    def test_rich_failure_falls_back_to_the_classic_post(self):
        self.rich_result = None; self.play(); self.assertIn("classic_post", self.names())
        self.assertEqual(repr(P._player_messages[-100]), "<classic>")

    def test_no_post_at_all_still_leaves_playback_running(self):
        async def none_post(*a): return None
        P._rich_player_post = none_post
        async def none_classic(*a, **k): return None
        P._send_post = none_classic
        self.assertEqual(self.play(), "ok"); self.assertNotIn(-100, P._player_messages)

    def test_loop_repeat_refreshes_instead_of_posting(self):
        self.play(replay=True); self.assertNotIn("post_start", self.names()); self.assertIn("post_player_refresh", self.names())

class Failures(Base):
    def test_download_failure_skips_without_posting(self):
        async def boom(url): raise RuntimeError("no stream")
        P.resolve_fast = boom
        self.assertEqual(self.play(), "skip"); self.assertNotIn("post_start", self.names()); self.assertEqual(self.popped, [-100]); self.assertTrue(self.notified)

    def test_unreadable_file_is_purged_refetched_and_retried_keeping_the_same_post(self):
        self.stream_results = [("badfile", None), ("ok", None)]
        self.assertEqual(self.play(), "ok")
        self.assertIn(("purge", self.song["url"]), self.log); self.assertEqual(self.names().count("post_start"), 1)
        self.assertIs(P._player_messages[-100], self.post_msg)

    def test_still_unreadable_after_retry_is_skipped_and_the_post_removed(self):
        self.stream_results = [("badfile", None), ("badfile", None)]
        self.assertEqual(self.play(), "skip"); self.assertEqual(self.deleted, [self.post_msg]); self.assertIn("ffprobe says no", self.notified[0])

    def test_missing_url_is_skipped(self):
        self.song = {"title": "x"}; self.assertEqual(self.play(), "skip"); self.assertEqual(self.popped, [-100])

class MediaChoice(Base):
    def test_video_that_is_not_uploaded_yet_is_replaced_by_the_banner_and_warmed_in_the_background(self):
        P.pick_player_video = lambda: "/v/a.mp4"; P.has_rich_file_id = lambda v: False
        self.play(); post = next(e for e in self.log if e[0] == "post_start")
        self.assertIn(("warm", "/v/a.mp4"), self.log); self.assertEqual((post[2], post[3]), ("/tmp/banner.jpg", None))

    def test_warmed_video_is_used_and_no_banner_is_generated(self):
        P.pick_player_video = lambda: "/v/a.mp4"; P.has_rich_file_id = lambda v: True
        self.play(); post = next(e for e in self.log if e[0] == "post_start")
        self.assertEqual((post[2], post[3]), (None, "/v/a.mp4")); self.assertNotIn("warm", self.names())

    def test_rich_off_leaves_the_classic_video_path_alone(self):
        P._rich_on = lambda: False; P.pick_player_video = lambda: "/v/a.mp4"; P.has_rich_file_id = lambda v: False
        self.play(); self.assertNotIn("warm", self.names()); self.assertEqual(next(e for e in self.log if e[0] == "post_start")[3], "/v/a.mp4")

class Helpers(unittest.TestCase):
    def test_discard_post_handles_none_and_failed_tasks(self):
        async def go():
            await P._discard_post(None)
            async def bad(): raise RuntimeError("x")
            t = asyncio.create_task(bad()); t.add_done_callback(P._swallow)
            await P._discard_post(t)
        run(go())
    def test_swallow_retrieves_exceptions_and_ignores_cancelled(self):
        async def go():
            async def bad(): raise RuntimeError("x")
            t = asyncio.create_task(bad()); t.add_done_callback(P._swallow); await asyncio.sleep(0.01)
            c = asyncio.create_task(asyncio.sleep(5)); c.add_done_callback(P._swallow); c.cancel(); await asyncio.sleep(0.01)
        run(go())


TOOL_ERR = "/app/.apt/usr/bin/ffprobe: error while loading shared libraries: libblas.so.3: cannot open shared object file"

class FfmpegBroken(Base):
    def setUp(self):
        super().setUp()
        async def tool_problem(path): return False, TOOL_ERR
        MC.probe = tool_problem
        self.heals = []; self.alerts = []
        async def heal(): self.heals.append(1); return self.heal_ok
        async def alert(why): self.alerts.append(why)
        self.heal_ok = True; P._heal_ffmpeg = heal; P._alert_ffmpeg_down = alert

    def test_broken_ffprobe_is_repaired_and_the_same_media_is_retried_without_redownloading(self):
        self.stream_results = [("badfile", None), ("ok", None)]
        self.assertEqual(self.play(), "ok")
        starts = [e for e in self.log if e[0] == "stream_start"]
        self.assertEqual(len(starts), 2); self.assertEqual(starts[0][2], starts[1][2])           # same media both times
        self.assertEqual(len(self.heals), 1); self.assertNotIn("purge", self.names()); self.assertNotIn("full", self.names())
        self.assertEqual(self.alerts, []); self.assertIs(P._player_messages[-100], self.post_msg)

    def test_when_the_repair_fails_the_owner_is_told_and_the_message_names_ffmpeg_not_the_file(self):
        self.heal_ok = False; self.stream_results = [("badfile", None)]
        self.assertEqual(self.play(), "skip")
        self.assertEqual(len(self.alerts), 1); self.assertIn("libblas", self.alerts[0])
        self.assertIn("ffmpeg", self.notified[0]); self.assertNotIn("could not be read", self.notified[0])
        self.assertNotIn("purge", self.names()); self.assertNotIn("full", self.names()); self.assertEqual(self.deleted, [self.post_msg])

    def test_still_broken_after_a_successful_repair_is_reported_too(self):
        self.stream_results = [("badfile", None), ("badfile", None)]
        self.assertEqual(self.play(), "skip"); self.assertEqual(len(self.alerts), 1)

    def test_a_genuinely_bad_file_still_takes_the_redownload_path(self):
        MC.probe = _file_problem; self.stream_results = [("badfile", None), ("ok", None)]
        self.assertEqual(self.play(), "ok"); self.assertIn("purge", self.names()); self.assertEqual(self.heals, [])

class HealAndAlert(unittest.TestCase):
    def setUp(self):
        import importlib; self.calls = []
        def ensure(**kw): self.calls.append(kw); return (self.ok, "msg")
        ENVFIX.ensure_ffmpeg_works = ensure; self.ok = True
        P._heal_ffmpeg = _REAL_HEAL; P._alert_ffmpeg_down = _REAL_ALERT
        P._heal_state.update(at=0.0, ok=False); P._heal_lock = None; P._ffmpeg_alerted["at"] = 0.0

    def test_repair_asks_for_the_static_build(self):
        self.assertTrue(run(P._heal_ffmpeg())); self.assertEqual(self.calls, [{"prefer_static": True}])

    def test_concurrent_plays_share_one_repair_and_a_fresh_result_is_reused(self):
        async def go(): return await asyncio.gather(*[P._heal_ffmpeg() for _ in range(4)])
        self.assertEqual(run(go()), [True] * 4); self.assertEqual(len(self.calls), 1)

    def test_a_failed_repair_is_not_retried_for_two_minutes(self):
        self.ok = False
        async def go(): return [await P._heal_ffmpeg(), await P._heal_ffmpeg()]
        self.assertEqual(run(go()), [False, False]); self.assertEqual(len(self.calls), 1)
        P._heal_state["at"] -= 121; self.ok = True; P._heal_lock = None
        self.assertTrue(run(P._heal_ffmpeg())); self.assertEqual(len(self.calls), 2)

    def test_repair_exceptions_become_false(self):
        def boom(**kw): raise RuntimeError("disk full")
        ENVFIX.ensure_ffmpeg_works = boom; self.assertFalse(run(P._heal_ffmpeg()))

    def test_owner_alert_is_throttled_and_never_raises(self):
        sent = []
        async def send(chat, text, parse_mode=None): sent.append((chat, text))
        P.bot = NS(send_message=send); P.config.OWNER_ID = 5; P.ParseMode = NS(HTML="html")
        run(P._alert_ffmpeg_down("libblas missing")); run(P._alert_ffmpeg_down("libblas missing"))
        self.assertEqual(len(sent), 1); self.assertEqual(sent[0][0], 5); self.assertIn("/ffmpeg fix", sent[0][1])
        P._ffmpeg_alerted["at"] = 0.0
        async def boom(*a, **k): raise RuntimeError("blocked")
        P.bot = NS(send_message=boom); run(P._alert_ffmpeg_down("x"))

_REAL_HEAL, _REAL_ALERT = P._heal_ffmpeg, P._alert_ffmpeg_down

if __name__ == "__main__":
    unittest.main()
