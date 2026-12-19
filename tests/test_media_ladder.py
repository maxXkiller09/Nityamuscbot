import asyncio, importlib.util, json, os, sys, tempfile, types, unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "ShizuMusic", "utils")
def stub(name, **kw):
    m = types.ModuleType(name); m.__dict__.update(kw); sys.modules[name] = m; return m
def load(name, f):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, f))
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m

class FloodWait(Exception): pass
stub("pyrogram"); stub("pyrogram.enums", ParseMode=types.SimpleNamespace(HTML="html"))
stub("pyrogram.errors", FloodWait=FloodWait)
tmp = tempfile.mkdtemp()
cfg = stub("config", BOT_TOKEN="1:A", RICH_MODE="auto", VIDEO_AS_ANIMATION=False, PLAYER_MEDIA_SPOILER=0,
           START_PHOTOS=[], START_EFFECT_ID="", RICH_PLAYER=1, LOGGER_ID=-1001, OWNER_ID=42, VIDEO_CACHE_FILE=os.path.join(tmp, "vc.json"))
pkg = stub("ShizuMusic"); pkg.__path__ = []; pkg.LOGGER = __import__("logging").getLogger("t"); pkg.bot = object()
upkg = stub("ShizuMusic.utils"); upkg.__path__ = []
stub("ShizuMusic.utils.ui", start_caption=lambda *a: "hi", start_keyboard=lambda *a: None)
stub("ShizuMusic.utils.formatters", fmt_time=lambda s: "0:00", short=lambda t, n: t)
rt = load("ShizuMusic.utils.richtext", "richtext.py"); upkg.richtext = rt
class Resp:
    def __init__(s, b): s.b, s.status_code = b, 200
    def json(s): return s.b
stub("httpx", ConnectError=Exception, ConnectTimeout=Exception, TimeoutException=Exception,
     Timeout=lambda *a, **k: None, AsyncClient=lambda **k: None)
rich = load("ShizuMusic.utils.rich", "rich.py"); upkg.rich = rich
load("ShizuMusic.utils.screens", "screens.py")
media = load("ShizuMusic.utils.media", "media.py")
media._CACHE_FILE = os.path.join(tmp, "cache.json") if hasattr(media, "_CACHE_FILE") else None

def run(c):
    loop = asyncio.new_event_loop()
    try: return loop.run_until_complete(c)
    finally: loop.close()

class Base(unittest.TestCase):
    def setUp(self):
        rich._breaker.reset(); rich.set_enabled(True); self.sent = []; self.script = []
        self.cache = {}
        media._load_cache = lambda: self.cache
        media._save_cache = lambda: None
        async def fake_send(chat_id, blocks, **kw):
            self.sent.append((blocks, kw)); item = self.script.pop(0)
            if isinstance(item, Exception): raise item
            s = rich.RichSent(None, chat_id, 5, blocks, item); return s
        rich.send_rich = fake_send

BODY = lambda custom: [rt.paragraph("x")]
def bad(desc): return rich.BotApiError(400, desc)

class Ladder(Base):
    def test_success_caches_under_rich_namespace(self):
        self.script = [{"kind": "video", "file_id": "FID"}]
        s = run(media.send_rich_media_post(1, BODY, video="/v/a.mp4"))
        self.assertEqual(self.cache, {"rich:video:" + media._key("/v/a.mp4"): "FID"})
        self.assertTrue(s.had_media)

    def test_classic_cached_id_is_not_reused_for_rich(self):
        self.cache[media._key("/v/a.mp4")] = "CLASSIC_FILE_ID"           # old classic-send cache entry
        self.script = [{"kind": "video", "file_id": "NEW"}]
        run(media.send_rich_media_post(1, BODY, video="/v/a.mp4"))
        first_block = self.sent[0][0][0]
        self.assertEqual(first_block["video"]["media"], "/v/a.mp4")        # real source, NOT the classic id

    def test_stale_rich_cache_is_dropped_and_source_used(self):
        key = "rich:video:" + media._key("/v/a.mp4"); self.cache[key] = "STALE"
        self.script = [bad("RICH_MESSAGE_DOCUMENT_INVALID"), {"kind": "video", "file_id": "FRESH"}]
        run(media.send_rich_media_post(1, BODY, video="/v/a.mp4"))
        self.assertEqual(self.cache[key], "FRESH")
        self.assertEqual(self.sent[0][0][0]["video"]["media"], "STALE")
        self.assertEqual(self.sent[1][0][0]["video"]["media"], "/v/a.mp4")

    def test_video_fails_then_banner_photo_is_used(self):
        self.script = [bad("RICH_MESSAGE_DOCUMENT_INVALID"), {"kind": "photo", "file_id": "P"}]   # 1 video attempt (no cache), then the banner
        async def banner(): return "/b.jpg"
        s = run(media.send_rich_media_post(1, BODY, video="/v/a.mp4", photo=banner))
        self.assertEqual(self.sent[-1][0][0]["type"], "photo"); self.assertTrue(s.had_media)

    def test_all_media_failing_raises_so_caller_uses_classic_post_with_banner(self):
        self.script = [bad("RICH_MESSAGE_DOCUMENT_INVALID")] * 4
        with self.assertRaises(rich.BotApiError): run(media.send_rich_media_post(1, BODY, video="/v/a.mp4", photo="/b.jpg"))
        self.assertTrue(all(b[0][0]["type"] != "paragraph" for b in self.sent))   # never sent a banner-less rich post

    def test_text_only_allowed_only_when_requested_or_no_media(self):
        self.script = [None]; run(media.send_rich_media_post(1, BODY)); self.assertEqual(self.sent[0][0][0]["type"], "paragraph")
        self.sent.clear(); self.script = [bad("x")] * 3
        with self.assertRaises(Exception): run(media.send_rich_media_post(1, BODY, photo="/b.jpg"))

    def test_effect_rejection_retries_without_effect(self):
        self.script = [bad("MESSAGE_EFFECT_ID_INVALID"), {"kind": "photo", "file_id": "P"}]
        run(media.send_rich_media_post(1, BODY, photo="/b.jpg", effect_id="E"))
        self.assertEqual(self.sent[0][1]["effect_id"], "E"); self.assertIsNone(self.sent[1][1]["effect_id"])

    def test_paused_rich_raises_immediately(self):
        rich.set_enabled(False)
        with self.assertRaises(rich.BotApiError): run(media.send_rich_media_post(1, BODY, photo="/b.jpg"))
        self.assertEqual(self.sent, [])

    def test_premium_preferred_and_emoji_refused_falls_back_to_classic_post(self):
        cfg.RICH_PREFER_PREMIUM = 1; rich._emoji_allowed = False; rich._emoji_forced_off = False; rich._emoji_retry_at = 0.0
        try:
            body = lambda custom: [rt.paragraph(rt.emoji(5, "🎧"))] if custom else [rt.paragraph("🎧")]
            with self.assertRaises(rich.BotApiError) as c: run(media.send_rich_media_post(1, body, photo="/b.jpg"))
            self.assertIn("premium", str(c.exception)); self.assertEqual(self.sent, [])
            cfg.RICH_PREFER_PREMIUM = 0; self.script = [{"kind": "photo", "file_id": "P"}]       # owner prefers rich -> sent
            run(media.send_rich_media_post(1, body, photo="/b.jpg")); self.assertEqual(len(self.sent), 1)
        finally: rich._emoji_allowed = True; cfg.RICH_PREFER_PREMIUM = 1

    def test_unknown_delivery_is_not_retried(self):
        self.script = [rich.BotApiError(0, "timeout (delivery unknown)")]
        with self.assertRaises(rich.BotApiError): run(media.send_rich_media_post(1, BODY, video="/v/a.mp4", photo="/b.jpg"))
        self.assertEqual(len(self.sent), 1)


class HotPath(Base):
    def test_no_upload_candidate_when_uploads_are_not_allowed_and_a_warm_up_is_scheduled(self):
        warmed = []; media.kick_warm = lambda v: warmed.append(v)
        self.script = [{"kind": "photo", "file_id": "P"}]
        s = run(media.send_rich_media_post(1, BODY, video="/v/a.mp4", photo="/b.jpg", allow_upload=False))
        self.assertEqual(warmed, ["/v/a.mp4"]); self.assertEqual(self.sent[0][0][0]["type"], "photo")      # banner, NOT an uploaded video
        self.assertEqual(len(self.sent), 1)

    def test_cached_file_id_is_used_without_any_upload(self):
        self.cache["rich:video:" + media._key("/v/a.mp4")] = "FID"; self.script = [{"kind": "video", "file_id": "FID"}]
        run(media.send_rich_media_post(1, BODY, video="/v/a.mp4", allow_upload=False))
        self.assertEqual(self.sent[0][0][0]["video"]["media"], "FID"); self.assertIsNone(self.sent[0][1].get("uploads"))

    def test_stale_cached_id_with_uploads_disallowed_drops_to_banner_and_forgets_the_id(self):
        key = "rich:video:" + media._key("/v/a.mp4"); self.cache[key] = "STALE"
        self.script = [bad("RICH_MESSAGE_DOCUMENT_INVALID"), {"kind": "photo", "file_id": "P"}]
        media.kick_warm = lambda v: None
        run(media.send_rich_media_post(1, BODY, video="/v/a.mp4", photo="/b.jpg", allow_upload=False))
        self.assertNotIn(key, self.cache); self.assertEqual(self.sent[1][0][0]["type"], "photo")

class CacheKeys(Base):
    def test_key_is_stable_across_deploys_but_changes_with_content_size(self):
        d1, d2 = tempfile.mkdtemp(), tempfile.mkdtemp()
        a = os.path.join(d1, "intro.mp4"); b = os.path.join(d2, "intro.mp4")
        open(a, "wb").write(b"x" * 100); open(b, "wb").write(b"y" * 100); os.utime(b, (1, 1))     # other path, other mtime
        self.assertEqual(media._key(a), media._key(b))
        open(b, "wb").write(b"y" * 101); self.assertNotEqual(media._key(a), media._key(b))
        self.assertEqual(media._key("https://x/y.mp4"), "https://x/y.mp4")

    def test_has_rich_file_id(self):
        f = os.path.join(tempfile.mkdtemp(), "v.mp4"); open(f, "wb").write(b"x" * 10)
        self.assertFalse(media.has_rich_file_id(f)); self.assertFalse(media.has_rich_file_id(None))
        self.cache["rich:video:" + media._key(f)] = "FID"; self.assertTrue(media.has_rich_file_id(f))
        self.assertTrue(media.has_rich_file_id("BAACAgIAAxkBAAI"))                               # already a Telegram file_id

class WarmUp(Base):
    def setUp(self):
        super().setUp(); media._warming.clear(); self.deleted = []; self.saved = []
        media._save_cache = lambda: self.saved.append(dict(self.cache))
        self.f = os.path.join(tempfile.mkdtemp(), "v.mp4"); open(self.f, "wb").write(b"x" * 10)
        outer = self
        async def send(chat, blocks, **kw):
            outer.sent.append((chat, blocks, kw))
            item = outer.script.pop(0)
            if isinstance(item, Exception): raise item
            s = rich.RichSent(None, chat, 9, blocks, item)
            async def delete(revoke=True): outer.deleted.append(chat)
            s.delete = delete; return s
        rich.send_rich = send

    def test_uploads_once_saves_the_file_id_and_deletes_the_test_message(self):
        self.script = [{"kind": "video", "file_id": "FID"}]
        self.assertTrue(run(media.warm_video(self.f)))
        self.assertEqual(self.cache["rich:video:" + media._key(self.f)], "FID"); self.assertEqual(self.deleted, [-1001])
        self.assertEqual(self.sent[0][0], -1001); self.assertTrue(self.sent[0][2]["silent"]); self.assertTrue(self.saved)

    def test_already_cached_is_a_no_op(self):
        self.cache["rich:video:" + media._key(self.f)] = "FID"
        self.assertTrue(run(media.warm_video(self.f))); self.assertEqual(self.sent, [])

    def test_falls_back_to_the_owner_chat_when_the_log_chat_fails(self):
        self.script = [rich.BotApiError(403, "Forbidden: bot is not a member"), {"kind": "video", "file_id": "FID"}]
        self.assertTrue(run(media.warm_video(self.f))); self.assertEqual([c for c, *_ in self.sent], [-1001, 42])

    def test_all_targets_failing_is_quietly_false(self):
        self.script = [rich.BotApiError(403, "x"), rich.BotApiError(403, "x")]
        self.assertFalse(run(media.warm_video(self.f))); self.assertEqual(self.cache, {})

    def test_same_video_is_not_warmed_twice_concurrently(self):
        self.script = [{"kind": "video", "file_id": "FID"}]
        async def go():
            return await asyncio.gather(media.warm_video(self.f), media.warm_video(self.f))
        r = run(go()); self.assertEqual(len(self.sent), 1); self.assertIn(True, r)

    def test_paused_rich_does_nothing(self):
        rich.set_enabled(False); self.assertFalse(run(media.warm_video(self.f))); self.assertEqual(self.sent, [])

class DbPersistence(Base):
    class Col:
        def __init__(s, rows): s.rows, s.ops, s.deleted = rows, [], []
        def find(s, q): return list(s.rows)
        def bulk_write(s, ops, ordered=False): s.ops += ops
        def delete_many(s, q): s.deleted.append(q)
    def setUp(self):
        super().setUp()
        self.col = self.Col([{"_id": "rich:video:a.mp4|10", "v": "DBFID"}, {"_id": "", "v": "x"}])
        db = {"media_cache": self.col}
        stub("ShizuMusic.utils.db", get_db=lambda: db)
        class UpdateOne:
            def __init__(s, f, u, upsert=False): s.f, s.u = f, u
        stub("pymongo", UpdateOne=UpdateOne)
        sys.modules["ShizuMusic.utils"].db = sys.modules["ShizuMusic.utils.db"]
        media._db_synced = False

    def test_saved_ids_are_loaded_after_a_restart(self):
        self.assertEqual(media.sync_cache_from_db(), 1); self.assertEqual(self.cache["rich:video:a.mp4|10"], "DBFID")
        self.cache["rich:video:a.mp4|10"] = "LOCAL"; self.assertEqual(media.sync_cache_from_db(), 0)        # never overwrites newer local ids

    def test_push_upserts_and_only_deletes_stale_rows_after_a_successful_sync(self):
        media._db_push({"k": "v"}, synced=False); self.assertEqual(len(self.col.ops), 1); self.assertEqual(self.col.deleted, [])
        media._db_push({"k": "v"}, synced=True); self.assertEqual(self.col.deleted, [{"_id": {"$nin": ["k"]}}])

    def test_database_problems_never_raise(self):
        stub("ShizuMusic.utils.db", get_db=lambda: (_ for _ in ()).throw(RuntimeError("down")))
        self.assertEqual(media.sync_cache_from_db(), 0); media._db_push({"k": "v"}, True)

if __name__ == "__main__":
    unittest.main()
