import ast, asyncio, importlib.util, logging, os, sys, time, types, unittest
from types import SimpleNamespace as NS

ROOT = os.path.join(os.path.dirname(__file__), "..", "ShizuMusic")
def stub(name, **kw):
    m = types.ModuleType(name); m.__dict__.update(kw); sys.modules[name] = m; return m
def run(c):
    loop = asyncio.new_event_loop()
    try: return loop.run_until_complete(c)
    finally: loop.close()

class RPCError(Exception): pass
class UserAlreadyParticipant(Exception): pass
stub("pyrogram"); stub("pyrogram.errors", RPCError=RPCError, UserAlreadyParticipant=UserAlreadyParticipant)
stub("pyrogram.types", Message=object)
calls = {"me": 0, "member": 0}
class FakeAssistant:
    async def get_me(self): calls["me"] += 1; return NS(id=777)
    async def get_chat_member(self, chat_id, uid):
        calls["member"] += 1
        if self.fail: raise RPCError("USER_NOT_PARTICIPANT")
        return NS(status="member")
    fail = False
FA = FakeAssistant()
pkg = stub("ShizuMusic", assistant=FA, bot=NS(), ASSISTANT_READY=True); pkg.__path__ = [ROOT]
spec = importlib.util.spec_from_file_location("ShizuMusic.utils.assistant", os.path.join(ROOT, "utils", "assistant.py"))
A = importlib.util.module_from_spec(spec); sys.modules["ShizuMusic.utils.assistant"] = A; spec.loader.exec_module(A)

class Cache(unittest.TestCase):
    def setUp(self): A._ASSISTANT_OK.clear(); A._me_id = None; calls.update(me=0, member=0); FA.fail = False

    def test_membership_is_remembered_for_the_ttl_then_expires(self):
        self.assertFalse(A.assistant_known_in(-1)); A.mark_assistant_in(-1); self.assertTrue(A.assistant_known_in(-1))
        A._ASSISTANT_OK[-1] = time.time() - 1; self.assertFalse(A.assistant_known_in(-1))

    def test_forget_and_chats_are_independent(self):
        A.mark_assistant_in(-1); A.mark_assistant_in(-2); A.forget_assistant(-1)
        self.assertFalse(A.assistant_known_in(-1)); self.assertTrue(A.assistant_known_in(-2)); A.forget_assistant(-99)

    def test_assistant_id_is_fetched_only_once(self):
        for _ in range(3): self.assertTrue(run(A.is_assistant_in(-1)))
        self.assertEqual(calls, {"me": 1, "member": 3})

    def test_a_missing_membership_is_not_cached_as_present(self):
        FA.fail = True; self.assertNotEqual(run(A.is_assistant_in(-1)), True); self.assertFalse(A.assistant_known_in(-1))

# ── degraded-mode alert (function extracted from __main__.py) ─────────────────
src = open(os.path.join(ROOT, "__main__.py"), encoding="utf-8").read()
node = next(n for n in ast.parse(src).body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_alert_assistant_down")
SENT = []
async def send_message(chat_id, text, parse_mode=None):
    SENT.append((chat_id, text, parse_mode))
    if FAIL_SEND: raise RuntimeError("blocked")
FAIL_SEND = False
ns = {"bot": NS(send_message=send_message), "config": NS(OWNER_ID=555), "ParseMode": NS(HTML="HTML"), "LOGGER": logging.getLogger("t")}
exec(compile(ast.Module([node], []), "main_fn", "exec"), ns)
alert = ns["_alert_assistant_down"]

class Alert(unittest.TestCase):
    def setUp(self):
        global FAIL_SEND; SENT.clear(); FAIL_SEND = False

    def test_session_revoked_gets_a_specific_message_with_the_fix(self):
        run(alert("Telegram says: [401 SESSION_REVOKED] - The authorization has been invalidated"))
        chat, text, mode = SENT[0]
        self.assertEqual((chat, mode), (555, "HTML")); self.assertIn("logged out", text); self.assertIn("gen_session.py", text)
        self.assertIn("STRING_SESSION", text); self.assertIn("stay online", text)

    def test_other_failures_get_a_generic_message(self):
        run(alert("FLOOD_WAIT 300")); self.assertIn("could not start", SENT[0][1]); self.assertNotIn("logged out", SENT[0][1])

    def test_a_failing_alert_never_raises(self):
        global FAIL_SEND; FAIL_SEND = True; run(alert("SESSION_REVOKED"))

    def test_very_long_errors_are_truncated(self):
        run(alert("SESSION_REVOKED " + "x" * 5000)); self.assertLess(len(SENT[0][1]), 1500)

class Wiring(unittest.TestCase):
    """Source-level checks that the degraded mode is really wired (the module is too heavy to import)."""
    def test_main_does_not_exit_when_the_assistant_fails_and_skips_voice_chat_parts(self):
        i = src.index("Assistant start failed"); block = src[i:i + 900]
        self.assertNotIn("return", block.split("# 7.")[0]); self.assertIn("await _alert_assistant_down", block)
        self.assertIn("if assistant_ok:", src[src.index("# 7."):src.index("# 7.") + 120])
        self.assertIn("if assistant_ok:", src[src.index("# 12."):src.index("# 12.") + 160])
        self.assertIn("ASSISTANT_READY, _pkg.ASSISTANT_ERROR = False", src)

    def test_play_refuses_politely_when_the_assistant_is_down(self):
        play = open(os.path.join(ROOT, "modules", "play.py"), encoding="utf-8").read()
        self.assertIn('getattr(_pkg, "ASSISTANT_READY", True)', play)

    def test_session_generator_script_exists_and_compiles(self):
        p = os.path.join(ROOT, "..", "tools", "gen_session.py"); ast.parse(open(p, encoding="utf-8").read())
        self.assertIn("export_session_string", open(p, encoding="utf-8").read())

if __name__ == "__main__":
    unittest.main()
