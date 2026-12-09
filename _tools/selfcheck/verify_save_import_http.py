# -*- coding: utf-8 -*-
"""对运行中的 GM 服务做一轮真实 HTTP 验证。"""
import json, os, sys, urllib.request, tempfile, shutil

BASE = "http://127.0.0.1:4700"

def get(path, raw=False):
    with urllib.request.urlopen(BASE + path, timeout=20) as r:
        body = r.read()
        if raw:
            return r.headers.get("Content-Disposition"), body
        return json.loads(body.decode("utf-8"))

def post(path, payload):
    req = urllib.request.Request(BASE + path,
                                 data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode("utf-8"))

fails = []
def ck(name, cond, detail=""):
    print("   [%s] %-42s %s" % ("OK" if cond else "!!", name, detail[:90]))
    if not cond: fails.append(name)

print("① 导出当前存档（应为附件下载）")
disp, blob = get("/api/save/export", raw=True)
ck("带 Content-Disposition", bool(disp) and "attachment" in (disp or ""), str(disp))
ck("文件名是 save-*.json", "save-" in (disp or ""), str(disp))
exported = blob.decode("utf-8")
ck("内容是合法 JSON", bool(json.loads(exported)), str(len(blob)) + "B")

print("② 预览：拿导出内容反过来当导入源")
r = post("/api/save/import-preview", {"content": exported})
ck("预览通过", r["ok"], r.get("msg", ""))
ck("预览出玩家名", bool(r["data"].get("name")), str(r["data"].get("name")))
ck("预览出英雄数", isinstance(r["data"].get("heroes"), int), str(r["data"].get("heroes")))

print("③ 坏文件必须被挡下")
r = post("/api/save/import-preview", {"content": "这不是存档"})
ck("坏内容被拒", not r["ok"], r.get("msg", ""))
r = post("/api/save/import", {"content": "这不是存档", "confirm": "IMPORT"})
ck("坏内容真导入也拒", not r["ok"], r.get("msg", ""))

print("④ 从已有备份导回（用刚才导出的原档做目标）")
tmpdir = tempfile.mkdtemp(prefix="wor_http_")
target = os.path.join(tmpdir, "given.json")
open(target, "w", encoding="utf-8").write(exported)
r = post("/api/save/import", {"path": target, "confirm": "IMPORT"})
ck("按路径导入成功", r["ok"], r.get("msg", ""))
ck("返回里有备份路径", os.path.isfile(r["data"].get("backup") or ""), str(r["data"].get("backup")))
ck("返回里报了存档路径", bool(r["data"].get("path")), str(r["data"].get("path")))

print("⑤ 导入后状态正常（面板能读到玩家）")
st = get("/api/player")
ck("/api/player 还能用", st["ok"], st.get("msg", ""))
ck("等级是数字", isinstance(st["data"].get("level"), int), str(st["data"].get("level")))
info = get("/api/status")
ck("/api/status 还能用", info["ok"], "")
ck("存档路径没变", info["data"]["save"]["path"].endswith("save.json"),
   info["data"]["save"]["path"])

print("⑥ 导回备份列表里最新那份（模拟客户点「导回」）")
lst = get("/api/save/import-list")
ck("备份列表可用", lst["ok"], lst.get("msg", ""))
newest = lst["data"]["rows"][0]
r = post("/api/save/import", {"path": newest["path"], "confirm": "IMPORT"})
ck("导回最新备份成功", r["ok"], r.get("msg", ""))

shutil.rmtree(tmpdir, ignore_errors=True)
print()
print("ALL PASS" if not fails else "FAILS: %s" % fails)
sys.exit(1 if fails else 0)
