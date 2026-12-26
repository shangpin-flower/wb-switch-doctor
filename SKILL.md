---
name: wb-switch-doctor
version: 2.1.0
description: BuddySwitch / workbuddy-switch（CodeBuddy·Trae·Qoder 多账号切换器）本机诊断与修复。当用户反馈账号无法切换、提示"需重新登录"、账号红标、应用无法启动、切了但没生效、token 刷新失败，或要求升级/迁移账号库时使用。触发词：wb-switch、BuddySwitch、账号切换、多账号、needs_relogin、切换失效、账号库、vault。
---

# BuddySwitch（workbuddy-switch）本机诊断与修复

本机（Windows，用户 超哥）的 BuddySwitch 部署形态：**Tauri 应用 + 自研 DPAPI 凭据封存包装器**。所有修复必须理解这一双层结构，直接改文件会破坏封装约定。

## 本机架构速查

| 组件 | 路径 | 说明 |
|---|---|---|
| 应用本体 | `%LOCALAPPDATA%\BuddySwitch\buddy-switch-rust.exe` | v2026.12.14+（NextAgentX/qoder-trae-workbuddy-switch） |
| 旧版（回滚用，勿删） | `%LOCALAPPDATA%\workbuddy-switch\wb-switch-rust.exe` | 2026-10-13 构建，已退役 |
| 新数据目录 | `~/.buddy-switch/` | accounts.json + accounts.vault |
| 旧数据目录（回滚点） | `~/.wb-switch/` | 保持封存状态，不要清理 |
| 封存三件套 | `%LOCALAPPDATA%\wbs-vault\{wbs-vault.py, wbs-watchdog.py, wbs-daemon.py}` | 已改写指向新版 |
| 自启 | HKCU/HKLM Run → `pythonw.exe wbs-daemon.py` | 15 分钟 heal 循环 |

核心机制（改任何东西前必读 `references/vault-suite.md`）：
- 明文 `accounts.json` 仅在 app 运行期间存在；app 退出后 supervisor 自动 DPAPI 封存为 `accounts.vault` 并**删除明文**。
- `unseal` 只在"明文比密文旧"时覆盖明文 → **改明文必须在 app 停止 + 重新封存之后**，否则会被密文回滚。
- 数据目录是新版/旧版唯一隔离点：新版恒用 `~/.buddy-switch`、刻意不回落 `~/.wb-switch`（两边是不同项目，同名文件互不通用）。

## 诊断流程

1. **看进程**：`tasklist | grep -i "buddy-switch"`。无进程 → 看 `~/.buddy-switch/{daemon.log, vault.log, watchdog.log}` 判断是启动失败还是用户主动关闭（watchdog 不会复活被主动关闭的 app，这是设计）。
2. **看账号状态**（app 运行时明文在场；不在场时先 `python wbs-vault.py unseal`，事后 `seal` 还原）：
   - 逐账号检查 `needs_relogin` / `needs_relogin_reason` 与 token 的 JWT `exp`。
   - **关键判据**：`needs_relogin_reason` 含 `code=-1` 或 `error sending request` = 网络层失败被误标，token 本身有效 → 清标即可，不需要重新登录。
   - reason 含 `invalid_grant` / `revoked` / 401 = 真失效 → 必须重新登录采集。
3. **验证刷新接口连通**：`curl -o /dev/null -w "%{http_code}" https://www.codebuddy.cn/v2/plugin/auth/token/refresh`（GET 404 = 接口通；连接失败 = 代理/网络问题）。本机走 `127.0.0.1:55759` 本地代理，代理抖动是历史事故源。

## 常用修复

- **清误标**（见 `references/repair-recipes.md` 配方 A）：停止 app → seal → unseal → 删除 `needs_relogin`/`needs_relogin_reason` → ensure 重启。
- **升级/迁移**（配方 B）：新版装独立目录，数据需手工迁移；三件套只需改 `STORE`/`APP`/`IMG` 三个常量。
- **应用无法启动**：先 `python wbs-vault.py status`；"unseal failed rc=1 且明文在场"是已修复的历史缺口（明文在场允许启动）；卡死实例由 watchdog 两击确认后自动杀重启。

## 铁律

1. 改 `accounts.json` 前**必须全量备份**到工作区目录，并保持"退出 → seal → unseal → 改 → ensure"顺序。
2. 涉及 token 的文件不外发、不在回复中展示完整凭据。
3. 旧版目录与旧 vault 是回滚点，未经用户确认不删除、不卸载。
4. 所有结论优先用源码印证：上游 `crates/buddy-switch-core/src/modules/{refresh,switch,account,config}.rs`。

## 启动自动同步（每次调用本技能先执行）

**Step 0（必做）**：`python scripts/sync_skill.py` —— 从 GitHub（`sync_manifest.json` 指定仓库，当前 `shangpin-flower/wb-switch-doctor`）拉取技能包最新文件，有差异则备份本地后覆盖；网络失败自动重试 3 次（指数退避），最终失败只记日志不阻断诊断（降级用本地版）。日志见 `~/.buddy-switch/sync.log`，退出码 0=OK、3=同步失败需在任务结束时补查、2=配置错误。

**Step 0.5（诊断类任务顺带）**：`python scripts/check_and_sync.py` —— 对比本机 app 与上游最新 release，exit=10 表示新版安装包已下载，按配方 B 升级。

bug 修复全流程见 `references/bugfix-workflow.md`。

## 每日版本同步（scripts/check_and_sync.py）

- 用途：每天对比本机 `BuddySwitch/buddy-switch-rust.exe` 内嵌版本与上游 `NextAgentX/qoder-trae-workbuddy-switch` 最新 release。
- 退出码：0=已是最新；10=发现新版且安装包已下载到 `~/.buddy-switch/downloads`（按 repair-recipes.md 升级配方执行升级）；2=本机版本无法判定；3=上游版本无法解析或发现新版但无 Windows 资产；1=网络/其他错误。
- 日志：`~/.buddy-switch/sync.log`。
- 版本号兼容上游两种格式：2026 及以前 `<YYYY>.<M>.<DHHMM>`，2027 起 `<YYYY>.<M><DD>.<HHMM>`（统一解析为数值元组比较）。
- 升级时务必同步检查：三件套常量（wbs-vault.py/watchdog/daemon 的 STORE/APP/IMG）、launch.cmd 的 APP 指向、安装程序新建的裸 exe 快捷方式（.lnk）。

## v2.1.0 维护要点（2026-12-26）

- **故障分类**：`code=-1` / `error sending request` 属网络层失败，不写入 `needs_relogin`；仅 `invalid_grant` / `revoked` / 401 为真失效。
- **封存安全**：密文自校验前移（失败保留原密文与明文）；`unseal` 不再生成 `.aside` 明文副本；`seal` 清理历史 `.aside`；`wait_healthy` 不再被其他 pid 误判；babysitter 存活时不重复 spawn。
- **发布安全**：`publish_skill.py` 基于远端 HEAD 增量提交，快进推送，禁止 `--force`；`sync_skill.py` 区分 404 与网络故障，断网返回 3 并快速熔断。
- **性能**：进程枚举改用 Toolhelp32Snapshot，健康轮询按需读内存，exe 版本扫描改流式分块；`status`/`check` 输出口径不变。
- **验证口径**：隔离复现 12/12、回归 37/37、端到端（含登录/断线重连）24/24；测试只在隔离目录使用合成数据，绝不触碰真实账号库与登录页面。
