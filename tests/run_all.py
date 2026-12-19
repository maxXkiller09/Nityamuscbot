"""Run every test file in its own process (the tests stub third-party modules, so they must not share one)."""
import glob, os, subprocess, sys

root = os.path.dirname(os.path.abspath(__file__))
failed = 0
for path in sorted(glob.glob(os.path.join(root, "test_*.py"))):
    name = os.path.basename(path)[:-3]
    proc = subprocess.run([sys.executable, "-m", "unittest", f"tests.{name}"], cwd=os.path.dirname(root),
                          capture_output=True, text=True)
    last = [l for l in proc.stderr.strip().splitlines() if l.strip()][-3:]
    ok = proc.returncode == 0
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + "  " + (last[-2] if ok and len(last) > 1 else ""))
    if not ok:
        print(proc.stderr[-3000:])
print("\nALL TESTS PASSED" if not failed else f"\n{failed} FILE(S) FAILED")
sys.exit(1 if failed else 0)
