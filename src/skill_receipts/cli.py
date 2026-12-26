"""Command line: scan the web, build the catalog, open the site or the desktop app."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import webbrowser
from pathlib import Path

from .places import crawl_store, renewed_site, shipped_site
from .store import Store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="skill-receipts", description=__doc__)
    parser.add_argument("--state", type=Path, default=crawl_store(), help="crawl store (default: %(default)s)")
    parser.add_argument("--site", type=Path, default=renewed_site(), help="site folder (default: %(default)s)")
    commands = parser.add_subparsers(dest="command", required=True)

    scan = commands.add_parser("scan", help="scrape the sources and read new or changed skills")
    scan.add_argument("--quick", action="store_true", help="skip the slow GitHub searches")
    scan.add_argument("--budget", type=int, help="most GitHub REST calls to make in this run")
    scan.add_argument("--max-age", type=float, default=6, help="hours a source stays fresh (default: 6)")
    scan.add_argument("--search-minutes", type=float, help="longest time to spend on GitHub's slow code search")
    scan.add_argument("--known", type=Path, help="repositories.json of an earlier catalog, to start from")
    commands.add_parser("build", help="turn the crawl store into the site's data files")
    serve = commands.add_parser("serve", help="open the site from this folder")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--quiet", action="store_true", help="do not open a browser")
    commands.add_parser("app", help="open the desktop app")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    return {"scan": _scan, "build": _build, "serve": _serve, "app": _app}[args.command](args)


def _reporter():
    """Logs progress, but not the same line twice in a row."""
    last = ""

    def progress(stage: str, done: int = 0, total: int = 0) -> None:
        nonlocal last
        line = f"{stage}: {done:,} of {total:,}" if total > 1 else stage
        if line != last:
            last = line
            logging.info(line)

    return progress


def _scan(args) -> int:
    from .crawl import crawl

    options = {"deep": not args.quick, "budget": args.budget, "max_age": args.max_age * 3600, "search_minutes": args.search_minutes}
    if args.known:
        options["known"] = json.loads(args.known.read_text(encoding="utf-8"))
    store = Store(args.state)
    try:
        asyncio.run(crawl(store, **options, progress=_reporter()))
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        store.close()
    return 0


def _build(args) -> int:
    from .build import build

    store = Store(args.state)
    try:
        build(store, args.site / "data", _reporter())
    finally:
        store.close()
    return 0


def _serve(args) -> int:
    from .server import serve_forever

    url = f"http://127.0.0.1:{args.port}/"
    print(f"Serving {url} (Ctrl+C to stop)")
    if not args.quiet:
        webbrowser.open(url)
    serve_forever([args.site, shipped_site()], args.port)
    return 0


def _app(args) -> int:
    from .desktop import run

    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
