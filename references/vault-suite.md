# wbs-vault 封存三件套机制

> 2026-12-15 起三件套已原位改写指向 BuddySwitch（`~/.buddy-switch` + `buddy-switch-rust.exe`）。

## 组件分工

- **wbs-vault.py**（DPAPI 信封 + 单实例 + 启动器）
  - `seal [--force]`：明文 → DPAPI 加密 `accounts.vault`（魔数 `WBSVAULT1` + entropy `wb-switch-vault-v1`），自校验后**删除明文**。
  - `unseal [--force]`：密文 → 明文；**仅当明文 mtime < vault mtime 时才覆盖**（明文更新则跳过，日志 `plaintext already present and not older than vault - skip`）。
  - `ensure`：登录入口/桌面快捷方式。互斥锁防双开；已有健康实例则激活窗口；卡死实例 15s 确认后杀掉重启；启动后作为 babysitter `proc.wait()`，app 退出即 seal。
  - `status`：进程健康 + 明文/密文在场状态。
  - 竞态守卫：babysitter pid 文件（`launcher.pid`）+ 命名互斥锁；seal 有"数据量缩水"守卫（明文账号数 < 密文账号数时拒绝，防空库覆盖真库）。
- **wbs-watchdog.py**（自愈）
  - `heal`：卡死两击确认（WEDGED_STRIKES=2）才杀；孤儿明文（无进程且 >2min）视为崩溃残留 → seal + 重启；30min 内最多 3 次自动重启（防 crash loop）。
  - **绝不**因为"app 没运行"就拉起（用户主动关闭 ≠ 故障）；只有 `--autostart`（登录首检）才拉起。
- **wbs-daemon.py**（常驻调度）
  - 登录时 `heal --autostart` 一次，之后每 15 分钟 `heal`。互斥锁 `Local\wbs-vault-daemon-1` 防多开。pid 写在 `~/.buddy-switch/daemon.pid`。

## 硬编码常量（升级/换目录时改这里）

| 文件 | 常量 | 当前值 |
|---|---|---|
| wbs-vault.py | STORE | `~/.buddy-switch` |
| wbs-vault.py | APP | `%LOCALAPPDATA%\BuddySwitch\buddy-switch-rust.exe` |
| wbs-vault.py | IMG | `buddy-switch-rust.exe`（tasklist 过滤用） |
| wbs-vault.py | ENTROPY | `wb-switch-vault-v1`（改了会导致旧 vault 无法解密） |
| wbs-watchdog.py | STORE | `~/.buddy-switch` |
| wbs-daemon.py | STORE | `~/.buddy-switch` |

已知补丁：`_spawn_and_watch` 中 unseal 失败但明文在场时放行启动（首次迁移库没有 vault 的合法场景，2026-12-15 加入）。

## 与上游的关系

- 上游 NextAgentX 仓库**不知道**本包装器的存在：`~/.buddy-switch/accounts.json` 对 app 只是普通 JSON。
- 上游 `at_rest.rs` 解密的是 WorkBuddy 客户端 5.6+ 的字段级加密信封（`$wbEncrypted`），与本包装器无关。信封账号**不能刷新/反代**，只能切换（密文原样写回客户端自行解密）；新版已对此自愈并落 `credentials_encrypted` 标记。

## 启动入口策略（2026-12-15 补）

- `launch.cmd` 的 `APP` 常量也要随升级改（当前指向 `%LOCALAPPDATA%\BuddySwitch\buddy-switch-rust.exe`）。
- **安装程序会创建直连裸 exe 的 `BuddySwitch.lnk`**（桌面 + 开始菜单），绕过封存器。裸启动在"已封存且明文不在场"时会生成空账号库，退出后空明文比 vault 新，会永久压住真数据。已删除这两个 .lnk（备份于工作区 lnk-backup-20261215），桌面用「BuddySwitch 启动器.cmd」→ launch.cmd 替代。每次升级安装后必须重查 .lnk。
- 新版 app 有 `tauri-plugin-single-instance`，裸双击在 app 已运行时无害（仅激活窗口）。

## 已知脆弱点

- babysitter/daemon 进程会被外部静默杀死（2026-12-15 08:58~09:24 实测发生过一次，无日志、原因未明）。恢复配方见 repair-recipes.md 配方 E。
