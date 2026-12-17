# WOR 单机离线端

基于 Watcher of Realms 1.6.39.829.1 的本地离线服务端、启动链与配套工具。

潮汐守望者12.6更新 pc单机版 一键端 全英雄满养成 免联网 Gm控制面版 包更新

双击WORServer.exe，30-50秒进主城，不用装环境、不用改配置、不用联网
免账号、免登录、免月卡，全程本地运行，断网也能玩
全英雄（有权游的角色）/全皮肤/全装备随便调，钻石金币体力随便加，抽卡想抽就抽
自带独立gm面板（浏览器127.0.0.1:4700），发道具、发英雄、改资源、跳任务，点一下就到账
主线/副本/召唤/公会/英雄养成（升级升星技能觉醒）全都能玩
存档本地，随时备份，删掉save.json就是全新开局
只有Windows端

目前是国际服12月6日版本

【运行环境】Win10/Win11 64位，8G+内存，硬盘留20G

纯本地单机，和官方服务器完全没关系，不能登录官号，不和线上数据互通，仅供个人离线娱乐

本仓库含**源码、脚本与文档**；完整游戏本体（17.67GB）在 [Releases](https://github.com/LncuWscy/wor-offline/releases) 下载。

## 快速开始

1. 从网盘下载完整资源包，解压到本仓库同级目录（D:/Yx/WOR）。
2. 同步国际服12月6号的新的两个角色。夸链接：https://pan.quark.cn/s/31a318121c1d
3. 右键 `首次安装_离线.cmd` → 以管理员身份运行（写入 hosts、加防火墙规则、启动服务端）。
4. 之后双击 `一键启动.cmd` 即可。

> 完整说明见 [使用说明.md](使用说明.md)，语音切换见 [语音切换说明.md](语音切换说明.md)。

## 目录

| 路径 | 说明 |
|---|---|
| `_tools/` | 服务端启动链与补丁脚本 |
| `WOR_Offline/server/` | 业务逻辑（Python） |
| `_docs/` | 资源表、协议定义、配置 |
| `tools/` | 辅助工具 |
| `procedures/` | 踩坑记录 |
| `saves/save.json` | 存档（首次启动自动创建，不入库） |


## 下载完整游戏

完整可玩的游戏本体（17.67GB）在 [Releases → v1.0-game](https://github.com/LncuWscy/wor-offline/releases/tag/v1.0-game)。

- 下载全部 21 个 `game.part*` 分卷 + `game.manifest.json` + `merge_windows.cmd`（或 `merge_verify.py`）到同一文件夹
- Windows 双击 `merge_windows.cmd`，或运行 `python merge_verify.py .` 合并并校验
- 合并得到 `game_merged.zip` 即完整游戏包，解压即用
- 校验 SHA256：`8ef0e52c6b06215bb49db0702ba8c27de4eaa9b143a52b12cf00ce4399c22a2a`

合并脚本源码见 `_tools/merge_game.py` 与 `_tools/合并游戏分卷.cmd`。

## 开源范围

- ✅ 仓库：`*.py` / `*.cmd` / `*.md` / 小配置 / 资源表 / 协议定义
- ✅ Release：完整游戏本体（分卷）
- ❌ 二进制运行时（`_portable/`）、`saves/`、临时日志不入库

## License

MIT. See [LICENSE](LICENSE).
