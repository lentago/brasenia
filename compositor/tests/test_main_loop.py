import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from compositor import __main__ as cm  # noqa: E402


class Stop(Exception):
    pass


class MainLoop(unittest.TestCase):

    def run_loop(self, ticks):
        """Run main() with bus.tick scripted; returns (sleeps, output)."""
        sleeps, out = [], StringIO()
        calls = iter(ticks)

        def fake_tick(*a, **k):
            r = next(calls)
            if isinstance(r, BaseException):
                raise r
            return r

        def fake_sleep(s):
            sleeps.append(s)

        with tempfile.TemporaryDirectory() as web, \
                mock.patch.object(cm.bus, "tick", fake_tick), \
                mock.patch.object(cm.time, "sleep", fake_sleep), \
                redirect_stdout(out):
            try:
                cm.main(["--webroot", web, "--interval", "5"])
            except StopIteration:
                pass  # script exhausted: the loop was still running
        return sleeps, out.getvalue()

    def test_oserror_does_not_end_the_loop_and_recovery_is_logged(self):
        err = OSError(112, "Host is down")
        sleeps, out = self.run_loop([err, err, {"good": 1}])
        self.assertEqual(sleeps[:3], [5.0, 10.0, 5.0])
        self.assertEqual(out.count("tick failed"), 2)
        self.assertEqual(out.count("tick recovered after 2 failed"), 1)

    def test_backoff_is_bounded(self):
        err = OSError(112, "Host is down")
        sleeps, _ = self.run_loop([err] * 8)
        self.assertEqual(max(sleeps), cm.MAX_BACKOFF)

    def test_long_outage_neither_overflows_nor_floods(self):
        err = OSError(112, "Host is down")
        sleeps, out = self.run_loop([err] * 3000 + [{"good": 1}])
        self.assertEqual(max(sleeps), cm.MAX_BACKOFF)
        self.assertEqual(out.count("tick failed"), 12)  # 1, 2, 4 ... 2048
        self.assertEqual(out.count("tick recovered after 3000"), 1)

    def test_once_still_raises(self):
        with tempfile.TemporaryDirectory() as web, \
                mock.patch.object(cm.bus, "tick",
                                  side_effect=OSError(112, "down")):
            with self.assertRaises(OSError):
                cm.main(["--webroot", web, "--once"])


if __name__ == "__main__":
    unittest.main()
