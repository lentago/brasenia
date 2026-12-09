import argparse
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import bus

MAX_BACKOFF = 30.0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python3 -m compositor",
        description="Rank the viewport pane bus by rubric v1 and publish "
                    "<webroot>/viewport/current.json.")
    parser.add_argument("--webroot", required=True,
                        help="web root that holds viewport/ "
                             "(on pub: /srv/www)")
    parser.add_argument("--url-base", default="http://pub.lan",
                        help="URL the web root is served at "
                             "(default: %(default)s)")
    parser.add_argument("--interval", type=float, default=5.0,
                        help="seconds between evaluations "
                             "(default: %(default)s)")
    parser.add_argument("--tz", default="America/New_York",
                        help="time zone for the times on the status card and "
                             "the rubric board (default: %(default)s)")
    parser.add_argument("--link-panes", action="store_true",
                        help="show link panes, whose manifest names a web page "
                             "(ADR-0016); leave off until the renderer has its "
                             "allowed-sites list and Chromium's sandbox "
                             "(lentago/kalmia#194)")
    parser.add_argument("--once", action="store_true",
                        help="evaluate once and exit")
    args = parser.parse_args(argv)
    if args.interval <= 0:
        parser.error("--interval must be positive")
    try:
        tz = ZoneInfo(args.tz)
    except (ZoneInfoNotFoundError, ValueError):
        parser.error("--tz %r is not a known time zone" % args.tz)

    def log(line):
        print(line, flush=True)

    state = bus.load_state(bus.paths(args.webroot)["state"])
    failures = 0
    try:
        while True:
            try:
                state = bus.tick(args.webroot, args.url_base, state,
                                 datetime.now(timezone.utc), log, tz,
                                 args.link_panes)
            except OSError as e:
                # A transient NAS error (the webroot mount dropping) must not
                # end the process: keep the last good state and retry.
                if args.once:
                    raise
                failures += 1
                # Log on the 1st, 2nd, 4th, 8th... failure: a long outage
                # stays visible in the journal without flooding it.
                if failures & (failures - 1) == 0:
                    log("tick failed (attempt %d), will retry: %s"
                        % (failures, e))
            else:
                if failures:
                    log("tick recovered after %d failed attempt%s"
                        % (failures, "" if failures == 1 else "s"))
                    failures = 0
                if args.once:
                    return 0
            time.sleep(min(args.interval * 2 ** min(failures - 1, 16),
                           max(MAX_BACKOFF, args.interval))
                       if failures else args.interval)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
