#!/usr/bin/env python3
"""合并 game.part* 分卷并校验 SHA256。"""
import os, sys, hashlib, json, glob

DIR = sys.argv[1] if len(sys.argv) > 1 else "."
parts = sorted(glob.glob(os.path.join(DIR, "game.part*")))
mfile = os.path.join(DIR, "game.manifest.json")
expected = None
if os.path.exists(mfile):
    with open(mfile, encoding="utf-8") as f:
        m = json.load(f)
    expected = m.get("sha256")
    print("expect %d parts, sha256=%s" % (len(m.get("parts", [])), expected))
out = os.path.join(DIR, "game_merged.zip")
h = hashlib.sha256()
with open(out, "wb") as wf:
    for p in parts:
        print("append", os.path.basename(p))
        with open(p, "rb") as pf:
            for chunk in iter(lambda: pf.read(8*1024*1024), b""):
                wf.write(chunk)
                h.update(chunk)
actual = h.hexdigest()
print("size=%.2f GB" % (os.path.getsize(out)/1073741824))
print("sha256=%s" % actual)
print("MATCH" if actual == expected else "MISMATCH - 请重新下载不完整的分卷")
