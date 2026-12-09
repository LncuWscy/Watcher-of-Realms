#!/usr/bin/env python3
"""把超过 GitHub 100MB 限制的文件切成 95MB 分卷，生成清单与还原脚本。"""
import os, sys, hashlib, json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "_gitparts")
CHUNK = 95 * 1024 * 1024   # 95MB，低于 GitHub 100MB 硬限制
LIMIT = 100 * 1024 * 1024

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()

def main():
    os.makedirs(OUT, exist_ok=True)
    manifest = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        if OUT in dirpath or ".git" in dirpath:
            continue
        for name in filenames:
            fp = os.path.join(dirpath, name)
            try:
                size = os.path.getsize(fp)
            except OSError:
                continue
            if size <= LIMIT:
                continue
            rel = os.path.relpath(fp, ROOT).replace("\\", "/")
            h = sha256_file(fp)
            nparts = (size + CHUNK - 1) // CHUNK
            entries = []
            with open(fp, "rb") as f:
                for i in range(nparts):
                    part_name = rel + ".part%03d" % (i + 1)
                    part_path = os.path.join(OUT, part_name.replace("/", os.sep))
                    os.makedirs(os.path.dirname(part_path), exist_ok=True)
                    data = f.read(CHUNK)
                    ph = hashlib.sha256(data).hexdigest()
                    with open(part_path, "wb") as pf:
                        pf.write(data)
                    entries.append({"name": part_name, "size": len(data), "sha256": ph})
                    print("PART %s (%d/%d) %.1fMB" % (rel, i+1, nparts, len(data)/1048576))
            manifest.append({"path": rel, "size": size, "sha256": h, "parts": entries})
    mpath = os.path.join(OUT, "manifest.json")
    with open(mpath, "w", encoding="utf-8") as mf:
        json.dump(manifest, mf, ensure_ascii=False, indent=2)
    print("MANIFEST:", mpath, "FILES:", len(manifest))

if __name__ == "__main__":
    main()
