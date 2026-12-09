# -*- coding: utf-8 -*-
"""把 Stage 表里 m_StageId=1003012 的 m_LightScene 改掉，再写回 Document.unity3d。

【为什么要改这张表】
  客户端换场景走 MUF.Resource.ResourceLocationMap.GenLocation(asset, SCENE)，
  它查的是 init.unity3d 里那份 TextAsset "manifest"（5.4MB 自定义序列化表）。
  那张表里有 Scene_03012 -> Scenes/Scene_03012.unity3d，
  却没有 Scene_03012A（磁盘上确实放着 Scenes/Scene_03012A.unity3d）。
  实测日志：
    LoadAssetAsync Failed:Scene_03012A,Scene Can not found resource:Scene_03012A
    Load Scene Failed!!!!! SceneName : Scene_03012A
  N3-1..N3-11 要的 Scene_xxxxA 全在表里，只有 N3-12 这条漏了 —— 打包时漏登记。

  改映射表要动 5.4MB 的自定义二进制结构（名字区与变长记录区交错、带段计数），
  而且它每条还挂 4 字节自定义哈希（crc32/adler/md5 都对不上），风险过高。
  Stage 表的 m_LightScene 只是普通字符串字段，用现成的 muf_encode 重编码，
  与原文件逐字节同构（往返验证 identical=True），可控得多。

【改成什么】
  Scene_03012 —— 映射表里有、指向 Scenes/Scene_03012.unity3d，该 bundle 内确有
  名为 Scene_03012 的 Scene 资产。它与 03012A 是同一片沼泽地图的两个光照版本：
  RenderSettings / 雾色 / 灯光颜色强度逐项一致，只有 lightmap 内容不同。

用法：
  python _tools/fix_stage_03012_lightscene.py --check
  python _tools/fix_stage_03012_lightscene.py
"""
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "WOR_Offline", "server"))

import UnityPy  # noqa: E402
import delim  # noqa: E402
import muf_encode as E  # noqa: E402
import muf_rowencode as R  # noqa: E402

UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

DOC = os.path.join(ROOT, "Watcher of Realms_Data", "StreamingAssets",
                   "Document", "Document.unity3d")
TABLE = "Stage"
STAGE_ID = 1003012          # N3-12 花母
FIELD = "m_LightScene"
OLD = "Scene_03012A"
NEW = "Scene_03012"


def _raw_of(d):
    sc = d.m_Script
    return sc.encode("utf-8", "surrogateescape") if isinstance(sc, str) else bytes(sc)


def _patched_bytes(raw):
    """改一行的 m_LightScene，返回新的整表字节；不需要改就返回 None。"""
    parsed = delim.parse_table(raw, name=TABLE, decode=True)
    rows = parsed["rows"] or []
    idx = next((i for i, r in enumerate(rows)
                if int(r.get("m_StageId") or 0) == STAGE_ID), None)
    if idx is None:
        raise RuntimeError("Stage 表里没有 m_StageId=%d" % STAGE_ID)
    cur = rows[idx].get(FIELD)
    if cur == NEW:
        return None
    if cur != OLD:
        raise RuntimeError("预期 %r，实际 %r —— 表可能已被改过" % (OLD, cur))

    lay = E.parse_layout(raw)
    pindex = {}
    for i, s in enumerate(lay["pool"]):
        pindex.setdefault(s, i)
    if NEW not in pindex:
        raise RuntimeError("字符串池里没有 %r" % NEW)

    schema = delim.build_schema(delim.fields_for(TABLE)[0],
                                len(parsed["dict_key_types"]))
    out_rows = []
    for i, r in enumerate(rows):
        key = list(parsed["dict"][i]["key"])
        vals = {fn: r.get(fn) for (_o, _t, fn, _k, _s) in schema}
        if i == idx:
            vals[FIELD] = NEW
        out_rows.append((key, R.encode_row(schema, vals, pindex)))
    return E.build_fresh(raw, lay, out_rows, [], len(parsed["dict_key_types"]))


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    if not os.path.isfile(DOC):
        print("[X] 找不到 %s" % DOC)
        return 1

    env = UnityPy.load(DOC)
    target = None
    for o in env.objects:
        if o.type.name != "TextAsset":
            continue
        d = o.read()
        if str(getattr(d, "m_Name", "")) == TABLE:
            target = o
            break
    if target is None:
        print("[X] Document.unity3d 里没有 Stage 表")
        return 1

    old_raw = _raw_of(target.read())
    print("Stage 表 %d 字节" % len(old_raw))
    try:
        new_raw = _patched_bytes(old_raw)
    except Exception as e:
        print("[X] %s" % e)
        return 1
    if new_raw is None:
        print("\n已经修好（%s = %r），无需改动" % (FIELD, NEW))
        return 0

    print("改：m_StageId=%d  %s: %r -> %r" % (STAGE_ID, FIELD, OLD, NEW))
    print("表字节 %d -> %d" % (len(old_raw), len(new_raw)))
    if "--check" in argv:
        print("\n（--check 不写盘）")
        return 1

    backup = DOC + ".bak-stage312-" + time.strftime("%Y%m%d_%H%M%S")
    shutil.copy2(DOC, backup)

    d = target.read()
    d.m_Script = new_raw.decode("utf-8", "surrogateescape") \
        if isinstance(d.m_Script, str) else new_raw
    target.save_typetree(d)                 # 必须走 typetree，否则回写后表结构损坏
    out = env.file.save(packer="lz4")

    tmp = DOC + ".tmp-new"
    with open(tmp, "wb") as f:
        f.write(out)

    # 写入前先验证：新包里 Stage 表能正常解码，且只改了这一行
    chk = UnityPy.load(tmp)
    got_raw = got_rows = None
    for o in chk.objects:
        if o.type.name != "TextAsset":
            continue
        dd = o.read()
        if str(getattr(dd, "m_Name", "")) != TABLE:
            continue
        got_raw = _raw_of(dd)
        break
    if got_raw != new_raw:
        os.unlink(tmp)
        print("[X] 回写后 Stage 表内容不一致（%s vs %s），已放弃写入"
              % (len(got_raw or b""), len(new_raw)))
        return 1
    parsed = delim.parse_table(got_raw, name=TABLE, decode=True)
    got_rows = parsed["rows"] or []
    old_parsed = delim.parse_table(old_raw, name=TABLE, decode=True)
    if len(got_rows) != len(old_parsed["rows"] or []):
        os.unlink(tmp)
        print("[X] 行数变了，已放弃写入")
        return 1
    hit = [r.get(FIELD) for r in got_rows
           if int(r.get("m_StageId") or 0) == STAGE_ID]
    if hit != [NEW]:
        os.unlink(tmp)
        print("[X] 字段没改到（%r），已放弃写入" % (hit,))
        return 1

    os.replace(tmp, DOC)
    print("\n已写入。备份：%s" % os.path.basename(backup))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
