"""Run with python -m casebook from the repository root."""
import argparse
from pathlib import Path
import sqlite3
import sys
import webbrowser
from . import carrier, report, samples, store
from .model import Invalid, Conflict, json_text, parse_json
from .server import Server

DEFAULT_DB = store.ROOT.parent / ".runtime" / "demo.sqlite3"


def main(args=None):
    cli = argparse.ArgumentParser(description="Review synthetic order and delivery evidence")
    cli.add_argument("--db", type=Path, default=DEFAULT_DB, help="Local demonstration database")
    sub = cli.add_subparsers(dest="command", required=True)
    view = sub.add_parser("serve", help="Run the local review desk")
    view.add_argument("--port", type=int, default=0, help="An unused local port, auto-selected by default")
    view.add_argument("--open", action="store_true", help="Open the printed URL in a browser")
    sub.add_parser("report", help="Print CSV to stdout")
    sub.add_parser("cases", help="Print case evidence as JSON")
    load = sub.add_parser("ingest", help="Append a JSON array of synthetic facts to existing sample orders")
    load.add_argument("file", type=Path)
    scan = sub.add_parser("scans", help="Preview a fictional carrier CSV. Use --apply to save scans")
    scan.add_argument("file", type=Path)
    scan.add_argument("--apply", action="store_true", help="Write validated scans to the demo database")
    opt = cli.parse_args(args)
    try:
        opt.db.parent.mkdir(exist_ok=True, parents=True)
        with store.session(opt.db) as conn:
            store.setup(conn)
            store.seed(conn, samples.build())
            if opt.command == "report":
                sys.stdout.write(report.render(store.queue(conn)))
            elif opt.command == "cases":
                print(json_text(samples.public_data(conn)))
            elif opt.command in ("ingest", "scans"):
                if not opt.file.is_file() or opt.file.stat().st_size > 512 * 1024:
                    raise Invalid("Use a regular input file up to 512 KiB")
                with opt.file.open("rb") as stream:
                    raw = stream.read(524289)
                if len(raw) > 524288:
                    raise Invalid("Input file size changed")
                if opt.command == "scans":
                    print(json_text(carrier.import_scans(conn, raw, preview=not opt.apply)))
                else:
                    print(json_text(store.batch(conn, parse_json(raw))))
        if opt.command == "serve":
            if not 0 <= opt.port <= 65535:
                raise Invalid("Invalid port")
            with Server(opt.db, opt.port) as httpd:
                url = "http://" + httpd.authority + "/"
                print("Order Casebook at", url, "(Ctrl+C to stop)", flush=True)
                if opt.open:
                    webbrowser.open(url)
                try:
                    httpd.serve_forever()
                except KeyboardInterrupt:
                    pass
    except (OSError, sqlite3.Error, Invalid, Conflict, ValueError) as exc:
        print("Casebook:", str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
