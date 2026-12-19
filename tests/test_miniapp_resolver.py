import asyncio, importlib.util, os, sys, tempfile, types, unittest
from types import SimpleNamespace as NS

spec = importlib.util.spec_from_file_location("resolver", os.path.join(os.path.dirname(__file__), "..", "ShizuMusic", "miniapp", "resolver.py"))
R = importlib.util.module_from_spec(spec); sys.modules["resolver"] = R; spec.loader.exec_module(R)

def run(c):
    loop = asyncio.new_event_loop()
    try: return loop.run_until_complete(c)
    finally: loop.close()

def T(title, artist="Arijit Singh", dur=268, id="sv_AbC123"):
    return NS(id=id, title=title, artist=artist, duration=dur, display_title=f"{title} - {artist}",
              bot_url=f"https://www.jiosaavn.com/song/x/{id[3:]}")

class MelodyError(Exception):
    def __init__(self, code, msg=""): super().__init__(code); self.code = code; self.message = msg
    @property
    def is_auth(self): return self.code in ("invalid_key", "missing_key", "key_disabled")

class Matching(unittest.TestCase):
    def test_tokens_ignore_noise_but_keep_other_scripts(self):
        self.assertEqual(R.tokens('Kesariya (From "Brahmastra") [Official Video]'), {"kesariya"})
        self.assertEqual(R.tokens("Tum Hi Ho feat. Someone"), {"tum", "hi", "ho"})
        self.assertEqual(R.tokens("तुम ही हो"), {"तुम", "ही", "हो"})

    def test_cross_script_title_needs_a_tight_duration_and_compatible_artist(self):
        m = {"t": "केसरिया", "a": "अरिजीत सिंह", "d": 268}                 # Devanagari title + artist on YouTube
        self.assertTrue(R.accept(m, T("Kesariya", "Arijit Singh", 268)))
        self.assertTrue(R.accept(m, T("Kesariya", "Arijit Singh", 270)))
        self.assertFalse(R.accept(m, T("Kesariya", "Arijit Singh", 280)))   # 12 s off: not safe without matching words
        self.assertFalse(R.accept({**m, "d": 0}, T("Kesariya", "Arijit Singh", 268)))   # no duration to rely on
        m2 = {"t": "केसरिया", "a": "Arijit Singh", "d": 268}              # same-script artists must overlap
        self.assertFalse(R.accept(m2, T("Kesariya", "Somebody Else", 268)))
        self.assertTrue(R.accept(m2, T("Kesariya", "Arijit Singh", 268)))

    def test_same_song_is_accepted(self):
        m = {"t": "Kesariya", "a": "Arijit Singh", "d": 268}
        for t in (T("Kesariya"), T("Kesariya", dur=272), T('Kesariya (From "Brahmastra")', artist="Arijit Singh, Pritam"),
                  T("Kesariya", artist=None)):
            self.assertTrue(R.accept(m, t), t.title)

    def test_different_song_same_artist_is_rejected(self):
        self.assertFalse(R.accept({"t": "Kesariya", "a": "Arijit Singh", "d": 268}, T("Tum Hi Ho", dur=262)))

    def test_wrong_version_by_duration_is_rejected(self):
        m = {"t": "Kesariya", "a": "Arijit Singh", "d": 268}
        self.assertFalse(R.accept(m, T("Kesariya", dur=420)))             # extended mix / 10-hour loop
        self.assertTrue(R.accept(m, T("Kesariya", dur=285)))               # a few seconds of intro is fine

    def test_unknown_duration_or_artist_is_neutral(self):
        self.assertTrue(R.accept({"t": "Kesariya", "a": "", "d": 0}, T("Kesariya", dur=None)))

    def test_partial_title_overlap_alone_is_not_enough(self):
        self.assertFalse(R.accept({"t": "Tum Hi Ho", "a": "Arijit Singh", "d": 262}, T("Ho Gaya", dur=200)))

    def test_pick_best_prefers_the_closest_and_can_return_none(self):
        m = {"t": "Kesariya", "a": "Arijit Singh", "d": 268}
        cands = [T("Kesariya Reprise", artist="Other", dur=300, id="sv_bad1111"), T("Kesariya", id="sv_good222")]
        self.assertEqual(R.pick_best(m, cands).id, "sv_good222")
        self.assertIsNone(R.pick_best(m, [T("Something Else", id="sv_x1111")])); self.assertIsNone(R.pick_best(m, []))

class Files(unittest.TestCase):
    def test_link_as(self):
        d = tempfile.mkdtemp(); src = os.path.join(d, "sv_AbC123.m4a"); open(src, "wb").write(b"x" * 100)
        out = R.link_as("dQw4w9WgXcQ", src, d)
        self.assertEqual(os.path.basename(out), "dQw4w9WgXcQ.m4a"); self.assertEqual(open(out, "rb").read(), b"x" * 100)
        self.assertTrue(os.path.exists(src)); self.assertFalse(any(f.endswith(".tmp") for f in os.listdir(d)))
        mp4 = os.path.join(d, "a.mp4"); open(mp4, "wb").write(b"y")
        self.assertTrue(R.link_as("abcdefghijk", mp4, d).endswith("abcdefghijk.m4a"))          # unknown ext -> m4a
        self.assertEqual(R.link_as("sv_AbC123"[:0] or "zzzzzzzzzzz", os.path.join(d, "zzzzzzzzzzz.m4a"), d), os.path.join(d, "zzzzzzzzzzz.m4a")) if os.path.exists(os.path.join(d, "zzzzzzzzzzz.m4a")) else None

class Flow(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.calls = []
        self.meta = {"t": "Kesariya", "a": "Arijit Singh", "d": 268}
        outer = self
        class M:
            pass
        self.m = M(); self.m.MelodyError = MelodyError
        async def quick(q): outer.calls.append(("quick", q)); return outer.quick_result
        async def many(q, n): outer.calls.append(("many", q)); return outer.many_result
        self.m.quick_track, self.m.search_many = quick, many
        async def resolve_stream(url):
            outer.calls.append(("stream", url)); p = os.path.join(outer.d, "sv_AbC123.m4a"); open(p, "wb").write(b"audio" * 100); return p
        self.rs = resolve_stream
        self.quick_result, self.many_result = T("Kesariya"), []

    def go(self): return run(R.resolve("dQw4w9WgXcQ", self.meta, melody=self.m, resolve_stream=self.rs, download_dir=self.d))

    def test_top_hit_matches_one_api_call_and_file_is_named_after_the_youtube_id(self):
        path = self.go()
        self.assertEqual(os.path.basename(path), "dQw4w9WgXcQ.m4a"); self.assertEqual([c[0] for c in self.calls], ["quick", "stream"])
        self.assertEqual(self.calls[0][1], "Kesariya Arijit Singh")

    def test_top_hit_is_a_different_song_so_search_results_are_checked(self):
        self.quick_result = T("Tum Hi Ho", dur=262, id="sv_wrong11"); self.many_result = [T("Tum Hi Ho", dur=262, id="sv_wrong11"), T("Kesariya", id="sv_AbC123")]
        self.go(); self.assertEqual([c[0] for c in self.calls], ["quick", "many", "stream"])
        self.assertIn("AbC123", self.calls[-1][1])

    def test_nothing_matches(self):
        self.quick_result = T("Unrelated", dur=100, id="sv_zzzzzz1"); self.many_result = [T("Also Unrelated", dur=90, id="sv_zzzzzz2")]
        with self.assertRaises(R.NoMatch): self.go()
        self.assertNotIn("stream", [c[0] for c in self.calls])

    def test_quota_and_key_errors_are_passed_through(self):
        async def boom(q): raise MelodyError("quota_exceeded")
        self.m.quick_track = boom
        with self.assertRaises(MelodyError) as c: self.go()
        self.assertEqual(c.exception.code, "quota_exceeded")

    def test_not_found_from_song_q_falls_through_to_search(self):
        async def nf(q): raise MelodyError("not_found")
        self.m.quick_track = nf; self.many_result = [T("Kesariya")]
        self.go(); self.assertIn("many", [c[0] for c in self.calls])

class Memory(unittest.TestCase):
    def setUp(self):
        R._META.clear(); R._pending.clear(); R.configure(None, None)
    def test_remember_lookup_and_blank_input(self):
        R.remember("a" * 11, "  Kesariya  ", "Arijit", 268); R.remember("", "x"); R.remember("b" * 11, "")
        self.assertEqual(R.lookup("a" * 11), {"t": "Kesariya", "a": "Arijit", "d": 268}); self.assertIsNone(R.lookup("b" * 11))
    def test_lru_limit(self):
        old = R._MAX; R._MAX = 3
        try:
            for i in range(5): R.remember(f"id{i:09d}", f"t{i}")
            self.assertEqual(len(R._META), 3); self.assertIsNone(R.lookup("id000000000"))
        finally: R._MAX = old
    def test_batched_persistence_and_reload_after_restart(self):
        saved = []; store = {}
        R.configure(bulk_save=lambda items: (saved.append(list(items)), store.update({k: v for k, v in items})), load=lambda vid: store.get(vid))
        R._flusher_started = True                                       # no background thread in tests
        R.remember("a" * 11, "Kesariya", "Arijit", 268); R.remember("a" * 11, "Kesariya", "Arijit", 268); R.remember("b" * 11, "Tum Hi Ho")
        self.assertEqual(R.flush_now(), 2); self.assertEqual(len(saved), 1); self.assertEqual(R.flush_now(), 0)   # unchanged songs are not rewritten
        R._META.clear()                                                  # "Heroku restarted"
        self.assertEqual(R.lookup("a" * 11)["t"], "Kesariya")
    def test_failed_save_is_retried(self):
        calls = []
        def flaky(items):
            calls.append(1)
            if len(calls) == 1: raise RuntimeError("db down")
        R.configure(bulk_save=flaky); R._flusher_started = True
        R.remember("a" * 11, "x"); self.assertEqual(R.flush_now(), 0); self.assertEqual(R.flush_now(), 1)
    def test_oembed(self):
        class Resp: ok = True; 
        def fake_get(url, **kw):
            r = Resp(); r.json = lambda: {"title": "Kesariya", "author_name": "Arijit Singh - Topic"}; return r
        sys.modules["requests"] = types.SimpleNamespace(get=fake_get)
        try:
            self.assertEqual(R.oembed_meta("a" * 11), {"t": "Kesariya", "a": "Arijit Singh", "d": 0})
            self.assertEqual(R.lookup("a" * 11)["t"], "Kesariya")
            sys.modules["requests"] = types.SimpleNamespace(get=lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
            self.assertIsNone(R.oembed_meta("c" * 11))
        finally: sys.modules.pop("requests", None)


class SavedMatches(unittest.TestCase):
    def setUp(self):
        R._META.clear(); R._pending.clear(); R._MATCH.clear(); R._match_pending.clear(); R.configure(None, None, None, None)
        self.calls = []; outer = self
        class M: pass
        self.m = M(); self.m.MelodyError = MelodyError
        async def resolve(track_id=None, **k):
            outer.calls.append(("resolve", track_id))
            if track_id in outer.dead: raise MelodyError("not_found")
            if outer.fatal: raise MelodyError(outer.fatal)
            return NS(stream_url=f"https://api/s/{track_id}")
        async def quick(q): outer.calls.append(("quick", q)); return T("Kesariya")
        async def many(q, n): outer.calls.append(("many", q)); return outer.many_results.pop(0) if outer.many_results else []
        self.m.resolve, self.m.quick_track, self.m.search_many = resolve, quick, many
        self.dead, self.fatal, self.many_results = set(), None, []
        self.meta = {"t": "Kesariya", "a": "Arijit Singh", "d": 268}

    def link(self, meta=None, loader=None): return run(R.resolve_link("dQw4w9WgXcQ", meta, melody=self.m, meta_loader=loader))

    def test_title_only_search_finds_songs_whose_artist_spelling_differs(self):
        async def quick(q): self.calls.append(("quick", q)); return T("Unrelated", "Nobody", 90, "sv_zzzzzz1")
        self.m.quick_track = quick
        self.many_results = [[], [T("Kesariya", "Arijit Singh")]]                 # "title artist" finds nothing, "title" does
        self.assertTrue(self.link(self.meta).endswith("sv_AbC123"))
        self.assertEqual([c[1] for c in self.calls if c[0] == "many"], ["Kesariya Arijit Singh", "Kesariya"])

    def test_a_successful_match_is_saved_and_the_second_play_is_a_single_call(self):
        self.link(self.meta); self.assertEqual(R.lookup_match("dQw4w9WgXcQ"), "sv_AbC123")
        self.calls.clear(); self.link(None); self.assertEqual(self.calls, [("resolve", "sv_AbC123")])

    def test_stale_saved_match_is_forgotten_and_rematched_using_the_lazily_loaded_title(self):
        R.remember_match("dQw4w9WgXcQ", "sv_Old0001"); self.dead = {"sv_Old0001"}; loaded = []
        async def loader(): loaded.append(1); return self.meta
        url = self.link(None, loader)
        self.assertTrue(url.endswith("sv_AbC123")); self.assertEqual(loaded, [1]); self.assertEqual(R.lookup_match("dQw4w9WgXcQ"), "sv_AbC123")

    def test_quota_errors_do_not_throw_away_a_good_saved_match(self):
        R.remember_match("dQw4w9WgXcQ", "sv_Good001"); self.fatal = "quota_exceeded"
        with self.assertRaises(MelodyError): self.link(None)
        self.assertEqual(R.lookup_match("dQw4w9WgXcQ"), "sv_Good001")

    def test_no_title_and_no_saved_match_is_a_clean_no_match(self):
        with self.assertRaises(R.NoMatch): self.link(None)

    def test_matches_are_batched_to_the_database_and_deletions_are_sent_too(self):
        sent = []; store = {}
        R.configure(match_save=lambda items: (sent.append(list(items)), store.update({k: v for k, v in items if v})), match_load=store.get)
        R._flusher_started = True
        R.remember_match("a" * 11, "sv_One0001"); R.remember_match("a" * 11, "sv_One0001"); R.remember_match("b" * 11, "sv_Two0002")
        self.assertEqual(R.flush_now(), 2); self.assertEqual(len(sent), 1)
        R.forget_match("a" * 11); R.flush_now(); self.assertEqual(sent[-1], [("a" * 11, None)])
        R._MATCH.clear(); self.assertEqual(R.lookup_match("b" * 11), "sv_Two0002")           # reloaded after a restart

    def test_failed_match_saves_are_retried(self):
        n = []
        def flaky(items):
            n.append(1)
            if len(n) == 1: raise RuntimeError("db down")
        R.configure(match_save=flaky); R._flusher_started = True
        R.remember_match("a" * 11, "sv_One0001"); self.assertEqual(R.flush_now(), 0); self.assertEqual(R.flush_now(), 1)

if __name__ == "__main__":
    unittest.main()
