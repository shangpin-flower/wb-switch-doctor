# -*- coding: utf-8 -*-
"""
wb-switch-doctor / GitHub 版本同步检测脚本
用途：每天对比本机已装 BuddySwitch 版本与上游最新 release；
     发现有新版时下载安装包到下载目录并退出码 10（提示需要升级），
     无新版退出码 0；本机版本无法判定退出码 2。
本脚本只做检测与下载，不直接安装/杀进程——升级操作按技能
references/repair-recipes.md 的升级配方由 agent 执行。

版本号兼容上游两种格式（见 upstream #284）：
  2026 及以前: <YYYY>.<M>.<DHHMM>     例 2026.12.251734、2026.9.91456
  2027 起    : <YYYY>.<M><DD>.<HHMM>  例 2027.101.930、2027.1201.1643
统一解析为 (year, month, day, hhmm) 元组做数值比较，避免字典序误判。
"""
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

REPO = "NextAgentX/qoder-trae-workbuddy-switch"
EXE = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "BuddySwitch" / "buddy-switch-rust.exe"
DOWNLOAD_DIR = Path(os.environ.get("WBS_DOWNLOAD_DIR", Path.home() / ".buddy-switch" / "downloads"))
LOG = Path.home() / ".buddy-switch" / "sync.log"
VER_RE = re.compile(rb"20\d{2}\.\d{1,4}\.\d{1,6}")


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    print(line)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def parse_version(v):
    """把两种格式统一解析为可比较的 (year, month, day, hhmm)，失败返回 None。"""
    s = str(v).strip().lstrip("vV")
    m = re.fullmatch(r"(\d{4})\.(\d{1,2})\.(\d{5,6})", s)
    if m:
        year, month, tail = int(m[1]), int(m[2]), m[3]
        if year >= 2027 or not (1 <= month <= 12):
            return None
        day, hhmm = int(tail[:-4]), int(tail[-4:])
        if 1 <= day <= 31 and hhmm <= 2359 and hhmm % 100 < 60:
            return (year, month, day, hhmm)
    m = re.fullmatch(r"(\d{4})\.(\d{3,4})\.(\d{1,4})", s)
    if m:
        year, mdd, hhmm = int(m[1]), int(m[2]), int(m[3])
        if year < 2027 or hhmm > 2359 or hhmm % 100 >= 60:
            return None
        month, day = divmod(mdd, 100)
        if 1 <= month <= 12 and 1 <= day <= 31 and mdd == month * 100 + day:
            return (year, month, day, hhmm)
    return None


def local_version():
    """流式分块扫描 exe（带重叠窗口），避免整文件读入内存。"""
    if not EXE.exists():
        return None
    chunk_size, overlap = 1 << 20, 64
    best = None
    tail = b""
    with open(EXE, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            data = tail + chunk
            for m in VER_RE.finditer(data):
                text = m.group().decode("ascii", "ignore")
                ver = parse_version(text)
                if ver and (best is None or ver > best[0]):
                    best = (ver, text)
            tail = data[-overlap:]
    return best[1] if best else None


def latest_release():
    url = f"https://api.github.com/repos/{REPO}/releases/latest"
    req = urllib.request.Request(url, headers={"User-Agent": "wb-switch-doctor"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def download(url, dest):
    """下载到 .part 后原子替换，中断不留残缺安装包。"""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "wb-switch-doctor"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r, open(part, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, dest)
    except Exception:
        part.unlink(missing_ok=True)
        raise


def main():
    lv_text = local_version()
    lv = parse_version(lv_text) if lv_text else None
    if not lv:
        log("ERROR: 无法从本机 exe 提取版本号，需人工检查")
        return 2
    rel = latest_release()
    tag = rel.get("tag_name", "")
    uv = parse_version(tag)
    if not uv:
        log(f"ERROR: 无法解析上游版本号 {tag}")
        return 3
    log(f"本机版本={lv_text} 上游最新={tag}")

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
    dest = DOWNLOAD_DIR / f"BuddySwitch-setup-{tag.lstrip('vV')}.exe"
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
