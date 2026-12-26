# bug 修复流程（wb-switch-doctor）

目标：发现 bug → 及时定位 → 一次性修复 → 验证 → 沉淀，保证技能包与 BuddySwitch 稳定运行。

## 1. bug 发现渠道

| 渠道 | 检查点 |
|---|---|
| 每日同步自动化 | `~/.buddy-switch/sync.log`（exit≠0）、check_and_sync 下载的安装包（待升级） |
| daemon 巡检 | `~/.buddy-switch/daemon.log` 是否 15 分钟一巡；`watchdog.log` 的 REPAIR 行 |
| 账号库体检 | accounts.json 误标数（needs_relogin>0 即异常）、token exp |
| 用户反馈 | 切换失效/红标/无法启动等，走 SKILL.md 诊断流程 |

## 2. 定位（不盲目改）

1. 复现/取证：先收集日志（vault.log / daemon.log / watchdog.log / sync.log）与进程状态，**先备份再动手**。
2. 对照源码：上游 `crates/buddy-switch-core/src/modules/{refresh,switch,account,config}.rs`（NextAgentX/qoder-trae-workbuddy-switch），本地封装器 `%LOCALAPPDATA%\wbs-vault\*.py`。
3. 判定层级：上游 app bug / 本地封装器 bug / 数据误标 / 网络环境。历史教训：网络层 `code=-1` ≠ token 失效。

## 3. 修复（一次性到位）

- 找到根因后**一次修复**，禁止"试试这个、试试那个"；连续 3 次未解决 → 停下向用户汇报已试方案。
- 涉及 accounts.json：必须走"退出 → seal → unseal → 改 → ensure"（SKILL.md 铁律 1）。
- 修改封装器三件套前先备份原文件到工作区。

## 4. 验证

- 修复后必测：`wbs-vault.py status`、账号数/误标数/token 有效性、daemon.log `logon pass done`、watchdog `ok: N healthy`。
- 涉及封存链路：完整跑一次 seal → unseal 循环。

## 4.5 隔离回归口径（v2.1.0 起）

- 任何对三件套或技能脚本的改动，必须先在隔离 STORE 用合成账号数据跑回归，禁止直接在真实 `~/.buddy-switch` 试错。
- 验证三层：① 静态 `py_compile`；② 单元回归（bug 复现 + seal→unseal→seal 闭环、版本解析、网络故障/404、push 参数）；③ 端到端（独立子进程 babysitter + 仿真客户端真实 Win32 窗口/WM_NULL 探测 + 真实 DPAPI，覆盖首次登录、崩溃残留、卡死两击、登录态分类、崩溃循环保护）。
- 排除规则：`code=-1` / `error sending request` 是网络层失败，不是凭据失效；不得据此打 `needs_relogin`。

## 5. 沉淀（防复发）

1. 新配方/新脆弱点追加到 `references/repair-recipes.md` / `vault-suite.md`。
2. 重打包 zip 并覆盖资料库条目（zip node id 见工作区日志）。
3. 若是上游 bug 且新版已修：等每日同步自动化发现新 release 后按配方 B 升级。

## 6. 升级联动

- `check_and_sync.py` exit=10 时：安装包已在工作区，按 repair-recipes.md 配方 B 升级，并复查三件套常量、launch.cmd、裸 exe .lnk。
