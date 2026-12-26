# -*- coding: utf-8 -*-
"""
wb-switch-doctor / 技能包发布模块（sync_skill.py 的对偶：一个拉、一个推）

用途：把本地技能包（按 sync_manifest.json 的文件清单）发布到 GitHub 仓库，
     使 sync_skill.py 的启动自动同步有源可拉。首次运行自动建仓，之后增量推送。

发布模型（与 sync_skill.py 一致的"manifest 驱动 + 干净 worktree"风格）：
  1. 读 sync_manifest.json 的 repo/branch/files；
  2. 取 token：优先环境变量 GITHUB_TOKEN，否则向 git 凭据管理器索要
     （token 只在进程内流转，不落盘、不打印）；
  3. 仓库不存在 → POST /user/repos 自动创建（默认 public：私有仓 raw 拉取需带 token，
     会让 sync_skill.py 复杂化；可通过 manifest 的 "private": true 关闭公开）；
  4. 把清单内文件复制到临时 worktree → git init/commit → push（强制快进）。
     临时 worktree 保证技能目录不被 .git 污染，backups/ 等运行产物永不入库。

接口定义：
  load_manifest() -> dict            读并校验 manifest
  get_token() -> str|None            env GITHUB_TOKEN 优先，退 git credential fill
  api(method, path, token, body) -> (status, dict)  GitHub REST 封装
  repo_exists(token, repo) -> bool   GET /repos/{repo}
  create_repo(token, repo, desc, private) -> dict   POST /user/repos（422=已存在视为成功）
  publish(manifest, token) -> exit_code  核心：worktree 组装 + git 推送

调用方式：
  python scripts/publish_skill.py            # 首次建仓+推送；此后增量更新
  python scripts/publish_skill.py --check    # 只校验环境与仓库状态，不推送

退出码：0=发布成功或已最新；2=配置错误；3=凭据缺失；4=推送失败（详见日志）。
日志：~/.buddy-switch/sync.log（与 sync_skill.py 共用，便于对账拉/推时间线）
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
MANIFEST = SKILL_DIR / "sync_manifest.json"
LOG = Path.home() / ".buddy-switch" / "sync.log"
API = "https://api.github.com"


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    print(line)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load_manifest():
    if not MANIFEST.exists():
        raise FileNotFoundError(f"manifest 缺失: {MANIFEST}")
    cfg = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for key in ("repo", "branch", "files"):
        if not cfg.get(key):
            raise ValueError(f"manifest 缺少必填字段: {key}")
    return cfg


def get_token():
    """凭据来源顺序：环境变量 GITHUB_TOKEN → git 凭据管理器（github.com 条目）。"""
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        return tok
    try:
        out = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\n\n",
            capture_output=True, text=True, timeout=15,
        ).stdout
        for line in out.splitlines():
            if line.startswith("password="):
                return line.split("=", 1)[1]
    except Exception as e:
        log(f"WARN: git credential fill 失败: {e}")
    return None


def api(method, path, token, body=None):
    req = urllib.request.Request(
        API + path, method=method,
        data=json.dumps(body).encode() if body else None,
        headers={
            "User-Agent": "wb-switch-doctor-publish",
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r) if r.status != 204 else {}
    except urllib.error.HTTPError as e:
        raw = e.read() or b""
        try:
            return e.code, json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return e.code, {}


def repo_exists(token, repo):
    code, _ = api("GET", f"/repos/{repo}", token)
    return code == 200


def create_repo(token, repo, desc, private=False):
    name = repo.split("/", 1)[1]
    code, data = api("POST", "/user/repos", token,
                     {"name": name, "description": desc, "private": private,
                      "auto_init": False})
    if code == 201:
        log(f"REPO: {repo} 就绪 (http 201)")
        return True
    if code == 422:
        msg = json.dumps(data, ensure_ascii=False).lower()
        if "already exists" in msg or "name already taken" in msg:
            log(f"REPO: {repo} 就绪 (http 422, 已存在)")
            return True
    log(f"ERROR: 建仓失败 http {code}: {json.dumps(data, ensure_ascii=False)[:200]}")
    return False


def run_git(args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True,
                          text=True, timeout=120)


def publish(cfg, token):
    repo, branch = cfg["repo"], cfg["branch"]
    files = cfg["files"]
    if not repo_exists(token, repo):
        if not create_repo(token, repo, cfg.get("description", "wb-switch-doctor skill package"),
                           cfg.get("private", False)):
            return 3
    with tempfile.TemporaryDirectory(prefix="wbsd-publish-") as tmp:
        wt = Path(tmp) / "worktree"
        url = f"https://github.com/{repo}.git"
        # 基于远端 HEAD 增量提交，避免每次新建孤立历史导致只能强推
        r = run_git(["clone", "--depth=1", "--branch", branch, url, str(wt)], str(tmp))
        if r.returncode == 0 and wt.exists():
            # 清掉远端旧文件，只保留 manifest 声明的当前文件集合
            for item in wt.iterdir():
                if item.name == ".git":
                    continue
                if item.is_dir():
                    shutil.rmtree(item)
                else:
                    item.unlink()
        else:
            wt.mkdir()
            for args in (["init", "-b", branch], ["remote", "add", "origin", url]):
                rr = run_git(args, str(wt))
                if rr.returncode != 0:
                    log(f"ERROR: git {' '.join(args[:2])} 失败: {(rr.stderr or '').strip()[:200]}")
                    return 4
        missing = []
        for f in files:
            src = SKILL_DIR / f
            if not src.exists():
                missing.append(f)
                continue
            dst = wt / f
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        if missing:
            log(f"WARN: 本地缺失，跳过: {','.join(missing)}")
        for args in (
            ["add", "-A"],
            ["-c", "user.name=wb-switch-doctor", "-c", "user.email=noreply@github.com",
             "commit", "-m", "publish: " + time.strftime("%Y-%m-%d %H:%M"), "--allow-empty"],
            ["push", "-u", "origin", branch],
        ):
            r = run_git(args, str(wt))
            if r.returncode != 0:
                log(f"ERROR: git {' '.join(args[:2])} 失败: {(r.stderr or '').strip()[:200]}")
                if args[0] == "push":
                    log("HINT: 远程存在本地没有的提交，请先在仓库侧核对并合并，禁止自动强推覆盖历史")
                return 4
    log(f"OK: 已发布 {len(files)} 个文件 -> github.com/{repo}@{branch}")
    return 0


def main():
    check_only = "--check" in sys.argv
    try:
        cfg = load_manifest()
    except Exception as e:
        log(f"ERROR: {e}")
        return 2
    token = get_token()
    if not token:
        log("ERROR: 未找到 GitHub 凭据（设置 GITHUB_TOKEN 或在凭据管理器保存 github.com 条目）")
        return 3
    if repo_exists(token, cfg["repo"]):
        log(f"INFO: 仓库 github.com/{cfg['repo']} 已存在")
    else:
        log(f"INFO: 仓库 github.com/{cfg['repo']} 不存在，推送时将自动创建")
    if check_only:
        return 0
    return publish(cfg, token)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log(f"ERROR: publish_skill {type(e).__name__}: {e}")
        sys.exit(4)
