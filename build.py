#!/usr/bin/env python3
"""Build a galaxy view (brain.html) from a folder of Markdown notes.

    python3 build.py [VAULT] [-o OUT] [--demo]

VAULT defaults to ./example-vault. OUT defaults to VAULT/brain.html.
Optional VAULT/brain.json: {"name": "Ada", "order": ["Projects", "Log"]}; "title" (default "Engram") names the page and the desktop app.
Also reports broken [[links]].
"""
import argparse
import base64
import json
import pathlib
import re
from datetime import date

ENGINE = pathlib.Path(__file__).resolve().parent


def load(vault):
    notes = {}
    for f in sorted(vault.rglob("*.md")):
        rel = f.relative_to(vault)
        if f.name in ("CLAUDE.md", "README.md") or any(p.startswith(".") for p in rel.parts):
            continue
        text = f.read_text(encoding="utf-8")
        meta = {}
        m = re.match(r"---\n(.*?)\n---\n", text, re.S)
        if m:
            for line in m[1].splitlines():
                k, _, v = line.partition(":")
                meta[k.strip()] = v.strip().strip("[]")
            text = text[m.end():]
        folder = rel.parent.as_posix()
        notes[f.stem] = {"folder": "Core" if folder == "." else folder, "body": text.strip(), "meta": meta, "path": rel.as_posix()}
    return notes


def render(viewer, config, notes):
    html = (ENGINE / viewer).read_text(encoding="utf-8")
    for marker, filename in (
        ("/* CHROME */", "viewer-chrome.css"),
        ("/* KB_STYLE */", "kb-map.css"),
        ("/* KB_SCRIPT */", "kb-map.js"),
    ):
        if marker in html:
            html = html.replace(marker, (ENGINE / filename).read_text(encoding="utf-8"))
    for tag, name in (("__GEIST__", "geist-latin"), ("__GEIST_MONO__", "geist-mono-latin")):
        html = html.replace(tag, base64.b64encode((ENGINE / "fonts" / f"{name}.woff2").read_bytes()).decode())
    icon = (ENGINE / "assets" / "icon.svg").read_bytes()
    html = html.replace("__ICON_URI__", "data:image/svg+xml;base64," + base64.b64encode(icon).decode())
    values = {
        marker: json.dumps(value, ensure_ascii=False).replace("<", r"\u003c")
        for marker, value in (("/*CONFIG*/{}", config), ("/*DATA*/{}", notes))
    }
    values["__TITLE__"] = config["title"].replace("&", "&amp;").replace("<", "&lt;")
    return re.sub(r"__TITLE__|/\*(?:CONFIG|DATA)\*/\{\}", lambda match: values[match[0]], html)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("vault", nargs="?", help="Markdown vault (default: Engram's example vault)")
    ap.add_argument("-o", "--out")
    ap.add_argument("--demo", action="store_true", help="for a public demo: leave out the vault and engine paths")
    ap.add_argument("--kb-vault", action="store_true", help="build a local, read-only KB vault memory map")
    ap.add_argument("--today", type=date.fromisoformat, help="snapshot date for the KB memory map (YYYY-MM-DD)")
    a = ap.parse_args()
    if a.kb_vault:
        if not a.vault:
            ap.error("--kb-vault requires a vault directory")
        from kb_vault import load_snapshot, write_snapshot

        vault = pathlib.Path(a.vault).expanduser().absolute()
        out = pathlib.Path(a.out).expanduser() if a.out else ENGINE / "brain.html"
        try:
            config, records = load_snapshot(vault, a.today or date.today())
            write_snapshot(vault, out, render("kb-viewer.html", config, records))
        except (OSError, ValueError) as exc:
            ap.exit(1, f"{exc}\n")
        print(f"{len(records['memories'])} memories -> {out}")
        return
    if a.today is not None:
        ap.error("--today requires --kb-vault")

    vault = pathlib.Path(a.vault or ENGINE / "example-vault").expanduser().resolve()
    out = pathlib.Path(a.out).expanduser() if a.out else vault / "brain.html"

    notes = load(vault)
    broken = []
    for name, n in notes.items():
        # `[[..]]` inside code spans is an example, not a link
        found = re.findall(r"\[\[([^\]|]+)", re.sub(r"`[^`]*`", "", n["body"]))
        broken += [(name, t) for t in found if t not in notes]
        n["links"] = sorted({t for t in found if t in notes and t != name})

    cfg_file = vault / "brain.json"
    cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    cfg.setdefault("title", "Engram")
    # where the notes and the engine live, so the desktop app can save edits and rebuild
    if not a.demo:
        cfg["vault"], cfg["engine"] = str(vault), str(ENGINE)

    out.write_text(render("viewer.html", cfg, notes), encoding="utf-8")
    print(f"{len(notes)} notes, {sum(len(n['links']) for n in notes.values())} links, broken: {broken or 'none'} -> {out}")


if __name__ == "__main__":
    main()
