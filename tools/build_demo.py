"""Produce a self-contained, network-free viewer from the Python policy."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from casebook import samples, store
from casebook.model import json_text


def scenarios():
    result = {}
    with store.session(":memory:") as db:
        store.setup(db)
        store.seed(db, samples.build())
        for case in store.queue(db):
            order = case["order_id"]
            frames = []
            while True:
                frame = samples.describe(case)
                frames.append(frame)
                if frame["next"] is None:
                    break
                if len(frames) > 10:
                    raise RuntimeError("Scripted scenario did not terminate")
                case = store.add_fact(db, order, samples.next_event(case),
                                      case["revision"], case["policy"])["case"]
            result[order] = frames
    return result


def build():
    def read(name):
        return (ROOT / "web" / name).read_text(encoding="utf-8").strip()

    result = read("index.html")
    css = read("style.css")
    slot = '<link rel="stylesheet" href="style.css">'
    if result.count(slot) != 1 or "</style" in css.lower():
        raise ValueError("Check stylesheet slot")
    result = result.replace(slot, f"<style>\n{css}\n</style>")
    scripts = []
    for name in ("locale.js", "replay.js", "app.js"):
        slot = f'<script defer src="{name}"></script>'
        if result.count(slot) != 1:
            raise ValueError(f"Check script slot for {name}")
        result = result.replace("  " + slot + "\n", "")
        code = read(name)
        if name == "replay.js":
            if code.count("const tape = null;") != 1:
                raise ValueError("Check scenario slot")
            data = json_text(scenarios()).replace("<", "\\u003c")
            code = code.replace("const tape = null;", f"const tape = {data};")
        if "</script" in code.lower():
            raise ValueError("Unexpected closing tag")
        scripts.append(f"<script>\n{code}\n</script>")
    # Open from disk or a static file host. The exported demo never calls the server.
    policy = """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'; base-uri 'none'; form-action 'none'">"""
    result = result.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n  ' + policy)
    return result.replace("</body>", "\n".join(scripts) + "\n</body>") + "\n"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true", help="Report a stale demo without writing")
    opt = cli.parse_args()
    output = ROOT / "demo.html"
    html = build().encode("utf-8")
    if opt.check:
        if not output.is_file() or output.read_bytes() != html:
            sys.exit("Run python tools/build_demo.py to rebuild demo.html")
    else:
        output.write_bytes(html)
    print(f"{output.name}: {len(html):,} bytes")
