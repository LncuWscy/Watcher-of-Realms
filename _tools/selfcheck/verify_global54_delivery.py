"""Regression checks for the v54 runtime content delivery."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
EXPECTED = json.loads((Path(__file__).with_name("global54_delivery_expected.json")).read_text(encoding="utf-8"))


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


class Global54DeliveryTests(unittest.TestCase):
    def test_all_new_resource_hashes_match(self) -> None:
        for name, expected in EXPECTED["new_resources"].items():
            self.assertEqual(digest(ROOT / name), expected, name)

    def test_global54_resources_are_isolated(self) -> None:
        paths = EXPECTED["new_resources"]
        bundles = [path for path in paths if path.endswith(".unity3d")]
        self.assertTrue(bundles)
        self.assertTrue(all("StreamingAssets/OfflineGlobal/v54/" in path for path in bundles))

    def test_new_pools_exist_in_all_server_indexes(self) -> None:
        ids = {str(value) for value in EXPECTED["new_pool_ids"]}
        server = ROOT / "WOR_Offline/server"
        pools = json.loads((server / "gacha_cfg.json").read_text(encoding="utf-8"))["pools"]
        events = json.loads((server / "gacha_events.json").read_text(encoding="utf-8"))["limited_pools"]
        names = json.loads((server / "gacha_names.json").read_text(encoding="utf-8"))["names"]
        self.assertTrue(ids <= set(pools))
        self.assertTrue(ids <= {str(row["pool_id"]) for row in events})
        self.assertTrue(ids <= set(names))

    def test_stage_loader_installs_global54_catalog(self) -> None:
        source = (ROOT / "_tools/stage366.py").read_text(encoding="utf-8")
        self.assertIn("global54_content_patch.lua", source)
        self.assertIn("global54_resources.lua", (ROOT / "_tools/global54_content_patch.lua").read_text(encoding="utf-8"))

    def test_server_mechanics_are_scoped_to_new_pools(self) -> None:
        source = (ROOT / "WOR_Offline/server/global54_summon.py").read_text(encoding="utf-8")
        self.assertIn("POOL_IDS=frozenset((29203,29204,39204,49082))", source)
        self.assertIn("source_version", source)

    def test_candidate_has_every_required_runtime_member(self) -> None:
        for name in EXPECTED["required_runtime_members"]:
            self.assertTrue((ROOT / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
