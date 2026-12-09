# -*- coding: utf-8 -*-
"""回归：原生新手教程默认必须关着（客户「卡 64%」的共同点）。

现象：客户旧存档进不去，把存档剪切走（= 全新档）也进不去，
      都停在「正在为您构建泰亚魔幻大陆 64%」。
分析：两条路唯一共同点 = 原生教程开着。新档没有存档 ⇒ tutorial_mode_for_save()
      返回 True；旧版本存档里写着 tutorial_enabled=true ⇒ 也 True。
      而客户端 GameGuide 要跟服务端 mGuide/新手关一步步对齐，不齐就卡死在那条
      加载条上（不报错、不重连）。我们自己的存档早就「跳过引导」，所以本地复现不到。
对策：tutorial_mode_for_save() 默认返回 False，并在同一处把存档改成
      「引导全完成」（= GM 面板「跳过新手引导」）。要原生教程：WOR_ALLOW_TUTORIAL=1。

用法：python _tools/selfcheck/verify_tutorial_gate.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "_tools"))
sys.path.insert(0, os.path.join(ROOT, "WOR_Offline", "server"))

fails = []


def check(name, cond, detail=""):
    print("   [%s] %-44s %s" % ("OK" if cond else "!!", name, detail))
    if not cond:
        fails.append(name)


def player_of(path):
    with open(path, encoding="utf-8") as fh:
        return (json.load(fh) or {}).get("player") or {}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    os.environ.pop("WOR_ALLOW_TUTORIAL", None)
    os.environ.pop("WOR_SKIP_TUTORIAL_SAVE", None)
    import wor_play as W

    tmp = tempfile.mkdtemp(prefix="wor_tut_gate_")

    print("① 全新档（存档不存在）：默认关教程，并把引导写满")
    fresh = os.path.join(tmp, "new", "save.json")
    mode = W.tutorial_mode_for_save(fresh)
    p = player_of(fresh)
    check("返回 False（不跑原生教程）", mode is False, str(mode))
    check("存档被建出来并写了标记", os.path.isfile(fresh))
    check("tutorial_enabled=False", p.get("tutorial_enabled") is False)
    check("skip_stage1/guideDisabled 都写了",
          p.get("skip_stage1") is True and p.get("guideDisabled") is True)
    check("引导记录写满 512 条", len(p.get("guides") or {}) == 512,
          str(len(p.get("guides") or {})))

    print()
    print("② 第二次调用不改档（幂等）")
    before = open(fresh, "rb").read()
    check("再调一次仍 False", W.tutorial_mode_for_save(fresh) is False)
    check("文件字节没变", open(fresh, "rb").read() == before)

    print()
    print("③ 旧版本存档（tutorial_enabled=true）也要被关掉")
    legacy = os.path.join(tmp, "legacy.json")
    json.dump({"version": 1, "player": {"tutorial_enabled": True,
                                        "stages": {"1001001": 3},
                                        "heroes": [{"iHeroId": 100001,
                                                    "iBaseId": 2001,
                                                    "iLevel": 1}]}},
              open(legacy, "w", encoding="utf-8"), ensure_ascii=False)
    check("返回 False", W.tutorial_mode_for_save(legacy) is False)
    pl = player_of(legacy)
    check("tutorial_enabled 被改成 False", pl.get("tutorial_enabled") is False)
    check("原有进度没被清（关卡/英雄还在）",
          pl.get("stages") == {"1001001": 3} and len(pl.get("heroes") or []) == 1,
          "stages=%s heroes=%d" % (pl.get("stages"), len(pl.get("heroes") or [])))

    print()
    print("④ 已经是关闭状态的档：一个字节都不许动")
    off = os.path.join(tmp, "off.json")
    json.dump({"version": 1, "player": {
        "tutorial_enabled": False, "guideDisabled": True, "skip_stage1": True,
        "tutorial_mode": False,
        "guides": dict((str(i), {}) for i in range(512))}},
        open(off, "w", encoding="utf-8"), ensure_ascii=False)
    before = open(off, "rb").read()
    check("返回 False", W.tutorial_mode_for_save(off) is False)
    check("字节未变", open(off, "rb").read() == before)

    print()
    print("⑤ WOR_ALLOW_TUTORIAL=1 恢复原生教程（老行为）")
    os.environ["WOR_ALLOW_TUTORIAL"] = "1"
    allow_new = os.path.join(tmp, "allow_new.json")
    check("全新档返回 True", W.tutorial_mode_for_save(allow_new) is True)
    check("此时不建档、不写标记", not os.path.exists(allow_new))
    os.environ.pop("WOR_ALLOW_TUTORIAL")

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
