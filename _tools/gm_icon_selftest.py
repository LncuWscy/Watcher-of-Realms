# -*- coding: utf-8 -*-
"""阶段587 验收：客户空缓存场景下打开物品页，全程不得出现秒级等待。"""
import os, sys, time, tempfile, threading, shutil, urllib.request, urllib.error, json

ROOT = r"D:\\Yx\\WOR"
sys.path.insert(0, os.path.join(ROOT, "_gm"))
sys.path.insert(0, os.path.join(ROOT, "WOR_Offline", "server"))
os.chdir(ROOT)

tmp = tempfile.mkdtemp(prefix="gm_587_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
os.environ["WOR_GM_ICON_DIR"] = os.path.join(tmp, "icons")
os.environ["WOR_GM_ICON_PREWARM"] = "0"
os.makedirs(os.environ["WOR_GM_ICON_DIR"])

import gm_service as gs
port = gs.start(port=4795, mode="standalone")
B = "http://127.0.0.1:%d" % port

def req(path):
    t0 = time.time()
    try:
        with urllib.request.urlopen(B + path, timeout=120) as r:
            return (time.time() - t0) * 1000, r.status, r.read()
    except urllib.error.HTTPError as e:
        return (time.time() - t0) * 1000, e.code, e.read()
    except Exception:
        return (time.time() - t0) * 1000, -1, b""

fails = []

ms, st, body = req("/api/status")
print("api/status        %6.0f ms  %s" % (ms, st))
if ms > 2000: fails.append("status 首包 %.0fms > 2s" % ms)

ms, st, body = req("/api/catalog/items?limit=50")
rows = json.loads(body.decode("utf-8"))["data"]["rows"]
print("catalog/items     %6.0f ms  %s  %d 行" % (ms, st, len(rows)))
if ms > 2000: fails.append("catalog %.0fms > 2s" % ms)

names = [r.get("icon") for r in rows if r.get("icon")]
res = []
def hit(n): res.append(req("/icon/%s.png" % n))

t0 = time.time()
ths = [threading.Thread(target=hit, args=(n,)) for n in names]
for th in ths: th.start()
for th in ths: th.join()
el = time.time() - t0
codes = {}
for _, c, _b in res: codes[c] = codes.get(c, 0) + 1
print("首屏 %d 张图标   %6.2fs  最慢 %.0f ms  %s" % (len(res), el, max(r[0] for r in res), codes))
if el > 3: fails.append("首屏图标 %.1fs > 3s" % el)
if max(r[0] for r in res) > 3000: fails.append("单张最慢 %.0fms > 3s" % max(r[0] for r in res))

print()
print("RESULT:", "PASS" if not fails else "FAIL " + str(fails))
gs.stop()
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(0 if not fails else 1)
