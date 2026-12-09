# -*- coding: utf-8 -*-
"""回归：旧存档（字段形状变了）不许把登录打死。

客户现象：进游戏卡在「正在为您构建泰亚魔幻大陆 64%」。
根因链路：10101 的应答只要抛一次异常，连接就被 finally 关掉，
客户端收不到 10102 ⇒ 加载条永远停在 64%（没有报错、没有重连提示）。
而 10102 里有相当一部分是从存档派生的（勋章墙/签名/引导/订阅/营地…）。

阶段593 实测能打死登录的两份旧档：
  · profile.medals = {勋章id: 次数}    -> role_init_fields() TypeError: 'int' object is not iterable
  · profile 整个是字符串                -> AttributeError: 'str' object has no attribute 'setdefault'

本自检对每种旧形状都要求 login_doctor --json 仍然 ok=true（10102 发得出去、自解析对齐）。

用法：python _tools/selfcheck/verify_login_legacy_save.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DOCTOR = os.path.join(ROOT, "_tools", "login_doctor.py")

fails = []


def check(name, cond, detail=""):
    print("   [%s] %-46s %s" % ("OK" if cond else "!!", name, detail))
    if not cond:
        fails.append(name)


CASES = {
    "勋章是次数(int)": {"profile": {"signature": "", "medals": {"1": 3, "2": 1},
                                    "slots": [1, 2]}},
    "勋章键不是数字": {"profile": {"signature": "x", "medals": {"abc": [1, 2]},
                                    "slots": ["x", 1]}},
    "profile 是字符串": {"profile": "oops"},
    "profile 是列表": {"profile": [1, 2, 3]},
    "引导是列表": {"guides": [19, 39, 46]},
    "引导值是整数": {"guides": {"0": 3, "19": 3}},
    "引导 mInfo 是列表": {"guides": {"19": {"iStep": 3, "mInfo": ["111", "0"]}}},
    "meta500 桶类型错": {"meta500": {"version": 1, "union": [], "tower": {},
                                     "srpg": {}, "dungeon": {}, "equipDrop": {},
                                     "equipSecret": {}}},
    "货币/背包值是字符串": {"currency": {"coin": "x", "diamond": None, "energy": "-5"},
                            "items": {"5": "12"}},
}


def run_doctor(save_path):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.run([sys.executable, DOCTOR, save_path, "--json"],
                          capture_output=True, text=True, timeout=300,
                          encoding="utf-8", errors="replace", env=env)
    out = (proc.stdout or "").strip().splitlines()
    for line in reversed(out):
        line = line.strip()
        if line.startswith("{"):
            return json.loads(line)
    return {"ok": False, "exc": (proc.stderr or proc.stdout or "no output")[-300:]}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    tmp = tempfile.mkdtemp(prefix="wor_legacy_login_")
    print("① 空档（新号）必须能登录")
    empty = os.path.join(tmp, "empty.json")
    json.dump({"version": 1}, open(empty, "w", encoding="utf-8"))
    r = run_doctor(empty)
    check("新档 10102 正常", r.get("ok") is True, r.get("label") or r.get("exc", ""))

    print()
    print("② 旧形状存档逐个过（每种都必须回得出 10102）")
    for index, (name, patch) in enumerate(sorted(CASES.items())):
        path = os.path.join(tmp, "save_%d.json" % index)
        doc = {"version": 1, "player": dict(patch)}
        json.dump(doc, open(path, "w", encoding="utf-8"), ensure_ascii=False)
        r = run_doctor(path)
        check(name, r.get("ok") is True,
              (r.get("label") or "") if r.get("ok") else r.get("exc", ""))

    print()
    print("③ 兜底包本身必须是合法 10102")
    probe = os.path.join(tmp, "probe.py")
    body = (
        "import os,sys,tempfile\n"
        "os.environ['WOR_SAVE_PATH']=os.path.join(tempfile.mkdtemp(),'s.json')\n"
        "sys.path.insert(0, r'%s')\n" % os.path.join(ROOT, "_tools") +
        "sys.path.insert(0, r'%s')\n" % os.path.join(ROOT, "WOR_Offline", "server") +
        "import io\n"
        "lf=open(os.devnull,'w'); real=sys.stdout; sys.stdout=lf\n"
        "import dualsrv_spawn as S\n"
        "raw=S._fallback_role_init(seq=3)\n"
        "sys.stdout=real\n"
        "from sdp import parse_struct\n"
        "f,u=parse_struct(raw)\n"
        "print('%d %d' % (len(raw), u))\n")
    open(probe, "w", encoding="utf-8").write(body)
    proc = subprocess.run([sys.executable, probe], capture_output=True, text=True,
                          timeout=300, encoding="utf-8", errors="replace",
                          env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    out = (proc.stdout or "").strip().split()
    ok = len(out) == 2 and out[0] == out[1] and int(out[0]) > 0
    check("兜底 Role_Init 自解析对齐", ok, proc.stdout.strip() or proc.stderr[-200:])

    print()
    if fails:
        print("FAILED（%d 项）" % len(fails))
        for f in fails:
            print("   -", f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
