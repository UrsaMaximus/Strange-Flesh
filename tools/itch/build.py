#!/usr/bin/env python3
"""Build the zip to upload to itch.io as an HTML (play in browser) game.

    python3 tools/itch/build.py            # writes dist/strange-flesh-ce-<version>.zip

Only what the game needs at runtime goes in: index.html, the CSS, the engine's .js
files, levels/, images/, sound/, the top-level art in new_images/ and License.txt.
The editor, tests, tools and docs stay out. The media pack must be unpacked in the
repo root first.

It also checks every asset path written in the .js files against the files on disk
with exact letter case: macOS ignores case, itch's servers don't, so a path that
works locally can 404 once uploaded. The build fails if any don't match.
"""
import os
import re
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

ROOT_FILES = ["index.html", "StrangeFlesh.css", "License.txt"]
ROOT_JS_EXCLUDE = {"StrangeEdit.js"}          # the level editor isn't shipped
ASSET_DIRS = ["levels", "images", "sound"]
# new_images/ holds this fork's added art next to working files (scripts, frames, its own
# git repo). Only its top-level sheets and images are game assets.
EXTRA_ART_DIR = "new_images"
EXTRA_ART_EXTS = (".png", ".txt")
SKIP_NAMES = {".DS_Store", "Thumbs.db"}

ITCH_MAX_FILES = 1000                         # itch.io's limit for an HTML zip


def read_version():
    src = open(os.path.join(ROOT, "StrangeFlesh.js"), encoding="utf-8").read()
    m = re.search(r'var GAME_VERSION = "([^"]+)"', src)
    if not m:
        sys.exit("GAME_VERSION not found in StrangeFlesh.js")
    return m.group(1)


def collect_files():
    files = []
    for name in ROOT_FILES:
        if not os.path.isfile(os.path.join(ROOT, name)):
            sys.exit("missing %s" % name)
        files.append(name)
    for name in sorted(os.listdir(ROOT)):
        if name.endswith(".js") and name not in ROOT_JS_EXCLUDE:
            files.append(name)
    for d in ASSET_DIRS:
        if not os.path.isdir(os.path.join(ROOT, d)):
            sys.exit("missing %s/ (unpack the media pack into the repo root)" % d)
        for dirpath, dirnames, filenames in os.walk(os.path.join(ROOT, d)):
            dirnames[:] = sorted(n for n in dirnames if not n.startswith("."))
            for f in sorted(filenames):
                if f in SKIP_NAMES or f.startswith("."):
                    continue
                files.append(os.path.relpath(os.path.join(dirpath, f), ROOT).replace(os.sep, "/"))
    extra = os.path.join(ROOT, EXTRA_ART_DIR)
    if os.path.isdir(extra):
        for f in sorted(os.listdir(extra)):
            if f.endswith(EXTRA_ART_EXTS) and os.path.isfile(os.path.join(extra, f)):
                files.append(EXTRA_ART_DIR + "/" + f)
    return files


def check_asset_case(files):
    """Return asset paths in the .js sources that don't match a shipped file exactly."""
    shipped = set(files)
    path_re = re.compile(r'["\']((?:new_images|images|sound|levels)/[^"\']+)["\']')
    problems = []
    for name in files:
        if not name.endswith(".js") or "/" in name:
            continue
        src = open(os.path.join(ROOT, name), encoding="utf-8", errors="replace").read()
        for lineno, line in enumerate(src.splitlines(), 1):
            if line.lstrip().startswith("//"):
                continue  # commented-out resources aren't loaded
            for path in path_re.findall(line):
                if "{" in path:
                    # Sequential resources: "images/x/frame{0}.png" -> at least one must exist.
                    pattern = re.compile("^" + re.sub(r"\\\{\d+\\\}", r"\\d+", re.escape(path)) + "$")
                    if not any(pattern.match(f) for f in shipped):
                        problems.append((name, lineno, path))
                elif path.endswith("/") or "+" in line.split(path)[1][:3]:
                    continue  # a folder or the start of a built-up path
                elif path not in shipped:
                    problems.append((name, lineno, path))
    return problems


def main():
    version = read_version()
    files = collect_files()

    problems = check_asset_case(files)
    if problems:
        print("These asset paths don't match a file exactly (check letter case):")
        for name, lineno, path in problems:
            print("  %s:%d  %s" % (name, lineno, path))
        sys.exit(1)

    if len(files) > ITCH_MAX_FILES:
        sys.exit("%d files; itch.io allows at most %d in an HTML zip" % (len(files), ITCH_MAX_FILES))

    out_dir = os.path.join(ROOT, "dist")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "strange-flesh-ce-%s.zip" % version)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(os.path.join(ROOT, f), f)

    size = os.path.getsize(out) / (1024.0 * 1024.0)
    print("%s  (%d files, %.1f MB)" % (os.path.relpath(out, ROOT), len(files), size))


if __name__ == "__main__":
    main()
