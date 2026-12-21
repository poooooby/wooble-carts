#!/usr/bin/env python3
"""Builds the Wooble carts from carts.json.

    python tools/build.py pin              pin every mod to its newest release (pins.json)
    python tools/build.py write            write carts/<id>/cart.json and label.png
    python tools/build.py pack --cartkit PATH [--online]
                                           validate and pack every cart into dist/
    python tools/build.py bump             raise the patch number of "version" in carts.json
    python tools/build.py version          print "version"
    python tools/build.py notes            print the release notes

pin reads each mod's newest GitHub release (no prereleases). Every cart shares one version;
the release workflow bumps it whenever the carts differ from the last release's tag.

Labels: a picture at labels/<cart id>.png is used as that cart's label; otherwise
labels/<base>.png (shared by the game's two carts); otherwise a plain placeholder is drawn.

Needs only the standard library. Set GITHUB_TOKEN (or GH_TOKEN) to avoid GitHub's
anonymous rate limit.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import urllib.request
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "carts.json")
PINS = os.path.join(ROOT, "pins.json")
CARTS = os.path.join(ROOT, "carts")
LABELS = os.path.join(ROOT, "labels")
DIST = os.path.join(ROOT, "dist")
MAX_SUMMARY = 120


def load_config():
    with open(CONFIG, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


# ------------------------------------------------------------------ GitHub

def token():
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")


def gh_get(url, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "wooble-carts"})
    if token():
        req.add_header("Authorization", "Bearer " + token())
    with urllib.request.urlopen(req, timeout=60) as res:
        return res.read()


def pick_asset(assets, mod_id, version):
    zips = [a for a in assets if a["name"].lower().endswith(".zip")]
    for a in zips:
        if a["name"] == f"{mod_id}-{version}.zip":
            return a
    for a in zips:
        if a["name"].lower().startswith(mod_id.lower()):
            return a
    return zips[0] if len(zips) == 1 else None


def resolve(mod_id, repo):
    rel = json.loads(gh_get(f"https://api.github.com/repos/{repo}/releases/latest"))
    version = re.sub(r"^[vV]", "", rel["tag_name"])
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"{repo}: newest release tag {rel['tag_name']!r} is not x.y.z")
    asset = pick_asset(rel.get("assets", []), mod_id, version)
    if not asset:
        raise SystemExit(f"{repo} {version}: no installable .zip on the release")
    digest = asset.get("digest") or ""
    if digest.startswith("sha256:"):
        sha = digest.split(":", 1)[1]
    else:
        sha = hashlib.sha256(gh_get(asset["browser_download_url"], "application/octet-stream")).hexdigest()
    return {"repo": repo, "version": version, "sha256": sha, "asset": asset["name"]}


def cmd_version(args):
    print(load_config()["version"])


def cmd_bump(args):
    bump_version()


def cmd_notes(args):
    cfg = load_config()
    with open(PINS, encoding="utf-8") as fh:
        pins = json.load(fh)
    def line(m):
        mod = cfg["mods"][m]
        return f"- {mod['name']} {pins[m]['version']}"
    order = lambda ids: [m for m in cfg["load_order"] if m in ids]
    out = [
        "Starter carts for every game: the Wooble mods set up and ready to play. Open carts, so you can "
        "update any mod and add your own.",
        "",
        "**Red, Blue, Yellow, Gold, Silver, Crystal**",
        *[line(m) for m in order(cfg["sets"]["gen1"])],
        "",
        "**FireRed, LeafGreen, Ruby, Sapphire, Emerald**",
        *[line(m) for m in order(cfg["sets"]["gen3"])],
        "",
        "**(DS) carts add**",
        *[line(m) for m in order(cfg["sets"]["ds"])],
        "",
        "Install: drag the .g1rcart for your game onto the Gen1Recomp launcher (or find it under Carts in "
        "the Wooble Mod Index), then pick \"Install this cart's mods\".",
    ]
    print("\n".join(out))


def cmd_pin(args):
    cfg = load_config()
    old = {}
    if os.path.exists(PINS):
        with open(PINS, encoding="utf-8") as fh:
            old = json.load(fh)
    new = {}
    for mod_id, mod in cfg["mods"].items():
        new[mod_id] = resolve(mod_id, mod["repo"])
        was = old.get(mod_id, {}).get("version")
        now = new[mod_id]["version"]
        print(f"{mod_id}: {now}" + (f" (was {was})" if was and was != now else ""))
    write_json(PINS, new)
    print("pins changed" if new != old else "pins unchanged")


def bump_version():
    with open(CONFIG, encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(r'"version":\s*"(\d+)\.(\d+)\.(\d+)"', text)
    new = f"{m.group(1)}.{m.group(2)}.{int(m.group(3)) + 1}"
    text = text[: m.start()] + f'"version": "{new}"' + text[m.end():]
    with open(CONFIG, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print(f"version -> {new}")


# ------------------------------------------------------------------ carts

def carts_of(cfg):
    """Every cart: one per game, then its dual-screen twin."""
    out = []
    ds = cfg["ds"]
    for game in cfg["games"]:
        base_mods = cfg["sets"][f"gen{game['gen']}"]
        for dual in (False, True):
            mods = base_mods + (cfg["sets"]["ds"] if dual else [])
            order = [m for m in cfg["load_order"] if m in mods]
            missing = set(mods) - set(order)
            if missing:
                raise SystemExit(f"load_order lacks {sorted(missing)}")
            out.append({
                "id": f"wooble_{game['base']}" + (ds["id_suffix"] if dual else ""),
                "title": f"Wooble's {game['name']}" + (ds["title_suffix"] if dual else ""),
                "game": game,
                "dual": dual,
                "mods": order,
            })
    return out


def summary_of(cart):
    game = cart["game"]
    raids = "Galar Rising raids, " if game["gen"] == 3 else ""
    if cart["dual"]:
        text = f"{game['name']}: all 1025 Pokémon, living worlds, {raids}WoobOS, plus Kanto Gear's second screen and NaviPlay."
    else:
        text = f"{game['name']}: all 1025 Pokémon, living worlds, {raids}WoobOS and more."
    text += " Add your own mods too."
    if len(text) > MAX_SUMMARY:
        text = text.replace(" Add your own mods too.", "")
    if len(text) > MAX_SUMMARY:
        raise SystemExit(f"{cart['id']}: summary is {len(text)} characters")
    return text


def cart_json(cfg, pins, cart):
    game = cart["game"]
    data = {
        "schema": 1,
        "id": cart["id"],
        "title": cart["title"],
        "version": cfg["version"],
        "author": cfg["author"],
        "repo": cfg["repo"],
        "summary": summary_of(cart),
        "shell": game["shell"],
    }
    if cart["dual"] and cfg["ds"].get("finish"):
        data["finish"] = cfg["ds"]["finish"]
    data.update({
        "label": "label.png",
        "base": game["base"],
        "engine": cfg["engine"],
        "seal": cfg["seal"],
        "mods": [
            {"id": m, "source": "github", "repo": pins[m]["repo"],
             "version": pins[m]["version"], "sha256": pins[m]["sha256"]}
            for m in cart["mods"]
        ],
        "load_order": cart["mods"],
    })
    return data


# Placeholder labels: the shell colour, a paler sticker and, on a dual-screen cart, a dark
# band along the foot. Game Boy labels are about square, Game Boy Advance ones about 2:1.

def png(width, height, pixel):
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            raw.extend(pixel(x, y))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def placeholder(shell, gen, dual):
    face = tuple(int(shell[i:i + 2], 16) for i in (1, 3, 5))
    w, h = (200, 100) if gen == 3 else (125, 110)
    sticker = mix(face, (255, 255, 255), 0.7)
    band = mix(face, (0, 0, 0), 0.55)
    def pixel(x, y):
        if dual and y >= h * 0.78:
            return band
        if w * 0.1 <= x < w * 0.9 and h * 0.14 <= y < h * 0.62:
            return sticker
        return face
    return png(w, h, pixel)


def cmd_write(args):
    cfg = load_config()
    with open(PINS, encoding="utf-8") as fh:
        pins = json.load(fh)
    keep = set()
    for cart in carts_of(cfg):
        keep.add(cart["id"])
        folder = os.path.join(CARTS, cart["id"])
        write_json(os.path.join(folder, "cart.json"), cart_json(cfg, pins, cart))
        label = os.path.join(folder, "label.png")
        own = [os.path.join(LABELS, cart["id"] + ".png"), os.path.join(LABELS, cart["game"]["base"] + ".png")]
        src = next((p for p in own if os.path.exists(p)), None)
        if src:
            shutil.copyfile(src, label)
        else:
            with open(label, "wb") as fh:
                fh.write(placeholder(cart["game"]["shell"], cart["game"]["gen"], cart["dual"]))
        print(f"{cart['id']}: {len(cart['mods'])} mods, label {'from ' + os.path.relpath(src, ROOT) if src else 'placeholder'}")
    if os.path.isdir(CARTS):
        for name in os.listdir(CARTS):
            if name not in keep:
                shutil.rmtree(os.path.join(CARTS, name))
                print(f"removed carts/{name}")


# ------------------------------------------------------------------ pack

def cmd_pack(args):
    cfg = load_config()
    if os.path.isdir(DIST):
        shutil.rmtree(DIST)
    os.makedirs(DIST)
    rows, sums = [], []
    for cart in carts_of(cfg):
        folder = os.path.join(CARTS, cart["id"])
        check = [sys.executable, args.cartkit, "validate", folder, "--strict"] + (["--online", "--no-download"] if args.online else [])
        subprocess.run(check, check=True)
        out = os.path.join(DIST, f"{cart['id']}-{cfg['version']}.g1rcart")
        subprocess.run([sys.executable, args.cartkit, "pack", folder, "-o", out, "--quiet"], check=True)
        with open(out, "rb") as fh:
            sums.append(f"{hashlib.sha256(fh.read()).hexdigest()}  {os.path.basename(out)}")
        with open(os.path.join(folder, "cart.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        rows.append(index_row(cfg, cart, data))
    write_json(os.path.join(DIST, "carts-index.json"), rows)
    with open(os.path.join(DIST, "sha256sums.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(sums) + "\n")
    print(f"packed {len(rows)} carts into dist/")


def index_row(cfg, cart, data):
    """The cart's listing for a mod index (the main index's cart schema)."""
    game = cart["game"]
    tags = ["wooble", game["name"].lower(), f"gen {game['gen']}", "1025"]
    if cart["dual"]:
        tags += ["dual screen", "kanto gear", "naviplay"]
    row = {k: data[k] for k in ("id", "title", "author", "summary", "version", "base", "seal", "shell")}
    if data.get("finish"):
        row["finish"] = data["finish"]
    row.update({
        "tags": tags,
        "repo": f"https://github.com/{cfg['repo']}",
        "github": cfg["repo"],
        "automatic_version_check": True,
        "mods": data["mods"],
        "load_order": data["load_order"],
        "game_version": data["engine"],
        "license": "MIT",
        "thumbnail": f"https://raw.githubusercontent.com/{cfg['repo']}/v{cfg['version']}/carts/{cart['id']}/label.png",
        "description_url": f"https://raw.githubusercontent.com/{cfg['repo']}/HEAD/README.md",
    })
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("pin", "write", "bump", "version", "notes"):
        sub.add_parser(name)
    p = sub.add_parser("pack")
    p.add_argument("--cartkit", required=True)
    p.add_argument("--online", action="store_true")
    args = ap.parse_args()
    {"pin": cmd_pin, "write": cmd_write, "pack": cmd_pack, "bump": cmd_bump,
     "version": cmd_version, "notes": cmd_notes}[args.cmd](args)


if __name__ == "__main__":
    main()
