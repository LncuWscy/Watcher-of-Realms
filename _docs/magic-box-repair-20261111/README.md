# 魔兵魔匣开箱修复

日期：2026-11-11。

## 根因

- `命运魔匣`（228）和 `天命魔匣`（230）的掉落组把候选魔兵写在
  `DropGroup.m_ItemIconNum`，格式为 `物品 ID / 数量 / 权重` 三元组；旧离线服务端只读取固定奖励列
  `m_DropGroupItemIcon`，因此两个箱子都被拒绝为“无可解析奖励”。
- 热更新重复行 `35472` 只有背包显示信息，没有使用列和掉落组，实际拥有该 ID 时同样无法打开。
- 客户端旧的魔兵箱判断只认当前箱子 ID，旧箱子不会走完整的可使用判断。

## 修复

- `cfg469.py` 增加候选掉落解析，并将 `35472` 的使用配置映射到 228；扣除和推送仍保留玩家实际请求的 ID。
- `item_handlers.py` 按配置权重逐箱选择候选；客户端传入合法选择时优先使用该选择。
- 开出的魔兵整卡继续交给现有 `soldier.pushes`，自动解锁或按原规则转化为碎片。
- `soldier_repair_patch.lua` 让 228、230、35472 都通过 `ItemData:IsMagicBox`，不改变其它道具判断。

## 验证

- `_tools/selfcheck/verify_magic_boxes.py`：三种 ID、两组候选池、权重选择和指定选择全部通过。
- `python test_soldier.py -q`：17 项通过。
- `python -m unittest test_equip_workshop test_equip_gem -q`：63 项通过。
- 客户端 Lua 回归已加入 `verify_soldier_client.py`；当前执行环境缺少 `lupa`，未能执行 Lua 运行时测试。

本次未启动、连接或重启游戏/服务端，未读取或修改 `saves` 下的真实玩家存档，也未修改官服客户端目录。
