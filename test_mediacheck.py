import asyncio, importlib.util, os, shutil, struct, sys, tempfile, unittest, wave

spec = importlib.util.spec_from_file_location("mediacheck", os.path.join(os.path.dirname(__file__), "..", "ShizuMusic", "utils", "mediacheck.py"))
mc = importlib.util.module_from_spec(spec); sys.modules["mediacheck"] = mc; spec.loader.exec_module(mc)

def run(c):
    loop = asyncio.new_event_loop()
    try: return loop.run_until_complete(c)
    finally: loop.close()

TMP = tempfile.mkdtemp()
def write(name, data):
    p = os.path.join(TMP, name); open(p, "wb").write(data); return p
def make_wav(name):
    p = os.path.join(TMP, name)
    with wave.open(p, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\x00\x00" * 8000 * 3)
    return p

class Sniff(unittest.TestCase):
    def test_real_formats_pass(self):
        pad = b"\x00" * 9000
        for name, head in {"m4a": b"\x00\x00\x00\x18ftypM4A ", "mp3-id3": b"ID3\x03\x00", "mp3-frame": b"\xff\xfb\x90\x00",
                           "adts": b"\xff\xf1\x50\x80", "ogg": b"OggS\x00", "flac": b"fLaC", "wav": b"RIFF\x00\x00\x00\x00WAVE",
                           "webm": b"\x1a\x45\xdf\xa3"}.items():
            ok, why = mc.sniff(write(name, head + pad)); self.assertTrue(ok, (name, why))

    def test_error_pages_are_rejected_with_a_readable_reason(self):
        pad = b" " * 9000
        for name, body in {"html": b"<!DOCTYPE html><html><body>502 Bad Gateway</body></html>", "json": b'{"ok": false, "error": {"code": "x"}}',
                           "err": b"Error: not found", "ws": b"\n\n  <html>"}.items():
            ok, why = mc.sniff(write(name, body + pad)); self.assertFalse(ok, name); self.assertIn("not media", why)

    def test_too_small_and_missing(self):
        self.assertFalse(mc.sniff(write("tiny", b"ftypM4A " * 10))[0])
        ok, why = mc.sniff(os.path.join(TMP, "nope")); self.assertFalse(ok); self.assertIn("unreadable", why)

    def test_unknown_signature_is_allowed_ffprobe_decides(self):
        self.assertTrue(mc.sniff(write("unk", b"\x01\x02\x03\x04" * 3000))[0])

@unittest.skipUnless(shutil.which("ffprobe"), "ffprobe not installed")
class Probe(unittest.TestCase):
    def test_real_audio_passes(self):
        ok, msg = run(mc.probe(make_wav("good.wav"))); self.assertTrue(ok, msg)

    def test_fake_mp4_header_with_garbage_fails_with_ffprobes_own_message(self):
        p = write("fake.m4a", b"\x00\x00\x00\x18ftypM4A " + os.urandom(20000))
        self.assertTrue(mc.sniff(p)[0])                       # passes the cheap check...
        ok, msg = run(mc.probe(p)); self.assertFalse(ok); self.assertTrue(msg)   # ...ffprobe catches it

    def test_html_file_fails(self):
        ok, msg = run(mc.probe(write("e.m4a", b"<html>" + b" " * 9000))); self.assertFalse(ok)

    def test_missing_file_fails(self):
        self.assertFalse(run(mc.probe(os.path.join(TMP, "missing.m4a")))[0])

class NoFfprobe(unittest.TestCase):
    def test_skips_when_binary_missing(self):
        old = shutil.which; mc.shutil.which = lambda *_: None
        try: ok, msg = run(mc.probe("x")); self.assertTrue(ok); self.assertIn("skipped", msg)
        finally: mc.shutil.which = old


class ToolVsFile(unittest.TestCase):
    def test_broken_tool_messages_are_recognised(self):
        for m in ("/app/.apt/usr/bin/ffprobe: error while loading shared libraries: libblas.so.3: cannot open shared object file: No such file or directory",
                  "ffprobe could not start (OSError)", "ffprobe: Exec format error", "bash: ffprobe: Permission denied",
                  "ffprobe: /lib/x86_64-linux-gnu/libc.so.6: version `GLIBC_2.38' not found"):
            self.assertTrue(mc.is_tool_failure(m), m)

    def test_bad_file_messages_are_not_tool_failures(self):
        for m in ("Invalid data found when processing input", "moov atom not found", "no audio/video streams found",
                  "ffprobe exit 1, no output", "", None):
            self.assertFalse(mc.is_tool_failure(m), m)

if __name__ == "__main__":
    unittest.main()
