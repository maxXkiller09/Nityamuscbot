import asyncio, importlib.util, os, sys, tempfile, types, unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "ShizuMusic", "utils")
def stub(name, **attrs):
    m = types.ModuleType(name); m.__dict__.update(attrs); sys.modules[name] = m; return m

# third-party stubs
class ClientError(Exception): pass
stub("aiohttp", ClientError=ClientError, ClientTimeout=lambda **k: k, TCPConnector=lambda **k: None, ClientSession=None)
stub("aiofiles", open=None)
stub("yt_dlp", YoutubeDL=object)
SEARCH_LOG = []
class VideosSearch:
    def __init__(self, q, limit=1): SEARCH_LOG.append(q); self.limit = limit
    async def next(self):
        return {"result": [{"id": "dQw4w9WgXcQ", "link": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "title": "YT Result",
                            "duration": "3:33", "thumbnails": [{"url": "http://yt/t.jpg?x=1"}], "channel": {"name": "Chan"}}]}
stub("py_yt", Playlist=object, VideosSearch=VideosSearch)
stub("pyrogram"); stub("pyrogram.enums", MessageEntityType=object); stub("pyrogram.types", Message=object)
cfg = stub("config", DOWNLOAD_DIR=tempfile.mkdtemp(), SHRUTI_API_URL="https://api.shrutibots.in", SHRUTI_API_KEY="ShrutiBotsTESTKEY123", SHRUTI_MODE="auto",
           YT_ENGINES="shruti,melody", YTDLP_FALLBACK=0, SHRUTI_STREAM_TIMEOUT=5, MELODY_API_URL="https://api.example.com", MELODY_API_KEY="K", MELODY_MODE="auto",
           MELODY_SEARCH=1, OWNER_ID=1)
pkg = stub("ShizuMusic"); pkg.__path__ = []
upkg = stub("ShizuMusic.utils"); upkg.__path__ = []
stub("ShizuMusic.utils.formatters", sec_to_iso=lambda s: f"PT{int(s)}S")

def load(name, f):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, f))
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m
upkg.mediacheck = load("ShizuMusic.utils.mediacheck", "mediacheck.py")
M = load("ShizuMusic.utils.melody", "melody.py"); upkg.melody = M
S = load("ShizuMusic.utils.shruti", "shruti.py"); upkg.shruti = S
Y = load("ShizuMusic.utils.youtube", "youtube.py")

def run(c):
    loop = asyncio.new_event_loop()
    try: return loop.run_until_complete(c)
    finally: loop.close()

TRACK = M.Track(id="sv_AbC123", title="Kesariya", artist="Arijit Singh", duration=268, thumbnail="http://t/x.jpg",
                source="jiosaavn", url="https://www.jiosaavn.com/song/x/AbC123")

class Base(unittest.TestCase):
    def setUp(self):
        SEARCH_LOG.clear(); M._S.__init__(); S._S.__init__(); M._playable.clear(); cfg.MELODY_MODE = "auto"
        cfg.SHRUTI_API_KEY, cfg.SHRUTI_MODE, cfg.YT_ENGINES, cfg.YTDLP_FALLBACK = "ShrutiBotsTESTKEY123", "auto", "shruti,melody", 0
        self.calls = []
        async def sfetch(vid, video=False, directory=None): self.calls.append(("shruti", vid, video)); return f"/dl/{vid}.mp3"
        S.fetch = sfetch
        async def quick(q): self.calls.append(("quick", q)); return TRACK
        async def many(q, n): self.calls.append(("many", q)); return [TRACK]
        M.quick_track, M.search_many = quick, many
        async def yt(video_id, video=False): self.calls.append(("ytdlp", video_id, video)); return f"/dl/{video_id}.yt"
        Y._ytdlp_download = yt
        async def shruti_fail(*a, **k): raise AssertionError("Shruti must not be used")
        self.dl_dir = cfg.DOWNLOAD_DIR
        for f in os.listdir(self.dl_dir): os.remove(os.path.join(self.dl_dir, f))
        Y._file_cache.clear(); Y._avoid_melody.clear()

class IdTests(Base):
    def test_extract_video_id(self):
        f = Y._extract_video_id
        self.assertEqual(f("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=1"), "dQw4w9WgXcQ")
        self.assertEqual(f("https://youtu.be/dQw4w9WgXcQ?si=1"), "dQw4w9WgXcQ")
        self.assertEqual(f("https://www.jiosaavn.com/song/x/AbC123"), "sv_AbC123")
        self.assertEqual(f("sv_AbC123"), "sv_AbC123")
        self.assertEqual(f("dQw4w9WgXcQ"), "dQw4w9WgXcQ")

class SearchTests(Base):
    def test_plain_text_uses_api_one_call(self):
        r = run(Y.search_yt("kesariya"))
        self.assertEqual(r, ("https://www.jiosaavn.com/song/x/AbC123", "Kesariya - Arijit Singh", "PT268S", "http://t/x.jpg"))
        self.assertEqual(self.calls, [("quick", "kesariya")]); self.assertEqual(SEARCH_LOG, [])

    def test_video_request_stays_on_youtube(self):
        r = run(Y.search_yt("kesariya", video=True))
        self.assertEqual(r[1], "YT Result"); self.assertEqual(self.calls, [])

    def test_youtube_link_stays_on_youtube(self):
        run(Y.search_yt("https://www.youtube.com/watch?v=dQw4w9WgXcQ")); self.assertEqual(self.calls, [])

    def test_jiosaavn_link_goes_to_api(self):
        run(Y.search_yt("https://www.jiosaavn.com/song/x/AbC123")); self.assertEqual(self.calls[0][0], "quick")

    def test_api_failure_falls_back_in_auto(self):
        async def boom(q): raise M.MelodyError("quota_exceeded", "no credits", 402)
        M.quick_track = boom
        self.assertEqual(run(Y.search_yt("kesariya"))[1], "YT Result")

    def test_only_mode_raises_clear_error(self):
        cfg.MELODY_MODE = "only"
        async def boom(q): raise M.MelodyError("quota_exceeded", "no credits", 402)
        M.quick_track = boom
        with self.assertRaises(Exception) as c: run(Y.search_yt("kesariya"))
        self.assertIn("credits are used up", str(c.exception))

    def test_paused_api_is_skipped_without_a_call(self):
        M._pause(60, "test"); run(Y.search_yt("kesariya")); self.assertEqual(self.calls, [])

    def test_many_api_mapping_and_fallback(self):
        out = run(Y.search_yt_many("kesariya", 5))
        self.assertEqual(out, [{"url": "https://www.jiosaavn.com/song/x/AbC123", "title": "Kesariya - Arijit Singh",
                                "duration_seconds": 268, "duration": "4:28", "thumbnail": "http://t/x.jpg", "channel": "Arijit Singh"}])
        async def boom(q, n): raise M.MelodyError("network")
        M.search_many = boom
        self.assertEqual(run(Y.search_yt_many("k", 5))[0]["title"], "YT Result")

    def test_many_miniapp_source_skips_api(self):
        out = run(Y.search_yt_many("k", 5, source="youtube")); self.assertEqual(out[0]["title"], "YT Result")
        self.assertEqual(self.calls, [])

class DownloadTests(Base):
    def setUp(self):
        super().setUp()
        async def mfetch(vid, video=False, directory=None): self.calls.append(("melody", vid, video)); return f"/dl/{vid}.m4a"
        M.fetch = mfetch

    def fail_melody(self, code="quota_exceeded"):
        async def boom(*a, **k): raise M.MelodyError(code, "x", 402)
        M.fetch = boom
    def fail_shruti(self, code="quota"):
        async def boom(*a, **k): raise S.ShrutiError(code, "x", 429)
        S.fetch = boom

    def test_jiosaavn_songs_use_only_the_music_api(self):
        self.assertEqual(run(Y.download_song("https://www.jiosaavn.com/song/x/AbC123")), "/dl/sv_AbC123.m4a")
        self.assertEqual(self.calls, [("melody", "sv_AbC123", False)])

    def test_youtube_songs_use_shruti_first(self):
        self.assertEqual(run(Y.download_song("https://youtu.be/dQw4w9WgXcQ")), "/dl/dQw4w9WgXcQ.mp3")
        self.assertEqual(self.calls, [("shruti", "dQw4w9WgXcQ", False)])               # the music API is never asked

    def test_when_shruti_fails_the_music_api_is_next(self):
        self.fail_shruti("quota")
        self.assertEqual(run(Y.download_song("dQw4w9WgXcQ")), "/dl/dQw4w9WgXcQ.m4a"); self.assertEqual(self.calls, [("melody", "dQw4w9WgXcQ", False)])

    def test_when_every_engine_fails_the_error_says_why_for_each(self):
        self.fail_shruti("quota"); self.fail_melody()
        with self.assertRaises(Exception) as c: run(Y.download_song("dQw4w9WgXcQ"))
        msg = str(c.exception); self.assertIn("ShrutiAPI daily quota is used up", msg); self.assertIn("music API", msg)
        self.assertFalse(any(x[0] == "ytdlp" for x in self.calls))                  # yt-dlp is OFF by default

    def test_ytdlp_is_only_a_last_resort_and_only_when_enabled(self):
        self.fail_shruti(); self.fail_melody(); cfg.YTDLP_FALLBACK = 1
        self.assertEqual(run(Y.download_song("dQw4w9WgXcQ")), "/dl/dQw4w9WgXcQ.yt"); self.assertIn(("ytdlp", "dQw4w9WgXcQ", False), self.calls)

    def test_engine_order_can_be_changed(self):
        cfg.YT_ENGINES = "melody,shruti"; run(Y.download_song("dQw4w9WgXcQ")); self.assertEqual(self.calls[0][0], "melody")
        cfg.YT_ENGINES = "bogus"; self.calls.clear(); run(Y.download_song("abcdefghijk")); self.assertEqual(self.calls[0][0], "shruti")   # garbage -> default

    def test_api_only_mode_never_touches_shruti_and_fails_with_a_clear_message(self):
        cfg.MELODY_MODE = "only"; self.fail_melody()
        with self.assertRaises(Exception) as c: run(Y.download_song("dQw4w9WgXcQ"))
        self.assertIn("Music API", str(c.exception)); self.assertFalse(any(x[0] == "shruti" for x in self.calls))

    def test_without_a_shruti_key_the_engine_is_skipped_without_any_request(self):
        cfg.SHRUTI_API_KEY = ""; run(Y.download_song("dQw4w9WgXcQ")); self.assertEqual(self.calls, [("melody", "dQw4w9WgXcQ", False)])

    def test_shruti_can_be_switched_off(self):
        cfg.SHRUTI_MODE = "off"; run(Y.download_song("dQw4w9WgXcQ")); self.assertEqual(self.calls, [("melody", "dQw4w9WgXcQ", False)])

    def test_a_paused_shruti_is_skipped_and_mentioned_in_the_error(self):
        S._pause(300, "daily quota used up"); self.fail_melody()
        with self.assertRaises(Exception) as c: run(Y.download_song("dQw4w9WgXcQ"))
        self.assertIn("paused", str(c.exception)); self.assertFalse(any(x[0] == "shruti" for x in self.calls))

    def test_videos_ask_shruti_for_video(self):
        run(Y.download_video("https://youtu.be/dQw4w9WgXcQ")); self.assertEqual(self.calls[0], ("shruti", "dQw4w9WgXcQ", True))

    def test_a_jiosaavn_video_has_no_engine_and_says_so(self):
        with self.assertRaises(Exception): run(Y.download_video("sv_AbC123"))
        self.assertFalse(any(x[0] in ("shruti", "melody") for x in self.calls))

    def test_no_engine_configured_gives_a_helpful_message(self):
        cfg.SHRUTI_API_KEY = ""; saved = cfg.MELODY_API_KEY; cfg.MELODY_API_KEY = ""
        try:
            with self.assertRaises(Exception) as c: run(Y.download_song("dQw4w9WgXcQ"))
            self.assertIn("SHRUTI_API_KEY", str(c.exception))
        finally: cfg.MELODY_API_KEY = saved

    def test_disk_cache_is_respected(self):
        p = os.path.join(self.dl_dir, "dQw4w9WgXcQ.mp3"); open(p, "wb").write(b"ID3\x03\x00" + b"\x00" * 20000)
        self.assertEqual(run(Y.download_song("dQw4w9WgXcQ")), p); self.assertEqual(self.calls, [])

GOOD = b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 20000
BAD = b"<html>502 Bad Gateway</html>" + b" " * 20000

class BadFileRecovery(Base):
    def setUp(self):
        super().setUp()
        async def fetch(vid, video=False, directory=None):
            self.calls.append(("fetch", vid)); p = os.path.join(self.dl_dir, f"{vid}.m4a"); open(p, "wb").write(GOOD); return p
        M.fetch = fetch

    def _put(self, name, data):
        p = os.path.join(self.dl_dir, name)
        with open(p, "wb") as f: f.write(data)
        return p

    def test_html_file_left_on_disk_is_deleted_and_redownloaded(self):
        bad = self._put("sv_AbC123.m4a", BAD)             # the poisoned cache entry: every replay used to fail
        path = run(Y.resolve_stream("sv_AbC123"))
        self.assertEqual(open(path, "rb").read(), GOOD); self.assertEqual(self.calls, [("fetch", "sv_AbC123")])

    def test_good_file_on_disk_is_reused(self):
        good = self._put("sv_AbC123.m4a", GOOD)
        self.assertEqual(run(Y.resolve_stream("sv_AbC123")), good); self.assertEqual(self.calls, [])

    def test_memory_cache_entry_that_became_invalid_is_dropped(self):
        p = self._put("sv_AbC123.m4a", GOOD); Y._file_cache["sv_AbC123"] = p
        open(p, "wb").write(BAD)
        run(Y.resolve_stream("sv_AbC123")); self.assertEqual(self.calls, [("fetch", "sv_AbC123")])

    def test_download_that_is_not_media_retries_without_the_api(self):
        async def bad_fetch(vid, video=False, directory=None):
            self.calls.append(("fetch", vid)); p = os.path.join(self.dl_dir, f"{vid}.m4a"); open(p, "wb").write(BAD); return p
        M.fetch = bad_fetch; cfg.YTDLP_FALLBACK = 1
        async def good_ytdlp(video_id, video=False):
            self.calls.append(("ytdlp", video_id)); p = os.path.join(self.dl_dir, f"{video_id}.webm")
            open(p, "wb").write(b"\x1a\x45\xdf\xa3" + b"\x00" * 20000); return p
        Y._ytdlp_download = good_ytdlp
        path = run(Y.resolve_stream("sv_AbC123"))
        self.assertTrue(path.endswith("sv_AbC123.webm"))   # second attempt skipped the API -> yt-dlp fallback
        self.assertIn(("ytdlp", "sv_AbC123"), self.calls)
        self.assertEqual([c for c in self.calls if c[0] == "fetch"], [("fetch", "sv_AbC123")])

    def test_purge_deletes_files_and_blacklists_api_for_that_song(self):
        p = self._put("sv_AbC123.m4a", GOOD); Y._file_cache["sv_AbC123"] = p
        Y.purge_media("sv_AbC123")
        self.assertFalse(os.path.exists(p)); self.assertNotIn("sv_AbC123", Y._file_cache)
        with self.assertRaises(Exception): run(Y.download_song("sv_AbC123"))          # no other engine has JioSaavn songs
        self.assertFalse(any(c[0] == "fetch" for c in self.calls))
        cfg.YTDLP_FALLBACK = 1; Y._ytdlp_download = self._ytdlp_ok                      # only an explicit opt-in brings yt-dlp back
        self.assertTrue(run(Y.download_song("sv_AbC123")).endswith(".yt"))

    async def _ytdlp_ok(self, video_id, video=False): return f"/dl/{video_id}.yt"

    def test_only_mode_ignores_the_blacklist(self):
        cfg.MELODY_MODE = "only"; Y._avoid_melody.add("sv_AbC123")
        run(Y.download_song("sv_AbC123")); self.assertTrue(any(c[0] == "fetch" for c in self.calls))


class ResolveFast(Base):
    def setUp(self):
        super().setUp()
        self.full = []
        async def full(url, video=False): self.full.append((url, video)); return "/dl/full.m4a"
        Y.resolve_stream = full
        async def res(track_id=None, query=None, **k):
            self.calls.append(("resolve", track_id)); return types.SimpleNamespace(stream_url=f"https://api.example.com/s/{track_id}")
        M.resolve = res; M._S.yt_blocked_until = 0

    GOOD = b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 20000

    def test_streams_from_the_api_and_downloads_in_the_background(self):
        async def go():
            path = await Y.resolve_fast("https://www.jiosaavn.com/song/x/AbC123")
            await asyncio.sleep(0.05); return path
        self.assertEqual(run(go()), "https://api.example.com/s/sv_AbC123")
        self.assertEqual(self.full, [("https://www.jiosaavn.com/song/x/AbC123", False)])       # background download started

    def test_local_file_wins_and_nothing_is_requested(self):
        p = os.path.join(self.dl_dir, "sv_AbC123.m4a"); open(p, "wb").write(self.GOOD)
        self.assertEqual(run(Y.resolve_fast("sv_AbC123")), p); self.assertEqual(self.calls, []); self.assertEqual(self.full, [])

    def test_corrupt_local_file_is_not_trusted(self):
        p = os.path.join(self.dl_dir, "sv_AbC123.m4a"); open(p, "wb").write(b"<html>" + b" " * 20000)
        self.assertTrue(run(Y.resolve_fast("sv_AbC123")).startswith("https://api.example.com/")); self.assertFalse(os.path.exists(p))

    def test_video_and_local_paths_use_the_normal_download(self):
        self.assertEqual(run(Y.resolve_fast("sv_AbC123", video=True)), "/dl/full.m4a")
        self.assertEqual(run(Y.resolve_fast(__file__)), "/dl/full.m4a"); self.assertEqual(self.calls, [])

    def test_api_errors_fall_back_to_the_normal_download(self):
        async def boom(track_id=None, **k): raise M.MelodyError("quota_exceeded", "x", 402)
        M.resolve = boom; self.assertEqual(run(Y.resolve_fast("sv_AbC123")), "/dl/full.m4a")

    def test_songs_the_api_flagged_unreadable_skip_the_stream(self):
        Y._avoid_melody.add("sv_AbC123"); self.assertEqual(run(Y.resolve_fast("sv_AbC123")), "/dl/full.m4a"); self.assertEqual(self.calls, [])

    def test_youtube_ids_are_never_fast_streamed_but_saavn_ids_are(self):
        self.assertEqual(run(Y.resolve_fast("dQw4w9WgXcQ")), "/dl/full.m4a"); self.assertEqual(self.calls, [])      # -> Shruti file path
        self.assertTrue(run(Y.resolve_fast("sv_AbC123")).startswith("https://api.example.com/"))

    def test_effects_free_normal_case_is_one_api_call_at_most(self):
        run(Y.resolve_fast("sv_AbC123")); self.assertEqual(self.calls, [("resolve", "sv_AbC123")])


if __name__ == "__main__":
    unittest.main()
