# -*- coding: utf-8 -*-
"""One-time repair for the 21863 cost/count interpretation bug.

The broken transaction created artifact UIDs 1..40 from one request and charged
1600 fragments instead of 40.  This module is called only while the launcher has
stopped the old service tree.  It refuses to edit unless the complete transaction
fingerprint still matches.
"""
import hashlib
import json
import os
import shutil
import time


REPAIR_ID = "artifact-composite-21863-overdraw-v1"
EXPECTED_ITEM_IDS = [
    208301, 218101, 213001, 216901, 200098, 205001, 218101, 205201,
    207601, 201001, 218101, 218201, 206601, 211401, 202601, 205701,
    206001, 213701, 201101, 210401, 201001, 217201, 213401, 204201,
    207301, 200097, 205301, 215001, 203301, 206101, 219501, 220301,
    203001, 203901, 213901, 202401, 200092, 206801, 213201, 218201,
]


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest().upper()


def _fingerprint(player):
    artifacts = sorted(player.get("artifacts") or [],
                       key=lambda row: int(row.get("iItemUid") or 0))
    if len(artifacts) != len(EXPECTED_ITEM_IDS):
        return False, "artifact_count=%d" % len(artifacts)
    for index, (row, expected_id) in enumerate(zip(artifacts, EXPECTED_ITEM_IDS), 1):
        actual = (
            int(row.get("iItemUid") or 0),
            int(row.get("iItemId") or 0),
            int(row.get("iLevel") or 0),
            int(row.get("iStageLvl") or 0),
            int(row.get("iHeroId") or 0),
            int(row.get("bLocked") or 0),
        )
        expected = (index, expected_id, 1, 0, 0, 0)
        if actual != expected:
            return False, "uid=%d row=%r" % (index, actual)
    next_uid = int((player.get("next_uid") or {}).get("artifact") or 0)
    if next_uid != 41:
        return False, "next_uid=%d" % next_uid
    fragments = int((player.get("items") or {}).get("6057") or 0)
    if fragments not in (3630, 5190):
        return False, "item_6057=%d" % fragments
    return True, "matched"


def apply(save_path, docs_dir):
    marker = os.path.join(docs_dir, REPAIR_ID + ".applied.json")
    if os.path.isfile(marker):
        return {"status": "already_applied", "marker": marker}

    with open(save_path, "r", encoding="utf-8") as fh:
        saved = json.load(fh)
    player = saved.get("player") or {}
    matched, reason = _fingerprint(player)
    if not matched:
        return {"status": "not_applicable", "reason": reason}

    os.makedirs(docs_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(docs_dir,
                          "save.before-artifact-overdraw-repair-%s.json" % stamp)
    shutil.copy2(save_path, backup)
    before_sha256 = _sha256(backup)
    before_fragments = int(player["items"]["6057"])

    player["artifacts"] = []
    player.setdefault("next_uid", {})["artifact"] = 1
    if before_fragments == 3630:
        player["items"]["6057"] = 5190

    temp = save_path + ".artifact-overdraw-repair.tmp"
    try:
        with open(temp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(saved, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        with open(temp, "r", encoding="utf-8") as fh:
            checked = json.load(fh)
        checked_player = checked.get("player") or {}
        if (checked_player.get("artifacts") != [] or
                int(checked_player["next_uid"]["artifact"]) != 1 or
                int(checked_player["items"]["6057"]) != 5190):
            raise ValueError("repaired save failed validation")
        os.replace(temp, save_path)
    finally:
        if os.path.exists(temp):
            os.remove(temp)

    result = {
        "status": "applied",
        "repair_id": REPAIR_ID,
        "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "save": os.path.abspath(save_path),
        "backup": os.path.abspath(backup),
        "removed_artifacts": 40,
        "next_artifact_uid": 1,
        "item_6057_before": before_fragments,
        "item_6057_after": 5190,
        "before_sha256": before_sha256,
        "after_sha256": _sha256(save_path),
    }
    marker_temp = marker + ".tmp"
    with open(marker_temp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(marker_temp, marker)
    result["marker"] = marker
    return result

