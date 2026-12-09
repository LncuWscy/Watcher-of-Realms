"""Verify the two magic soldier boxes and the legacy duplicate id offline."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'WOR_Offline/server'))

import cfg469
import item_handlers


def main():
    expected_groups = {228: 3001745, 230: 3001890, 35472: 3001745}
    for item_id, group_id in expected_groups.items():
        groups = cfg469.item_drop_groups(item_id)
        assert groups == [group_id], (item_id, groups)
        choices = cfg469.drop_group_item_choices(group_id)
        assert choices and all(cfg469.item(iid) for iid, _num, _weight in choices)
        plan = item_handlers.plan_use(item_id, 1)
        assert plan['ok'], (item_id, plan)
        assert len(plan['drops']) == 1 and plan['drops'][0][1] == 1, plan
        assert plan['drops'][0][0] in {iid for iid, _num, _weight in choices}, plan
        selected = choices[-1][0]
        chosen = item_handlers.plan_use(item_id, 1, choose=[selected])
        assert chosen['ok'] and chosen['drops'] == [(selected, choices[-1][1])], chosen
    print('ALL PASS: magic soldier box groups, weighted candidates, choice handling and legacy alias')


if __name__ == '__main__':
    main()
