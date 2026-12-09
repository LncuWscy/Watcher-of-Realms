# WOR 单机离线端

基于 Watcher of Realms 1.6.39.829.1 的本地离线服务端、启动链与配套工具。
本仓库含**源码、脚本与文档**；完整游戏本体（17.67GB）在 [Releases](https://github.com/LncuWscy/wor-offline/releases) 下载。

## 快速开始

1. 从网盘下载完整资源包，解压到本仓库同级目录（D:/Yx/WOR）。
2. 右键 `首次安装_离线.cmd` → 以管理员身份运行（写入 hosts、加防火墙规则、启动服务端）。
3. 之后双击 `一键启动.cmd` 即可。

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
