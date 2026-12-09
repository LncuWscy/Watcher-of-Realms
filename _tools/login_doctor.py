# -*- coding: utf-8 -*-
r"""登录体检：拿一份存档，离线重放 10101 -> 10102，看客户端会不会卡在 64%。

【为什么需要这个】
  客户「进不去游戏、卡在 64%」的机制只有一个：
    服务端收到 10101 后必须回一条 **能被客户端解开的** 10102(Role_Init)。
    只要这一条没发出（代码抛异常）或者发出去解不开（字段/边界错位），
    客户端就停在「正在为您构建泰亚魔幻大陆 64%」不再前进 —— 没有报错、没有重连提示。
  而 10102 里有相当一部分内容是从**存档**派生出来的（引导进度、勋章墙、
  签名、订阅、伙伴/营地/万神殿的容器……）。存档是旧版本、字段形状变了，
  就会在这些地方抛异常。阶段593 实测：profile.medals 若是 {勋章id: 次数}（int
  而不是时间戳数组），role_init_fields() 抛 TypeError，整个 10102 没了。

【用法】
    python _tools/login_doctor.py                 # 体检默认存档（%LOCALAPPDATA%\WOR_Offline\save.json）
    python _tools/login_doctor.py 客户存档.json     # 体检指定存档（会拷到临时目录，不改原件）
    python _tools/login_doctor.py --json           # 同上，输出机读 JSON（自检脚本用）

退出码：0 = 10102 正常生成且自解析对齐；1 = 有问题（会打印卡点）。
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = os.path.join(ROOT, "WOR_Offline", "server")


def _default_save():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "WOR_Offline", "save.json")


def check(save_path, want_json=False):
    """在**临时副本**上重放一次登录，返回结论字典。"""
    tmp = tempfile.mkdtemp(prefix="wor_login_doctor_")
    dst = os.path.join(tmp, "save.json")
    if save_path and os.path.isfile(save_path):
        shutil.copy2(save_path, dst)
    os.environ["WOR_SAVE_PATH"] = dst
    # 与启动器（wor_migrated / wor_play）保持同一组默认，否则测不出真实形态。
    # 与启动器保持一致：原生教程关着就不发 mGuide（见 wor_play.allow_tutorial）。
    try:
        import wor_play as _wp
        os.environ.setdefault("WOR_RI_MGUIDE", "1" if _wp.allow_tutorial() else "0")
    except Exception:  # noqa: BLE001
        os.environ.setdefault("WOR_RI_MGUIDE", "0")
    os.environ.setdefault("WOR_RI_LOTTERY", "safe")
    os.environ.setdefault("WOR_RL102_MODE", "V2")
    for path in (HERE, SERVER):
        if path not in sys.path:
            sys.path.insert(0, path)

    result = {"save": save_path or "(默认路径，可能是新档)", "ok": False,
              "bytes": 0, "used": 0, "aligned": False, "label": "",
              "exc": "", "skipped": [], "log": ""}
    logpath = os.path.join(tmp, "login.log")
    lf = open(logpath, "w", encoding="utf-8")
    real = sys.stdout
    sys.stdout = lf
    try:
        import dualsrv_spawn as S
        raw, label = S.game_reply(10101, 1, b"")
        result["label"] = label
        result["bytes"] = len(raw)
        from sdp import parse_struct
        _fields, used = parse_struct(raw)
        result["used"] = used
        result["aligned"] = (used == len(raw))
        result["ok"] = True
    except Exception as exc:  # noqa: BLE001
        result["exc"] = "%s: %s" % (type(exc).__name__, exc)
    finally:
        sys.stdout = real
        lf.close()
    try:
        log = open(logpath, encoding="utf-8").read()
        result["skipped"] = [l.strip() for l in log.splitlines() if "可选组" in l]
        result["log"] = log
    except OSError:
        pass
    result["ok"] = bool(result["ok"] and result["aligned"])
    return result


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    want_json = "--json" in argv
    args = [a for a in argv if not a.startswith("--")]
    save = args[0] if args else _default_save()
    r = check(save, want_json)
    if want_json:
        print(json.dumps({k: v for k, v in r.items() if k != "log"},
                         ensure_ascii=False))
        return 0 if r["ok"] else 1
    print("存档：%s" % r["save"])
    if r["exc"]:
        print("结果：✗ 登录包生成时抛异常 —— 客户端会卡在 64%")
        print("      %s" % r["exc"])
        return 1
    print("Role_Init：%s" % r["label"])
    print("字节：%d（自解析对齐 %s）" % (r["bytes"], "是" if r["aligned"] else "否"))
    if r["skipped"]:
        print("被跳过的可选组（登录仍继续，但这些内容本次没下发）：")
        for line in r["skipped"][:12]:
            print("   " + line)
    if r["ok"]:
        print("结论：✓ 这份存档能正常登录；卡 64% 若仍发生，问题不在存档。")
        return 0
    print("结论：✗ 这份存档会让登录包发不出去/解不开 —— 就是卡 64% 的原因。")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
