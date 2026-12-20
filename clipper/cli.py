"""Command line interface:  python -m clipper <command>"""
import argparse
import os
import sys
import time

from . import pipeline, store


def main(argv=None):
    p = argparse.ArgumentParser(prog="clipper", description="Auto-clip the best moments from streamers.")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add", help="add a streamer (name, @name or channel URL)")
    a.add_argument("streamer")
    a.add_argument("-p", "--platform", choices=store.PLATFORMS)

    r = sub.add_parser("remove", help="remove a streamer")
    r.add_argument("platform", choices=store.PLATFORMS)
    r.add_argument("name")

    sub.add_parser("list", help="list streamers")

    c = sub.add_parser("clip", help="clip one video/VOD URL right now")
    c.add_argument("url")
    c.add_argument("-n", "--count", type=int, help="number of clips")
    c.add_argument("--vertical", action="store_true", help="also export 9:16 versions")

    s = sub.add_parser("scan", help="clip new videos from all saved streamers")
    s.add_argument("--every", type=int, metavar="MIN", help="keep running, re-scan every MIN minutes")

    sub.add_parser("live", help="watch all streamers and clip their LIVE streams as they happen")

    w = sub.add_parser("web", help="start the web dashboard")
    w.add_argument("--port", type=int, default=int(os.environ.get("PORT", 5000)))

    sub.add_parser("app", help="start as a desktop app (own window, runs in the background)")
    sub.add_parser("shortcut", help="put a StreamClipper icon on the desktop (Windows)")

    cfg = sub.add_parser("set", help="change a setting, e.g. 'set clips_per_video 8'")
    cfg.add_argument("key", choices=list(store.DEFAULT_SETTINGS))
    cfg.add_argument("value")

    args = p.parse_args(argv)
    try:
        if args.cmd == "add":
            plat, name = store.add_streamer(args.streamer, args.platform)
            print(f"Added {plat}/{name}")
        elif args.cmd == "remove":
            print("Removed" if store.remove_streamer(args.platform, args.name) else "Not found")
        elif args.cmd == "list":
            db = store.load()
            for s_ in db["streamers"]:
                print(f"{s_['platform']:7} {s_['name']}")
            if not db["streamers"]:
                print("(none — add one with: python -m clipper add <name> -p twitch)")
        elif args.cmd == "clip":
            over = {}
            if args.count:
                over["clips_per_video"] = args.count
            if args.vertical:
                over["vertical"] = True
            pipeline.process_video(args.url, settings=over)
        elif args.cmd == "scan":
            while True:
                pipeline.scan_all()
                if not args.every:
                    break
                print(f"Sleeping {args.every} min…")
                time.sleep(args.every * 60)
        elif args.cmd == "live":
            from .live import manager
            if not store.load()["streamers"]:
                print("No streamers added yet.")
                return 1
            print("Watching for live streams… (Ctrl+C to stop)")
            manager.start()
            try:
                while True:
                    time.sleep(60)
                    manager.sync()
            except KeyboardInterrupt:
                print("Stopping - finishing clips from current streams…")
                manager.stop(wait=True)
            db = store.load()
            default = store.DEFAULT_SETTINGS[args.key]
            v = args.value
            db["settings"][args.key] = (v.lower() in ("1", "true", "yes", "on")) if isinstance(default, bool) \
                else type(default)(v)
            store.save(db)
            print(f"{args.key} = {db['settings'][args.key]}")
        elif args.cmd == "app":
            from .app import main as app_main
            app_main()
        elif args.cmd == "shortcut":
            from .app import make_shortcut
            return make_shortcut()
        elif args.cmd == "web":
            from .update import wait_for_old
            wait_for_old(args.port)
            from .web import app, autostart
            autostart()
            print(f"Open http://localhost:{args.port}")
            app.run(host="0.0.0.0", port=args.port, threaded=True)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0
