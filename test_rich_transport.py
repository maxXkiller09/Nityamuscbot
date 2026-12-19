import asyncio, importlib.util, json, os, sys, time, types, unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "ShizuMusic", "utils")

def _load(name, fname):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, fname))
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m
    spec.loader.exec_module(m); return m

# --- stub environment: config, package shells, httpx -------------------------
cfg = types.ModuleType("config"); cfg.BOT_TOKEN = "123:ABC"; cfg.RICH_MODE = "auto"
cfg.RICH_BUTTON_STYLES = 1; cfg.EPHEMERAL_REPLIES = 1
sys.modules["config"] = cfg
pkg = types.ModuleType("ShizuMusic"); pkg.__path__ = []
upkg = types.ModuleType("ShizuMusic.utils"); upkg.__path__ = []
sys.modules["ShizuMusic"], sys.modules["ShizuMusic.utils"] = pkg, upkg
rt = _load("ShizuMusic.utils.richtext", "richtext.py"); upkg.richtext = rt

class Resp:
    def __init__(self, body, status=200): self._b, self.status_code = body, status
    def json(self): return self._b

class ConnectError(Exception): pass
class TimeoutException(Exception): pass
class ConnectTimeout(TimeoutException): pass
httpx = types.ModuleType("httpx")
httpx.ConnectError, httpx.ConnectTimeout, httpx.TimeoutException = ConnectError, ConnectTimeout, TimeoutException
httpx.Timeout = lambda *a, **k: None
class FakeHttp:
    def __init__(self): self.script, self.calls = [], []
    async def post(self, url, **kw):
        self.calls.append((url, kw))
        item = self.script.pop(0)
        if isinstance(item, Exception): raise item
        return item
FAKE = FakeHttp()
httpx.AsyncClient = lambda **k: FAKE
sys.modules["httpx"] = httpx

rich = _load("ShizuMusic.utils.rich", "rich.py")

def ok(result): return Resp({"ok": True, "result": result})
def err(code, desc, **params): return Resp({"ok": False, "error_code": code, "description": desc,
                                              "parameters": params}, code)
SENT = {"message_id": 77, "chat": {"id": -100}, "rich_message": {"blocks": [
    {"type": "video", "video": {"file_id": "FID123"}}]}}
BLOCKS = [rt.paragraph("hi")]

def run(c): return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(c)

class Base(unittest.TestCase):
    def setUp(self):
        FAKE.script, FAKE.calls = [], []
        rich._breaker.reset(); rich.set_enabled(True); rich._RICH_IDS.clear()
        async def nosleep(_): pass
        self._sleep, rich.asyncio.sleep = rich.asyncio.sleep, nosleep
    def tearDown(self): rich.asyncio.sleep = self._sleep

class SendTests(Base):
    def test_send_builds_payload_and_extracts_media(self):
        FAKE.script = [ok(SENT)]
        s = run(rich.send_rich(-100, BLOCKS, reply_to=5, thread_id=9, effect_id="E"))
        url, kw = FAKE.calls[0]
        self.assertTrue(url.endswith("/bot123:ABC/sendRichMessage"))
        p = kw["json"]
        self.assertEqual(p["rich_message"], {"blocks": BLOCKS})
        self.assertEqual(p["reply_parameters"], {"message_id": 5, "allow_sending_without_reply": True})
        self.assertEqual((p["message_thread_id"], p["message_effect_id"]), (9, "E"))
        self.assertNotIn("disable_notification", p)           # None values are dropped
        self.assertEqual((s.id, s.chat.id, s.media), (77, -100, {"kind": "video", "file_id": "FID123"}))
        self.assertTrue(rich.is_rich_message(-100, 77))

    def test_429_is_retried_once(self):
        FAKE.script = [err(429, "Too Many Requests", retry_after=2), ok(SENT)]
        self.assertEqual(run(rich.send_rich(1, BLOCKS)).id, 77)
        self.assertEqual(len(FAKE.calls), 2)

    def test_timeout_never_retries_and_flags_unknown_delivery(self):
        FAKE.script = [TimeoutException()]
        with self.assertRaises(rich.BotApiError) as c: run(rich.send_rich(1, BLOCKS))
        self.assertTrue(c.exception.unknown_delivery); self.assertEqual(len(FAKE.calls), 1)

    def test_connect_error_retries(self):
        FAKE.script = [ConnectError(), ok(SENT)]
        self.assertEqual(run(rich.send_rich(1, BLOCKS)).id, 77)

    def test_multipart_upload(self):
        FAKE.script = [ok(SENT)]
        up = rt.Uploads(); up.add(__file__)
        run(rich.send_rich(1, [rt.video(__file__, uploads=rt.Uploads())], uploads=up))
        kw = FAKE.calls[0][1]
        self.assertIn("files", kw); self.assertIn("m0", kw["files"])
        self.assertIsInstance(kw["data"]["rich_message"], str)   # JSON-encoded form field
        json.loads(kw["data"]["rich_message"])

class BreakerTests(Base):
    def test_404_disables_permanently(self):
        FAKE.script = [err(404, "Not Found")]
        with self.assertRaises(rich.BotApiError): run(rich.send_rich(1, BLOCKS))
        self.assertFalse(rich.rich_enabled())

    def test_chat_problems_do_not_trip_breaker(self):
        for _ in range(8):
            FAKE.script = [err(403, "Forbidden: bot was blocked by the user")]
            with self.assertRaises(rich.BotApiError): run(rich.send_rich(1, BLOCKS))
        self.assertTrue(rich.rich_enabled())

    def test_five_content_failures_open_then_success_resets(self):
        for _ in range(4):
            FAKE.script = [err(400, "Bad Request: can't parse rich message")]
            with self.assertRaises(rich.BotApiError): run(rich.send_rich(1, BLOCKS))
        FAKE.script = [ok(SENT)]; run(rich.send_rich(1, BLOCKS))      # resets the streak
        for _ in range(5):
            FAKE.script = [err(400, "Bad Request: can't parse rich message")]
            with self.assertRaises(rich.BotApiError): run(rich.send_rich(1, BLOCKS))
        self.assertFalse(rich.rich_enabled())
        rich.set_enabled(True); self.assertTrue(rich.rich_enabled())

class EditTests(Base):
    def test_edit_not_modified_is_success(self):
        FAKE.script = [err(400, "Bad Request: message is not modified")]
        self.assertIsNone(run(rich.edit_rich(1, 2, BLOCKS)))
        self.assertTrue(rich.rich_enabled())

class FakeClient:
    def __init__(self):
        self.classic_sends, self.classic_edits = [], []
    async def send_message(self, chat_id, text, *a, **k):
        self.classic_sends.append((chat_id, text)); return "CLASSIC"
    async def edit_message_text(self, chat_id, message_id, text, *a, **k):
        self.classic_edits.append((chat_id, message_id)); return "CLASSIC_EDIT"

class Markup:                       # inline keyboard stand-in
    def __init__(self): self.inline_keyboard = []
class ReplyKb: pass                 # no inline_keyboard attribute

class WrapperTests(Base):
    def setUp(self):
        super().setUp(); self.c = FakeClient(); rich.install(self.c)

    def test_text_becomes_rich(self):
        FAKE.script = [ok(SENT)]
        r = run(self.c.send_message(5, "<b>Hello</b>", parse_mode="html", reply_to_message_id=3))
        self.assertIsInstance(r, rich.RichSent); self.assertEqual(self.c.classic_sends, [])
        self.assertEqual(FAKE.calls[0][1]["json"]["reply_parameters"]["message_id"], 3)

    def test_rejection_falls_back_to_classic(self):
        FAKE.script = [err(400, "Bad Request: can't parse rich message")]
        self.assertEqual(run(self.c.send_message(5, "hi")), "CLASSIC")

    def test_timeout_does_not_duplicate(self):
        FAKE.script = [TimeoutException()]
        with self.assertRaises(rich.BotApiError): run(self.c.send_message(5, "hi"))
        self.assertEqual(self.c.classic_sends, [])

    def test_reply_keyboard_markdown_entities_and_empty_stay_classic(self):
        for kw in ({"reply_markup": ReplyKb()}, {"parse_mode": "markdown"}, {"entities": [1]}):
            self.assertEqual(run(self.c.send_message(5, "hi", **kw)), "CLASSIC")
        self.assertEqual(run(self.c.send_message(5, "")), "CLASSIC")
        self.assertEqual(FAKE.calls, [])

    def test_disabled_means_classic(self):
        rich.set_enabled(False)
        self.assertEqual(run(self.c.send_message(5, "hi")), "CLASSIC")

    def test_oversized_text_falls_back(self):
        self.assertEqual(run(self.c.send_message(5, "x" * 40000)), "CLASSIC")

    def test_edit_known_rich_message_uses_rich(self):
        rich._mark(5, 9); FAKE.script = [ok(True)]
        r = run(self.c.edit_message_text(5, 9, "new"))
        self.assertIsInstance(r, rich.RichSent); self.assertEqual(self.c.classic_edits, [])

    def test_edit_not_modified_on_rich_message_is_quiet(self):
        rich._mark(5, 9); FAKE.script = [err(400, "Bad Request: message is not modified")]
        self.assertIsInstance(run(self.c.edit_message_text(5, 9, "same")), rich.RichSent)

    def test_edit_unknown_message_is_classic_first(self):
        self.assertEqual(run(self.c.edit_message_text(5, 9, "x")), "CLASSIC_EDIT")

    def test_unknown_message_retries_rich_when_classic_refuses(self):
        async def boom(*a, **k): raise RuntimeError("MESSAGE_EDIT_FORBIDDEN")
        self.c.edit_message_text = boom; rich.install(self.c)
        FAKE.script = [ok(True)]
        self.assertIsInstance(run(self.c.edit_message_text(5, 9, "x")), rich.RichSent)

class RichSentTests(Base):
    def test_duck_typing_matches_text_message(self):
        s = rich.RichSent(FakeClient(), 1, 2)
        self.assertEqual((s.id, s.chat.id), (2, 1))
        for a in ("photo", "video", "animation", "text", "caption", "from_user"):
            self.assertIsNone(getattr(s, a))
        self.assertFalse(hasattr(s, "data"))     # msg_edit uses hasattr(x, "data") to spot callbacks

    def test_edit_text_goes_through_rich_edit(self):
        FAKE.script = [ok(True)]
        s = rich.RichSent(FakeClient(), 1, 2)
        run(s.edit_text("<i>new</i>", disable_web_page_preview=True))
        self.assertEqual(FAKE.calls[0][1]["json"]["message_id"], 2)

    def test_ephemeral_reply(self):
        FAKE.script = [ok({"message_id": 1, "chat": {"id": 5}})]
        answered = []
        class CQ:
            id = "cbq9"; message = types.SimpleNamespace(chat=types.SimpleNamespace(id=5)); _client = None
            async def answer(self, *a, **k): answered.append(1)
        self.assertTrue(run(rich.reply_ephemeral(CQ(), BLOCKS)))
        self.assertEqual(FAKE.calls[0][1]["json"]["ephemeral_message_parameters"], {"callback_query_id": "cbq9"})
        self.assertEqual(answered, [1])
        self.assertFalse(rich.is_rich_message(5, 1))    # ephemeral messages are not editable/registered

    def test_ephemeral_failure_returns_false(self):
        FAKE.script = [err(400, "Bad Request: ephemeral not supported")]
        class CQ:
            id = "x"; message = types.SimpleNamespace(chat=types.SimpleNamespace(id=5)); _client = None
        self.assertFalse(run(rich.reply_ephemeral(CQ(), BLOCKS)))

class EmojiAndMediaTests(Base):
    def setUp(self):
        super().setUp(); rich._emoji_allowed = True; rich._bad_ids.clear(); rich._emoji_streak = 0; rich._emoji_retry_at = 0.0

    def test_single_bad_id_is_learned_and_does_not_disable_emoji_for_everyone(self):
        blocks = [rt.heading(rt.emoji(1, "🎧"), " hi")]
        FAKE.script = [err(400, "Bad Request: RICH_MESSAGE_EMOJI_INVALID"), ok(SENT)]
        s = run(rich.send_rich(1, blocks))
        self.assertEqual(s.id, 77); self.assertEqual(len(FAKE.calls), 2)
        self.assertNotIn("custom_emoji", json.dumps(FAKE.calls[1][1]["json"]))
        self.assertEqual(rich.bad_emoji_ids(), {"1"})
        self.assertTrue(rich.custom_emoji_allowed())              # NOT switched off globally any more
        # another message: the bad id is stripped up front (one request), a DIFFERENT id is still sent
        FAKE.calls.clear(); FAKE.script = [ok(SENT)]
        run(rich.send_rich(1, [rt.paragraph(rt.emoji(1, "🎧"), rt.emoji(2, "🎵"))]))
        body = json.dumps(FAKE.calls[0][1]["json"])
        self.assertEqual(len(FAKE.calls), 1); self.assertIn('"custom_emoji_id": "2"', body); self.assertNotIn('"custom_emoji_id": "1"', body)

    def test_streak_of_rejections_switches_emoji_off_and_a_success_resets_the_streak(self):
        multi = lambda: [rt.paragraph(rt.emoji(7, "🎧"), rt.emoji(8, "🎵"))]     # 2 ids: cannot tell which is bad
        for _ in range(2):
            FAKE.script = [err(400, "RICH_MESSAGE_EMOJI_INVALID"), ok(SENT)]; run(rich.send_rich(1, multi()))
        FAKE.script = [ok(SENT)]; run(rich.send_rich(1, multi()))             # a custom-emoji message succeeded
        self.assertEqual(rich._emoji_streak, 0); self.assertTrue(rich.custom_emoji_allowed())
        for _ in range(3):
            FAKE.script = [err(400, "RICH_MESSAGE_EMOJI_INVALID"), ok(SENT)]; run(rich.send_rich(1, multi()))
        self.assertFalse(rich.custom_emoji_allowed())                          # 3 in a row -> off (re-probed later)

    def test_emoji_errors_never_trip_the_breaker(self):
        for _ in range(10):
            rich._emoji_allowed = True; rich._bad_ids.clear()
            FAKE.script = [err(400, "RICH_MESSAGE_EMOJI_INVALID"), ok(SENT)]
            run(rich.send_rich(1, [rt.paragraph(rt.emoji(1, "x"))]))
        self.assertTrue(rich.rich_enabled())

    def test_media_errors_do_not_trip_the_breaker(self):
        for _ in range(8):
            FAKE.script = [err(400, "Bad Request: RICH_MESSAGE_DOCUMENT_INVALID")]
            with self.assertRaises(rich.BotApiError): run(rich.send_rich(1, BLOCKS))
        self.assertTrue(rich.rich_enabled())

    def test_edit_retries_without_emoji_too(self):
        FAKE.script = [err(400, "RICH_MESSAGE_EMOJI_INVALID"), ok(True)]
        run(rich.edit_rich(1, 2, [rt.paragraph(rt.emoji(1, "x"))]))
        self.assertEqual(len(FAKE.calls), 2)

    def test_send_rich_refuses_when_paused_instead_of_hitting_the_api(self):
        rich.set_enabled(False)
        with self.assertRaises(rich.BotApiError): run(rich.send_rich(1, BLOCKS))
        self.assertEqual(FAKE.calls, [])

    def test_wrapper_start_page_style_message_with_icons_succeeds_via_retry(self):
        class B:
            text = "Play"; callback_data = "p"; url = None; web_app = None; login_url = None; copy_text = None
            switch_inline_query = None; switch_inline_query_current_chat = None; style = None
            icon_custom_emoji_id = "99"
        class M: inline_keyboard = [[B()]]
        c = FakeClient(); rich.install(c)
        FAKE.script = [err(400, "RICH_MESSAGE_EMOJI_INVALID"), ok(SENT)]
        r = run(c.send_message(5, "hello", reply_markup=M()))
        self.assertIsInstance(r, rich.RichSent); self.assertEqual(c.classic_sends, [])

    def test_httpx_token_logging_is_silenced(self):
        import logging
        self.assertGreaterEqual(logging.getLogger("httpx").level, logging.WARNING)


class PolicyTests(Base):
    def setUp(self):
        super().setUp(); rich._emoji_allowed = False; rich._emoji_retry_at = 0.0; rich._emoji_forced_off = False
        em = types.ModuleType("ShizuMusic.utils.emoji"); em._ACTIVE = {"🎧": "111", "⏸": "222"}
        sys.modules["ShizuMusic.utils.emoji"] = em; upkg.emoji = em
        em.upgrade_html = lambda t: t.replace("🎧", '<emoji id="111">🎧</emoji>'); em.has_custom_emoji = lambda: True
        cfg.RICH_PREFER_PREMIUM = 1
    def tearDown(self):
        super().tearDown(); rich._emoji_allowed = True; sys.modules.pop("ShizuMusic.utils.emoji", None)

    def test_premium_message_stays_classic_while_custom_emoji_are_refused(self):
        c = FakeClient(); rich.install(c)
        self.assertEqual(run(c.send_message(5, "🎧 hello")), "CLASSIC"); self.assertEqual(FAKE.calls, [])

    def test_message_without_premium_emoji_still_goes_rich(self):
        c = FakeClient(); rich.install(c); FAKE.script = [ok(SENT)]
        self.assertIsInstance(run(c.send_message(5, "plain words")), rich.RichSent)

    def test_prefer_premium_off_sends_rich_with_normal_emoji(self):
        cfg.RICH_PREFER_PREMIUM = 0
        c = FakeClient(); rich.install(c); FAKE.script = [ok(SENT)]
        self.assertIsInstance(run(c.send_message(5, "🎧 hello")), rich.RichSent)
        self.assertNotIn("custom_emoji", json.dumps(FAKE.calls[0][1]["json"]))

    def test_custom_emoji_are_reprobed_after_cooldown(self):
        rich._disable_emoji("x"); self.assertFalse(rich.custom_emoji_allowed())
        rich._emoji_retry_at = time.time() - 1; self.assertTrue(rich.custom_emoji_allowed())

    def test_env_off_means_never(self):
        rich._emoji_forced_off = True; rich._emoji_retry_at = time.time() - 1
        self.assertFalse(rich.custom_emoji_allowed())

    def test_icon_alt_reverse_lookup(self):
        self.assertEqual(rich.icon_alt("222"), "⏸"); self.assertIsNone(rich.icon_alt("999"))

    def _emoji_table(self, n):
        em = sys.modules["ShizuMusic.utils.emoji"]; em._ACTIVE = {chr(0x1F600 + i): str(100 + i) for i in range(n)}
        return em._ACTIVE

    def test_scan_all_good_is_one_message_that_is_deleted(self):
        self._emoji_table(10)
        FAKE.script = [ok({"message_id": 5, "chat": {"id": 1}}), ok(True)]          # send, delete
        res = run(rich.scan_custom_emoji(1))
        self.assertEqual((res["total"], len(res["good"]), res["bad"]), (10, 10, []))
        self.assertTrue(FAKE.calls[0][0].endswith("sendRichMessage")); self.assertTrue(FAKE.calls[1][0].endswith("deleteMessage"))
        self.assertTrue(rich.custom_emoji_allowed()); self.assertNotIn("•", json.dumps(FAKE.calls[0][1]["json"]))

    def test_scan_isolates_exactly_the_bad_ids_by_bisection(self):
        table = self._emoji_table(8); bad_id = "103"
        async def fake_api(method, payload=None, **kw):
            if method == "deleteMessage": return True
            body = json.dumps(payload["rich_message"])
            if f'"custom_emoji_id": "{bad_id}"' in body: raise rich.BotApiError(400, "Bad Request: RICH_MESSAGE_EMOJI_INVALID")
            return {"message_id": 9, "chat": {"id": 1}}
        orig, rich.api = rich.api, fake_api
        try: res = run(rich.scan_custom_emoji(1))
        finally: rich.api = orig
        self.assertEqual([i for _, i in res["bad"]], [bad_id]); self.assertEqual(len(res["good"]), 7)
        self.assertEqual(rich.bad_emoji_ids(), {bad_id}); self.assertTrue(rich.custom_emoji_allowed())

    def test_scan_all_refused_switches_emoji_off(self):
        self._emoji_table(3)
        async def fake_api(method, payload=None, **kw): raise rich.BotApiError(400, "RICH_MESSAGE_EMOJI_INVALID")
        orig, rich.api = rich.api, fake_api
        try: res = run(rich.scan_custom_emoji(1))
        finally: rich.api = orig
        self.assertEqual((len(res["good"]), len(res["bad"])), (0, 3)); self.assertFalse(rich.custom_emoji_allowed())

    def test_scan_stops_on_non_emoji_errors(self):
        self._emoji_table(3); FAKE.script = [err(403, "Forbidden: bot was blocked by the user")]
        res = run(rich.scan_custom_emoji(1)); self.assertIn("blocked", res["error"])

    def test_scan_without_configured_emoji(self):
        self._emoji_table(0); self.assertEqual(run(rich.scan_custom_emoji(1))["total"], 0)

if __name__ == "__main__":
    unittest.main()
