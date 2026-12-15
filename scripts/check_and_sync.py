# -*- coding: utf-8 -*-
"""
wb-switch-doctor / GitHub 版本同步检测脚本
用途：每天对比本机已装 BuddySwitch 版本与上游最新 release；
     发现有新版时下载安装包到工作区并退出码 10（提示需要升级），
     无新版退出码 0；本机版本无法判定退出码 2。
本脚本只做检测与下载，不直接安装/杀进程——升级操作按技能
references/repair-recipes.md 的升级配方由 agent 执行。
"""
import json
import re
import sys
import time
import urllib.request

REPO = "NextAgentX/qoder-trae-workbuddy-switch"
EXE = r"C:/Users/超哥/AppData/Local/BuddySwitch/buddy-switch-rust.exe"
WORKSPACE = r"D:/2026-12-15-08-34-10"
LOG = r"C:/Users/超哥/.buddy-switch/sync.log"


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    print(line)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def local_version():
    data = open(EXE, "rb").read()
    m = sorted(set(x.decode() for x in re.findall(rb"2026\.\d{2}\.\d{4,8}", data)))
    return m[-1] if m else None


def latest_release():
    url = f"https://api.github.com/repos/{REPO}/releases/latest"
    req = urllib.request.Request(url, headers={"User-Agent": "wb-switch-doctor"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "wb-switch-doctor"})
    with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)


def main():
    lv = local_version()
    if not lv:
        log("ERROR: 无法从本机 exe 提取版本号，需人工检查")
        return 2
    rel = latest_release()
    tag = rel.get("tag_name", "")
    uv = tag.lstrip("v")
    log(f"本机版本={lv} 上游最新={uv} ({tag})")

    if uv <= lv:
        log("OK: 已是最新版本，无需升级")
        return 0

    # 有新版：下载 Windows 安装包
    asset = next(
        (a for a in rel.get("assets", [])
         if "windows" in a["name"].lower() and "setup" in a["name"].lower()
         and not a["name"].endswith(".sig")),
        None,
    )
    if not asset:
        log("WARN: 发现新版但未找到 Windows 安装包资产，需人工到 release 页查看")
        return 3
    dest = WORKSPACE + f"/BuddySwitch-setup-{uv}.exe"
    log(f"发现新版！下载 {asset['name']} ({asset['size']/1048576:.1f}MB) -> {dest}")
    download(asset["browser_download_url"], dest)
    log(f"下载完成，exit=10：请按 wb-switch-doctor 技能 repair-recipes.md 升级配方执行升级")
    return 10


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log(f"ERROR: {type(e).__name__}: {e}")
        sys.exit(1)
