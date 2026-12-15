# 修复配方

## 配方 A：清除 needs_relogin 误标（网络错误导致的"需重新登录"）

背景：旧版构建把刷新接口的 `code=-1`（HTTP 层失败）误判为 token 失效，永久标记账号。token 实际是否有效看 JWT `exp`（python 解 payload 的 `exp` 字段，毫秒级注意 /1000）。

判定：`needs_relogin_reason` 含 `code=-1` / `error sending request` → 误标；含 `invalid_grant`/`revoked` → 真失效，跳过本配方。

步骤（顺序不可乱）：

1. 全量备份：`cp -r ~/.buddy-switch <工作区>/wb-backup-<日期>/`
2. 停止 app：优雅关闭可能只是最小化到托盘（v0.1.x 行为），最终需 `taskkill //F //PID <pid>`。babysitter 会自动 seal（vault.log 出现 `sealed:` 且明文消失）。
3. 解封：`python "%LOCALAPPDATA%\wbs-vault\wbs-vault.py" unseal`
4. 清标：JSON 里逐账号 `pop('needs_relogin')` + `pop('needs_relogin_reason')`，写回（`ensure_ascii=False`）。**只删这两个字段，其余字段一律不动。**
5. 重启：`pythonw.exe wbs-vault.py ensure`（babysitter 接管，退出时自动 seal）。
6. 验证：app Responding=True；accounts.json 账号数不变、误标 0；vault.log 无异常。

## 配方 B：升级 / 迁移到新版本

新版（NextAgentX BuddySwitch）与旧版（changexbc workbuddy-switch）是**两个项目**：安装目录不同、数据目录不同（`~/.buddy-switch` vs `~/.wb-switch`）、上游明确不做回落。升级 = 装新目录 + 手工迁移数据 + 改三件套指向。

1. 静态兼容检查：新版 `config.rs::store_dir()` 确认数据目录；release notes 确认 auth 落点变更（如 `~/.workbuddy/auth`）。
2. 停旧链：旧 app + `wbs-daemon.py` + babysitter 各自 `taskkill //F //PID`（先查 `Get-CimInstance Win32_Process` 按命令行找 PID，**不要** `taskkill /IM pythonw.exe`——会误杀其他项目的 pythonw）。
3. 安装：NSIS 静默 `/S`（Git Bash 下写 `//S`）。装到 `%LOCALAPPDATA%\<productName>\`。
4. 迁移数据（从旧库明文或备份）：`accounts.json`（清误标后写入）+ `workbuddy_exe.json` + 各 `*_config.json`；**缓存类**（`official_usage_cache.json`、`travel_cache.json`、`credit_usage_snapshots.json`）不迁，让它自建。
5. 改三件套三个常量（见 vault-suite.md 表格）。
6. 循环实测（兼容性金标准）：
   - ensure 启动 → app Responding=True，账号数正确；
   - 杀 app → supervisor 自动 seal（明文消失、blob 出现）；
   - 再 ensure → unseal → app 起来，数据完整（账号数/误标 0/token 字段齐全）。
7. 重启 daemon，确认 `daemon.log` 出现 `logon pass done`、`watchdog.log` 出现 `ok: N healthy instance(s)`。

## 配方 C：切了但没生效 / 切换报"正在运行"

- 切换要求目标客户端（WorkBuddy/WorkBuddyAI）先完全退出：客户端退出时会用内存里的旧登录态覆盖认证文件。勾选"重启"让 switch 全流程代办，或手动退出后再切。
- refresh token 已过期的账号（`refreshExpiresAt` < now）切过去必然显示未登录——先在客户端重新登录该账号再采集。
- 认证文件备份在切换时自动生成（`auth_file::backup_auth_file_for`），出问题可回滚。

## 配方 D：紧急回滚到旧版

1. 停新链（app/daemon/babysitter）。
2. 旧版三件套指向仍可还原：把三个常量改回 `~/.wb-switch` + `%LOCALAPPDATA%\workbuddy-switch\wb-switch-rust.exe`。
3. 旧库 `~/.wb-switch/` 保持封存状态未动，`ensure` 即可拉起旧版。

## 配方 E：守护链被杀 / 裸启动恢复

症状：app 在跑但 `wbs-vault.py status` 显示无 babysitter（`launcher.pid` 指向死进程）；`daemon.log` 超过 15 分钟无新巡检；vault.log 无 seal 记录但 app pid 变过。

步骤：
1. `Get-CimInstance Win32_Process` 核实 pythonw（wbs-vault/wbs-daemon 命令行）确实不在。
2. 杀掉裸奔 app（`taskkill //F //PID`）→ `python wbs-vault.py seal` 确认封存。
3. `pythonw.exe wbs-vault.py ensure`（babysitter 接管 + 拉起 app）→ `pythonw.exe wbs-daemon.py`（常驻巡检）。
4. 验证：daemon.log `logon pass done`、watchdog.log `ok: N healthy`、账号库 5 账号 0 误标。
5. 若发现"空明文"（raw 启动毒化）：watchdog case 3 已加自愈护栏（seal rc=5 时自动 `unseal --force` 回滚真数据）；也可手动 `python wbs-vault.py unseal --force`。
