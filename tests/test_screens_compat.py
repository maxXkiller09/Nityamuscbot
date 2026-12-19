import importlib.util, json, os, re, sys, types, unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "ShizuMusic", "utils")
def _load(name, fname):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, fname))
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m

cfg = types.ModuleType("config"); cfg.PLAYER_MEDIA_SPOILER = 0; sys.modules["config"] = cfg
pkg = types.ModuleType("ShizuMusic"); pkg.__path__ = []
upkg = types.ModuleType("ShizuMusic.utils"); upkg.__path__ = []
sys.modules.update({"ShizuMusic": pkg, "ShizuMusic.utils": upkg})
fm = types.ModuleType("ShizuMusic.utils.formatters")
fm.fmt_time = lambda s: f"{int(s)//60}:{int(s)%60:02d}"
fm.short = lambda t, n: t if len(t) <= n else t[: n - 1] + "…"
sys.modules["ShizuMusic.utils.formatters"] = fm
rt = _load("ShizuMusic.utils.richtext", "richtext.py"); upkg.richtext = rt
em = types.ModuleType("ShizuMusic.utils.emoji")
em._ACTIVE = {"🎧": "111", "⏸": "222"}
em.split_button_icon = lambda t: (t[2:], "222") if t.startswith("⏸ ") else (t, None)
sys.modules["ShizuMusic.utils.emoji"] = em
sc = _load("ShizuMusic.utils.screens", "screens.py")
cp = _load("compat", "compat.py")

SONG = {"title": 'AC<3DC & "Live" ✨', "url": "https://youtu.be/x", "duration": "3:45",
        "requester": "Ravi", "requester_id": 42, "id": "abc"}
HANDLED = {"pause", "resume", "loop", "skip", "stop", "fav|add", "shuffle", "queue", "close_player"}

def buttons(blocks):
    return [b for blk in blocks if blk["type"] == "buttons" for b in blk["buttons"]]

class PlayerScreen(unittest.TestCase):
    def test_valid_json_and_limits(self):
        blocks = sc.player_blocks(SONG, elapsed=83, total=225, loop=-1,
                                  next_song={"title": "Next"}, queue_len=3)
        json.dumps(blocks); rt.validate(blocks)

    def test_callbacks_match_existing_handlers(self):
        for paused in (False, True):
            cbs = {b["callback_data"] for b in buttons(sc.player_blocks(SONG, elapsed=0, total=1, paused=paused))}
            self.assertTrue(cbs <= HANDLED, cbs - HANDLED)
        self.assertEqual({"pause", "resume"} & cbs, {"resume"})

    def test_title_with_markup_chars_is_literal(self):
        blocks = sc.player_blocks(SONG, elapsed=0, total=225)
        title = blocks[1]["text"]["text"]
        self.assertEqual(title["text"], 'AC<3DC & "Live" ✨')
        self.assertEqual(title["url"], "https://youtu.be/x")

    def test_loop_state_shows_in_button_and_table(self):
        b = buttons(sc.player_blocks(SONG, elapsed=0, total=1, loop=2))[1]
        self.assertEqual((b["callback_data"], b["style"]), ("loop", "success"))
        self.assertIn("2x", rt.plain(b["text"]))

    def test_custom_emoji_and_plain_variant(self):
        on = sc.player_blocks(SONG, elapsed=0, total=1, custom=True)
        off = sc.player_blocks(SONG, elapsed=0, total=1, custom=False)
        self.assertIn("custom_emoji", json.dumps(on))
        self.assertNotIn("custom_emoji", json.dumps(off))

    def test_styles_off_removes_colours(self):
        bs = buttons(sc.player_blocks(SONG, elapsed=0, total=1, styles=False))
        self.assertTrue(all("style" not in b for b in bs))

    def test_progress(self):
        self.assertEqual(sc.progress_text(0, 100, 4), "▱▱▱▱  0:00 / 1:40")
        self.assertTrue(sc.progress_text(50, 100, 4).startswith("▰▰▱▱"))
        self.assertTrue(sc.progress_text(999, 100, 4).startswith("▰▰▰▰"))   # clamps
        self.assertIn("live", sc.progress_text(5, 0))

    def test_media_block(self):
        self.assertEqual(sc.media_block("video", "FID")["video"]["media"], "FID")

class QueueScreen(unittest.TestCase):
    def test_queue_post(self):
        blocks = sc.queue_blocks(SONG, 2, "07:30")
        json.dumps(blocks); rt.validate(blocks)
        self.assertEqual([b["callback_data"] for b in buttons(blocks)], ["qrm|abc", "qnext|abc"])

class Compat(unittest.TestCase):
    def test_legacy_kwargs_rewritten_for_modern_signature(self):
        def modern(text, link_preview_options=None, reply_parameters=None): ...
        out = cp.adapt_kwargs(modern, {"text": "x", "disable_web_page_preview": True,
                                       "reply_to_message_id": 5},
                              make_lpo=lambda d: ("LPO", d), make_reply=lambda m: ("RP", m))
        self.assertEqual(out, {"text": "x", "link_preview_options": ("LPO", True),
                               "reply_parameters": ("RP", 5)})

    def test_legacy_kwargs_untouched_when_supported(self):
        def old(text, disable_web_page_preview=False, reply_to_message_id=None): ...
        kw = {"disable_web_page_preview": True, "reply_to_message_id": 1}
        self.assertEqual(cp.adapt_kwargs(old, kw), kw)

    def test_unsupported_and_unmappable_are_dropped_not_crashing(self):
        def bare(text): ...
        self.assertEqual(cp.adapt_kwargs(bare, {"text": "x", "disable_web_page_preview": True}), {"text": "x"})

    def test_wrapper_calls_through(self):
        async def edit_text(text, link_preview_options=None): return (text, link_preview_options)
        import asyncio
        w = cp.wrap(edit_text); self.assertIs(cp.wrap(w), w)         # idempotent
        loop = asyncio.new_event_loop()
        try:
            r = loop.run_until_complete(w("hi", disable_web_page_preview=True))
        finally: loop.close()
        self.assertEqual(r[0], "hi")          # no TypeError (the bug from your log)

class SubprocessShim(unittest.TestCase):
    def test_kill_after_exit_does_not_raise(self):
        import asyncio as aio
        async def scenario():
            proc = await aio.create_subprocess_exec(sys.executable, "-c", "pass",
                                                    stdout=aio.subprocess.PIPE, stderr=aio.subprocess.PIPE)
            await proc.communicate()
            proc.kill(); proc.terminate()          # pytgcalls does this on an already-finished ffprobe
            return True
        cp.install_subprocess_patch()
        loop = aio.new_event_loop()
        try: self.assertTrue(loop.run_until_complete(scenario()))
        finally: loop.close()

    def test_patch_is_idempotent_and_still_kills_live_processes(self):
        import asyncio as aio
        cp.install_subprocess_patch(); self.assertFalse(cp.install_subprocess_patch())
        async def scenario():
            proc = await aio.create_subprocess_exec(sys.executable, "-c", "import time; time.sleep(30)")
            proc.kill(); await proc.wait(); return proc.returncode
        loop = aio.new_event_loop()
        try: self.assertNotEqual(loop.run_until_complete(scenario()), 0)
        finally: loop.close()


if __name__ == "__main__":
    unittest.main()
