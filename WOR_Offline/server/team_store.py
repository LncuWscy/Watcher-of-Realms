# -*- coding: utf-8 -*-
"""队伍状态存储（阶段426）。

【背景】
客户端点「开始任务」前会发 10403 Cmd_Hero_EditTeam_CS，把队伍英雄告诉服务端。
之前没处理 -> 队伍丢失 -> 10603 时 vFightHeros=0 -> 战斗无角色。

【10403 结构（实测解析）】
Cmd_Hero_EditTeam_CS { mTeam: Map<队号, Vec<CmdHeroTeam>> }
  CmdHeroTeam { iHeroId(tag0), iSquadId(tag1), iLordPosition(tag2) }

真实请求体（tag5 业务负载）：
  70 60 01 00 01 50 02 70 00 a18d06 01 01 80 70 00 a28d06 01 01 80 80
  解析：mTeam=Map{1 -> Vec[ {100001,squad1}, {100002,squad1} ]}

【处理】
收到 10403 -> 解析 mTeam -> 存到全局队伍表 -> 回 10404（空 SC）
收到 10603 -> 从全局队伍表取当前队伍的英雄 -> 构造 10604 的 vHeroFight
"""
import threading

_team_lock = threading.Lock()
_team = {"current_team_id": 1, "heroes": []}  # heroes: [(iHeroId, iSquadId, iLordPosition)]


def set_team(team_id, heroes):
    """heroes: [(iHeroId, iSquadId, iLordPosition), ...]"""
    with _team_lock:
        _team["current_team_id"] = team_id
        _team["heroes"] = list(heroes)


def set_teams(teams, current_team_id=None):
    """Replace the process cache with all saved team slots."""
    normalized = {int(tid): list(members or []) for tid, members in (teams or {}).items()}
    if not normalized:
        normalized = {1: []}
    tid = int(current_team_id or min(normalized))
    if tid not in normalized:
        tid = min(normalized)
    with _team_lock:
        _team["current_team_id"] = tid
        _team["heroes"] = list(normalized[tid])


def get_team():
    with _team_lock:
        return _team["current_team_id"], list(_team["heroes"])


def parse_edit_team(cs_body):
    """解析 10403 请求体，返回 (team_id, [(hero_id, squad_id, lord_pos), ...])。

    实测结构（10403 的 tag5 业务负载）：
        SBeg(0)
          Map(tag0, count=1):          # mTeam
            key:   Pos(1)              # 队号
            value: Vec(2):             # 队伍成员 CmdHeroTeam
              SBeg(0): { iHeroId(tag0), iSquadId(tag1) }
              SBeg(0): { iHeroId(tag0), iSquadId(tag1) }
    """
    from sdp import parse_struct, T_SBEG, T_MAP, T_VEC
    if not cs_body:
        return None, []
    try:
        teams = parse_edit_teams(cs_body)
        if not teams:
            return None, []
        tid = max(teams)
        return tid, teams[tid]
    except Exception:
        return None, []


def parse_edit_teams(cs_body):
    """Parse the complete ``mTeam`` map as ``{team_id: members}``."""
    from sdp import parse_struct, T_SBEG, T_MAP, T_VEC
    if not cs_body:
        return {}
    try:
        fs, _ = parse_struct(cs_body)
        # 顶层可能是 SBeg 包一层
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        teams = {}
        for f in top:
            if f.typ == T_MAP:
                cnt, sub = f.value
                # Map 的 sub 是 [key, value, key, value, ...] 扁平列表
                i = 0
                while i + 1 < len(sub):
                    key_f = sub[i]
                    val_f = sub[i + 1]
                    i += 2
                    if key_f.typ != 0:
                        continue
                    team_id = int(key_f.value)
                    heroes = []
                    if val_f.typ == T_VEC:
                        vcnt, vsub = val_f.value
                        for el in vsub:
                            if el.typ == T_SBEG:
                                hid = squad = lord = 0
                                for g in el.value:
                                    if g.tag == 0 and g.typ == 0:
                                        hid = g.value
                                    elif g.tag == 1 and g.typ == 0:
                                        squad = g.value
                                    elif g.tag == 2 and g.typ == 0:
                                        lord = g.value
                                if hid > 0:
                                    heroes.append((hid, squad or 1, lord))
                    teams[team_id] = heroes
        return teams
    except Exception:
        return {}


if __name__ == "__main__":
    from sdp import parse_struct
    payload = bytes.fromhex(
        '70 60 01 00 01 50 02 70 00 a1 8d 06 01 01 80 70 00 a2 8d 06 01 01 80 80'
        .replace(' ', ''))
    tid, heroes = parse_edit_team(payload)
    print("队号:", tid)
    print("英雄:", heroes)
    set_team(tid, heroes)
    print("已保存:", get_team())
