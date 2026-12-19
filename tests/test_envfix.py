import importlib.util, os, stat, sys, tempfile, unittest

spec = importlib.util.spec_from_file_location("envfix", os.path.join(os.path.dirname(__file__), "..", "ShizuMusic", "utils", "envfix.py"))
ef = importlib.util.module_from_spec(spec); sys.modules["envfix"] = ef; spec.loader.exec_module(ef)

LIB = "libpulsecommon-16.1.so"
ERR = f"error while loading shared libraries: {LIB}: cannot open shared object file: No such file or directory"

def fake_apt():
    """A tree like Heroku's /app/.apt, with the library in the pulseaudio sub-folder and a fake
    ffprobe/ffmpeg that behave like the real ones: they only start if the library folder is on LD_LIBRARY_PATH."""
    root = tempfile.mkdtemp()
    pulse = os.path.join(root, "usr/lib/x86_64-linux-gnu/pulseaudio"); os.makedirs(pulse)
    open(os.path.join(pulse, LIB), "w").close()
    os.makedirs(os.path.join(root, "usr/lib/x86_64-linux-gnu"), exist_ok=True)
    open(os.path.join(root, "usr/lib/x86_64-linux-gnu", "libother.so.1"), "w").close()
    bindir = os.path.join(root, "usr/bin"); os.makedirs(bindir)
    for exe in ("ffprobe", "ffmpeg"):
        p = os.path.join(bindir, exe)
        open(p, "w").write(f'#!/bin/sh\ncase ":$LD_LIBRARY_PATH:" in *pulseaudio:*) echo "{exe} version 6.1"; exit 0;; esac\n'
                           f'echo "{os.path.join(bindir, exe)}: {ERR}" >&2; exit 127\n')
        os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
    return root, pulse, bindir

class Base(unittest.TestCase):
    def setUp(self):
        self._env = dict(os.environ); self.root, self.pulse, self.bindir = fake_apt()
        os.environ["PATH"] = self.bindir + ":" + os.environ["PATH"]; os.environ.pop("LD_LIBRARY_PATH", None); os.environ["FFMPEG_AUTO_DOWNLOAD"] = "0"
    def tearDown(self):
        os.environ.clear(); os.environ.update(self._env)

class Fix(Base):
    def test_the_exact_heroku_failure_is_fixed_automatically(self):
        import subprocess                                                 # proves the simulation reproduces the bug
        r = subprocess.run(["ffprobe", "-version"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 127); self.assertIn(LIB, r.stderr)
        ok, msg = ef.ensure_ffmpeg_works(roots=[self.root])
        self.assertTrue(ok, msg); self.assertIn(self.pulse, os.environ["LD_LIBRARY_PATH"].split(":"))
        self.assertEqual(subprocess.run(["ffprobe", "-version"], capture_output=True).returncode, 0)

    def test_child_processes_inherit_the_fixed_path(self):
        import asyncio
        ef.ensure_ffmpeg_works(roots=[self.root])
        async def go():
            p = await asyncio.create_subprocess_exec("ffmpeg", "-version", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, _ = await p.communicate(); return p.returncode, out
        loop = asyncio.new_event_loop()
        try: rc, out = loop.run_until_complete(go())
        finally: loop.close()
        self.assertEqual(rc, 0); self.assertIn(b"6.1", out)

    def test_path_is_appended_never_prepended(self):
        os.environ["LD_LIBRARY_PATH"] = "/app/.apt/usr/lib/x86_64-linux-gnu:/other"
        ef.ensure_ffmpeg_works(roots=[self.root])
        parts = os.environ["LD_LIBRARY_PATH"].split(":")
        self.assertEqual(parts[:2], ["/app/.apt/usr/lib/x86_64-linux-gnu", "/other"]); self.assertEqual(parts[-1], self.pulse)

    def test_idempotent(self):
        ef.ensure_ffmpeg_works(roots=[self.root]); once = os.environ["LD_LIBRARY_PATH"]
        ef.ensure_ffmpeg_works(roots=[self.root]); self.assertEqual(os.environ["LD_LIBRARY_PATH"], once)

class Heal(Base):
    def test_find_library_and_heal_from_error_text(self):
        self.assertEqual(ef.find_library(LIB, [self.root]), self.pulse)
        self.assertIsNone(ef.find_library("libnope.so", [self.root]))
        self.assertTrue(ef.heal(ERR, [self.root])); self.assertFalse(ef.heal(ERR, [self.root]))   # second time: nothing to add
        self.assertFalse(ef.heal("some other error", [self.root]))

    def test_heals_a_library_in_an_unexpected_folder(self):
        odd = os.path.join(self.root, "usr/lib/x86_64-linux-gnu/weird/sub"); os.makedirs(odd)
        open(os.path.join(odd, "libweird.so.2"), "w").close()
        self.assertTrue(ef.heal("ffmpeg: error while loading shared libraries: libweird.so.2: cannot open shared object file", [self.root]))
        self.assertIn(odd, os.environ["LD_LIBRARY_PATH"])

class Failures(Base):
    def test_unfixable_library_is_reported_with_the_real_reason(self):
        import shutil; shutil.rmtree(self.pulse)              # library genuinely absent from .apt
        ok, msg = ef.ensure_ffmpeg_works(roots=[self.root])
        self.assertFalse(ok); self.assertIn(LIB, msg)

    def test_missing_binary_is_reported(self):
        os.environ["PATH"] = "/nonexistent"
        ok, msg = ef.ensure_ffmpeg_works(roots=[self.root]); self.assertFalse(ok); self.assertIn("not found", msg)

    def test_no_apt_dir_at_all_does_not_crash(self):
        os.environ["PATH"] = "/usr/bin:/bin"
        self.assertIsInstance(ef.ensure_ffmpeg_works(roots=[]), tuple)

def make_static(root_name="vendor"):
    d = tempfile.mkdtemp(); sd = os.path.join(d, "ffmpeg"); os.makedirs(sd)
    for exe in ("ffprobe", "ffmpeg"):
        p = os.path.join(sd, exe)
        with open(p, "w") as f: f.write(f'#!/bin/sh\necho "{exe} static 6.1"; exit 0\n')
        os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
    return sd

class StaticFallback(Base):
    def test_switches_to_the_static_build_when_the_apt_one_cannot_be_fixed(self):
        import shutil, subprocess
        shutil.rmtree(self.pulse)                               # libpulse genuinely missing -> apt ffprobe is hopeless
        static = make_static()
        ok, msg = ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[static])
        self.assertTrue(ok, msg)
        self.assertEqual(os.path.dirname(shutil.which("ffprobe")), static)     # static dir now FIRST on PATH
        self.assertIn(b"static", subprocess.run(["ffprobe", "-version"], capture_output=True).stdout)

    def test_apt_build_is_kept_when_it_can_be_fixed(self):
        import shutil
        static = make_static()
        ok, _ = ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[static])
        self.assertTrue(ok); self.assertEqual(os.path.dirname(shutil.which("ffprobe")), self.bindir)

    def test_failure_message_tells_the_owner_what_to_do(self):
        import shutil
        shutil.rmtree(self.pulse)
        ok, msg = ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[])
        self.assertFalse(ok); self.assertIn("heroku-buildpack-ffmpeg-latest", msg); self.assertIn("FFMPEG_AUTO_DOWNLOAD", msg)

    def test_broken_static_dir_is_ignored(self):
        import shutil
        shutil.rmtree(self.pulse)
        d = tempfile.mkdtemp(); p = os.path.join(d, "ffprobe")
        with open(p, "w") as f: f.write("#!/bin/sh\nexit 1\n")
        os.chmod(p, 0o755)
        self.assertFalse(ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[d])[0])

    def test_pulse_report(self):
        self.assertIn("libpulsecommon", ef.pulse_report([self.root]))
        self.assertIn("NOT found", ef.pulse_report([tempfile.mkdtemp()]))


def fake_apt_two_libs():
    """Exactly what your log shows: pulse folder missing from the path AND libblas.so.3 only present as the
    versioned file + a dangling alternatives symlink (as left by the apt buildpack)."""
    root = tempfile.mkdtemp(); lib = os.path.join(root, "usr/lib/x86_64-linux-gnu")
    pulse = os.path.join(lib, "pulseaudio"); blas = os.path.join(lib, "blas"); os.makedirs(pulse); os.makedirs(blas)
    open(os.path.join(pulse, "libpulsecommon-16.1.so"), "w").close()
    open(os.path.join(blas, "libblas.so.3.12.0"), "w").close()
    os.symlink("/etc/alternatives/shizu-test-does-not-exist-libblas.so.3", os.path.join(blas, "libblas.so.3"))   # dangling, like Heroku's
    bindir = os.path.join(root, "usr/bin"); os.makedirs(bindir)
    for exe in ("ffprobe", "ffmpeg"):
        p = os.path.join(bindir, exe)
        with open(p, "w") as f:
            f.write(f"""#!/bin/sh
need() {{ for d in $(echo "$LD_LIBRARY_PATH" | tr ':' ' '); do [ -e "$d/$1" ] && return 0; done; return 1; }}
need libpulsecommon-16.1.so || {{ echo "{p}: error while loading shared libraries: libpulsecommon-16.1.so: cannot open shared object file: No such file or directory" >&2; exit 127; }}
need libblas.so.3 || {{ echo "{p}: error while loading shared libraries: libblas.so.3: cannot open shared object file: No such file or directory" >&2; exit 127; }}
echo "{exe} version 6.1"
""")
        os.chmod(p, 0o755)
    return root, bindir

class BlasShim(unittest.TestCase):
    def setUp(self):
        self._env = dict(os.environ); self._shim = ef.SHIM_DIR; ef.SHIM_DIR = os.path.join(tempfile.mkdtemp(), "shizu-libs")
        self.root, self.bindir = fake_apt_two_libs()
        os.environ["PATH"] = self.bindir + ":" + os.environ["PATH"]; os.environ.pop("LD_LIBRARY_PATH", None); os.environ["FFMPEG_AUTO_DOWNLOAD"] = "0"
    def tearDown(self):
        os.environ.clear(); os.environ.update(self._env); ef.SHIM_DIR = self._shim

    def test_your_exact_log_scenario_is_repaired_automatically(self):
        import subprocess
        r = subprocess.run(["ffprobe", "-version"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 127)                                      # simulation reproduces the failure
        ok, msg = ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[])
        self.assertTrue(ok, msg)
        self.assertEqual(subprocess.run(["ffprobe", "-version"], capture_output=True).returncode, 0)
        link = os.path.join(ef.SHIM_DIR, "libblas.so.3")
        self.assertTrue(os.path.islink(link) and os.path.exists(link))           # the shim really opens
        self.assertTrue(os.path.realpath(link).endswith("libblas.so.3.12.0"))

    def test_dangling_symlink_is_not_mistaken_for_the_library(self):
        self.assertIsNone(ef.find_library("libblas.so.3", [self.root]))
        self.assertTrue(ef.find_variant("libblas.so.3", [self.root]).endswith("libblas.so.3.12.0"))

    def test_no_variant_means_not_fixable(self):
        self.assertIsNone(ef.find_variant("libnothing.so.9", [self.root]))
        self.assertFalse(ef.heal("x: error while loading shared libraries: libnothing.so.9: cannot open", [self.root]))

    def test_shim_is_idempotent_and_replaces_a_stale_link(self):
        t = os.path.join(self.root, "usr/lib/x86_64-linux-gnu/blas/libblas.so.3.12.0")
        ef.make_shim("libblas.so.3", "/nonexistent"); d = ef.make_shim("libblas.so.3", t)
        self.assertTrue(os.path.exists(os.path.join(d, "libblas.so.3")))

    def test_child_process_started_by_asyncio_sees_the_repair(self):
        import asyncio
        ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[])
        async def go():
            p = await asyncio.create_subprocess_exec("ffprobe", "-version", stdout=asyncio.subprocess.PIPE)
            out, _ = await p.communicate(); return p.returncode
        loop = asyncio.new_event_loop()
        try: self.assertEqual(loop.run_until_complete(go()), 0)
        finally: loop.close()

    def test_still_falls_back_to_static_if_a_third_library_is_truly_missing(self):
        import shutil
        shutil.rmtree(os.path.join(self.root, "usr/lib/x86_64-linux-gnu/blas"))     # nothing to link to now
        static = make_static()
        ok, _ = ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[static])
        self.assertTrue(ok); self.assertEqual(os.path.dirname(shutil.which("ffprobe")), static)


import io, tarfile

def make_archive(root_dir_name="ffmpeg-7.0-amd64-static", extra=None):
    """A tar.xz shaped like johnvansickle's release: a versioned folder with ffmpeg, ffprobe and other files."""
    d = tempfile.mkdtemp(); path = os.path.join(d, "ffmpeg.tar.xz")
    def script(name): return f'#!/bin/sh\necho "{name} static 7.0"\nexit 0\n'.encode()
    with tarfile.open(path, "w:xz") as tf:
        for name, data in [(f"{root_dir_name}/ffmpeg", script("ffmpeg")), (f"{root_dir_name}/ffprobe", script("ffprobe")),
                           (f"{root_dir_name}/manpages/ffmpeg.txt", b"docs"), (f"{root_dir_name}/GPLv3.txt", b"license")] + (extra or []):
            ti = tarfile.TarInfo(name); ti.size = len(data); ti.mode = 0o755; tf.addfile(ti, io.BytesIO(data))
    return "file://" + path

class StaticDownload(Base):
    def setUp(self):
        super().setUp(); self._sd = ef.STATIC_DIR; ef.STATIC_DIR = os.path.join(tempfile.mkdtemp(), "shizu-ffmpeg")
        import shutil as _sh; _sh.rmtree(self.pulse)                  # the apt ffprobe can never start now
    def tearDown(self):
        ef.STATIC_DIR = self._sd; super().tearDown()

    def test_downloads_extracts_only_the_two_executables_and_uses_them(self):
        import shutil, subprocess
        ok, msg = ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[], auto_download=True, static_url=make_archive())
        self.assertTrue(ok, msg)
        self.assertEqual(sorted(os.listdir(ef.STATIC_DIR)), ["ffmpeg", "ffprobe"])          # no docs, no leftovers, no .part / archive
        self.assertEqual(os.path.dirname(shutil.which("ffprobe")), ef.STATIC_DIR)
        self.assertIn(b"static 7.0", subprocess.run(["ffprobe", "-version"], capture_output=True).stdout)

    def test_second_call_does_not_download_again(self):
        url = make_archive(); ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[], auto_download=True, static_url=url)
        self.assertEqual(ef.download_static_ffmpeg("file:///does/not/exist.tar.xz"), ef.STATIC_DIR)    # already there: URL never used

    def test_failed_download_is_reported_clearly_and_leaves_nothing_behind(self):
        ok, msg = ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[], auto_download=True, static_url="file:///no/such.tar.xz")
        self.assertFalse(ok); self.assertIn("failed", msg); self.assertIn("buildpack", msg)
        self.assertEqual([f for f in os.listdir(ef.STATIC_DIR) if f != ".."] if os.path.isdir(ef.STATIC_DIR) else [], [])

    def test_corrupt_archive_is_rejected(self):
        d = tempfile.mkdtemp(); p = os.path.join(d, "bad.tar.xz"); open(p, "wb").write(b"not an archive" * 100)
        self.assertIsNone(ef.download_static_ffmpeg("file://" + p))

    def test_archive_without_the_tools_is_rejected(self):
        d = tempfile.mkdtemp(); p = os.path.join(d, "x.tar.xz")
        with tarfile.open(p, "w:xz") as tf:
            ti = tarfile.TarInfo("pkg/readme"); ti.size = 3; tf.addfile(ti, io.BytesIO(b"abc"))
        self.assertIsNone(ef.download_static_ffmpeg("file://" + p))

    def test_member_names_cannot_escape_the_target_folder(self):
        evil = make_archive(root_dir_name="../../..", extra=[("../../../tmp/shizu-escape-test/ffprobe", b"#!/bin/sh\nexit 0\n")])
        ef.download_static_ffmpeg(evil)
        self.assertFalse(os.path.exists("/tmp/shizu-escape-test")); self.assertEqual(sorted(os.listdir(ef.STATIC_DIR)), ["ffmpeg", "ffprobe"])

    def test_auto_download_can_be_disabled(self):
        ok, msg = ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[], auto_download=False, static_url=make_archive())
        self.assertFalse(ok); self.assertIn("disabled", msg); self.assertFalse(os.path.isdir(ef.STATIC_DIR))

    def test_env_switch_disables_it_too(self):
        os.environ["FFMPEG_AUTO_DOWNLOAD"] = "0"
        ok, _ = ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[], static_url=make_archive()); self.assertFalse(ok)

    def test_prefer_static_replaces_a_working_apt_build(self):
        import shutil
        os.makedirs(self.pulse); open(os.path.join(self.pulse, LIB), "w").close()                  # apt build works again
        ok, _ = ef.ensure_ffmpeg_works(roots=[self.root], static_dirs=[], auto_download=True, static_url=make_archive(), prefer_static=True)
        self.assertTrue(ok); self.assertEqual(os.path.dirname(shutil.which("ffprobe")), ef.STATIC_DIR)

    def test_unknown_cpu_without_url_is_a_clean_failure(self):
        import platform; orig = platform.machine; platform.machine = lambda: "riscv64"
        try: self.assertIsNone(ef.download_static_ffmpeg())
        finally: platform.machine = orig

class SystemRoots(unittest.TestCase):
    def test_system_folders_are_searched_after_the_apt_folder(self):
        r = ef.lib_roots(); self.assertEqual(r[-1], "/"); self.assertTrue(set(ef.apt_roots()) <= set(r))


if __name__ == "__main__":
    unittest.main()
