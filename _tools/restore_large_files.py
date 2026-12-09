#!/usr/bin/env python3
"""从 _gitparts/ 还原所有分卷文件。用法: python _tools/restore_large_files.py"""
import os, sys, hashlib, json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "_gitparts")

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()

def main():
    mpath = os.path.join(OUT, "manifest.json")
    with open(mpath, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    for item in manifest:
        rel = item["path"]
        target = os.path.join(ROOT, rel.replace("/", os.sep))
        print("RESTORING:", rel, "(%.1f MB)" % (item["size"]/1048576))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        h = hashlib.sha256()
        with open(target, "wb") as tf:
            for part in item["parts"]:
                ppath = os.path.join(OUT, part["name"].replace("/", os.sep))
                with open(ppath, "rb") as pf:
                    data = pf.read()
                if hashlib.sha256(data).hexdigest() != part["sha256"]:
                    print("  ERROR: part checksum mismatch:", part["name"])
                    sys.exit(1)
                tf.write(data)
                h.update(data)
        actual = h.hexdigest()
        if actual != item["sha256"]:
            print("  ERROR: final checksum mismatch:", rel)
            sys.exit(1)
        print("  OK", actual[:16])
    print("DONE:", len(manifest), "files restored")

if __name__ == "__main__":
    main()
