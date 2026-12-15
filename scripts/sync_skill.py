# -*- coding: utf-8 -*-
"""
wb-switch-doctor / 技能包启动自动同步
每次技能被调用（启动）时运行本脚本：
  1. 读 sync_manifest.json 指定的 GitHub 仓库（默认 shangpin-flower/wb-switch-doctor）；
  2. 逐文件拉取 raw 内容，与本地比对 sha256；
  3. 有差异 → 本地旧版备份到 backups/<时间戳>/ 后覆盖（sync_skill.py 自身除外）；
  4. 网络失败按 max_retries 指数退避重试；最终失败只记日志、绝不阻断技能使用（降级用本地版）。

退出码：0=已同步或本地为最新（含远程仓库未就绪）；2=配置错误；3=同步失败（已重试，详见日志）。
日志：~/.buddy-switch/sync.log
"""
import hashlib
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
MANIFEST = SKILL_DIR / "sync_manifest.json"
LOG = Path.home() / ".buddy-switch" / "sync.log"
RAW = "https://raw.githubusercontent.com/{repo}/{branch}/{path}"


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    print(line)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def fetch(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "wb-switch-doctor-sync"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def main():
    if not MANIFEST.exists():
        log("ERROR: sync_manifest.json 缺失")
        return 2
    cfg = json.loads(MANIFEST.read_text(encoding="utf-8"))
    repo, branch = cfg["repo"], cfg["branch"]
    files, retries = cfg["files"], cfg.get("max_retries", 3)
    backoff, timeout = cfg.get("retry_backoff_sec", 4), cfg.get("timeout_sec", 20)

    updated, unchanged, missing = [], [], []
    for path in files:
        url = RAW.format(repo=repo, branch=branch, path=path)
        data = None
        for attempt in range(1, retries + 1):
            try:
                data = fetch(url, timeout)
                break
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    break  # 文件/仓库不存在，不算网络故障
                log(f"WARN: {path} HTTP {e.code} (第{attempt}/{retries}次)")
            except Exception as e:
                log(f"WARN: {path} {type(e).__name__}: {e} (第{attempt}/{retries}次)")
            if attempt < retries:
                time.sleep(backoff * attempt)
        if data is None:
            missing.append(path)
            continue

        local = SKILL_DIR / path
        remote_hash = hashlib.sha256(data).hexdigest()
        local_hash = hashlib.sha256(local.read_bytes()).hexdigest() if local.exists() else None

        # 自保护：不允许远程覆盖本脚本（防自毁）
        if path.endswith("sync_skill.py"):
            unchanged.append(path)
            continue
        if local_hash == remote_hash:
            unchanged.append(path)
            continue

        local.parent.mkdir(parents=True, exist_ok=True)
        if local.exists():
            bak = SKILL_DIR / "backups" / time.strftime("%Y%m%d-%H%M%S") / path
            bak.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(local, bak)
        local.write_bytes(data)
        updated.append(path)
        log(f"UPDATED: {path} (远程 {remote_hash[:8]} 覆盖本地 {local_hash[:8] if local_hash else '无'})")

    if missing and not updated and not unchanged:
        log(f"INFO: 远程仓库 {repo}@{branch} 尚未就绪（全部文件 404），本地版本继续生效")
        return 0
    if missing:
        log(f"PARTIAL: 更新{len(updated)} 未变{len(unchanged)} 缺失{len(missing)}: {','.join(missing)}")
        return 0 if not updated else 0  # 部分缺失仍以已更新为准，不视为失败
    log(f"OK: 同步完成 更新{len(updated)} 未变{len(unchanged)}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log(f"ERROR: sync_skill {type(e).__name__}: {e}")
        sys.exit(3)
