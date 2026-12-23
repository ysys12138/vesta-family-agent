"""Run Vesta's Linux regression suite using disposable state and fake providers."""

import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def helper(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "services" / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)


def main():
    sys.path[:0] = [str(ROOT / d) for d in ("tools", "tests", "cloud", "gateway")]
    for f in ROOT.rglob("*.py"):
        if f.relative_to(ROOT).parts[0] in {
            "account",
            "cloud",
            "gateway",
            "services",
            "windows",
            "tools",
            "tests",
        }:
            compile(f.read_bytes(), str(f), "exec")
    with tempfile.TemporaryDirectory() as work:
        os.environ.update(CREDENTIALS_DIRECTORY=work, HTTPS_PROXY="http://127.0.0.1:1")
        os.chdir(work)
        helper("publisher", "vesta-publisher.py")
        helper("owner_metrics", "vesta-owner-metrics.py")
        import vesta_mod_route as route
        import tasks

        tasks.DB = Path(work) / "test.db"
        route.CLOUD = Path(work) / "no-account"
        route.SOCKET = str(Path(work) / "no-pc")
        route.QUOTA = Path(work) / "no-quota"
        tests = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        return unittest.TextTestRunner(verbosity=1).run(tests).wasSuccessful()


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
