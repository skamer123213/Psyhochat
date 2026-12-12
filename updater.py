# -*- coding: utf-8 -*-
"""GitHub Releases updater for Psyhochat Studio (Windows standalone EXE)."""
from __future__ import annotations
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

OWNER = "skamer123213"
REPO = "Psyhochat"
CURRENT_VERSION = "5.10.0"
API_URL = f"https://api.github.com/repos/{OWNER}/{REPO}/releases/latest"
ASSET_NAME = "Psyhochat Studio.exe"
USER_AGENT = "PSYHOS-Studio-Updater/1.0"


def _version(value: str):
    nums = re.findall(r"\d+", str(value))
    return tuple(int(x) for x in nums[:4]) if nums else (0,)


def _request(url: str, timeout: int = 20):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read()


def check_latest():
    """Return release metadata and whether it is newer; raises on network/API errors."""
    data = json.loads(_request(API_URL).decode("utf-8"))
    tag = str(data.get("tag_name", "")).lstrip("vV")
    if not tag:
        raise ValueError("GitHub Release не содержит номера версии")
    asset = next((a for a in data.get("assets", []) if a.get("name") == ASSET_NAME), None)
    if not asset:
        raise ValueError(f"В последнем релизе нет файла {ASSET_NAME}")
    return {
        "version": tag,
        "url": asset["browser_download_url"],
        "size": int(asset.get("size", 0)),
        "notes": str(data.get("body") or "")[:4000],
        "is_newer": _version(tag) > _version(CURRENT_VERSION),
    }


def download_and_prepare(url: str):
    """Download the signed-by-HTTPS release asset and create a rollback-capable updater script."""
    if not getattr(sys, "frozen", False):
        raise RuntimeError("Автоустановка обновлений доступна в установленной EXE-версии. Для исходников скачайте новый архив.")
    target = Path(sys.executable).resolve()
    if os.name != "nt":
        raise RuntimeError("Автоустановщик поддерживает Windows.")
    tmpdir = Path(tempfile.mkdtemp(prefix="psyhos_update_"))
    new_file = tmpdir / "Psyhochat Studio.new.exe"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as response, open(new_file, "wb") as out:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
    if new_file.stat().st_size < 1_000_000:
        raise RuntimeError("Загруженный файл слишком мал; обновление отменено.")
    # Wait for this app to exit, back up current EXE, replace atomically, roll back on failure.
    ps1 = tmpdir / "apply_update.ps1"
    script = r'''param([int]$ParentPid, [string]$NewFile, [string]$Target, [string]$WorkDir)
$ErrorActionPreference = 'Stop'
try {
  Wait-Process -Id $ParentPid -ErrorAction SilentlyContinue
  Start-Sleep -Milliseconds 700
  $backup = "$Target.previous.exe"
  if (Test-Path $backup) { Remove-Item $backup -Force }
  if (Test-Path $Target) { Move-Item -LiteralPath $Target -Destination $backup -Force }
  try {
    Move-Item -LiteralPath $NewFile -Destination $Target -Force
    Start-Process -FilePath $Target
    Start-Sleep -Seconds 3
    if (Test-Path $Target) { Remove-Item $backup -Force -ErrorAction SilentlyContinue }
  } catch {
    if (Test-Path $Target) { Remove-Item $Target -Force -ErrorAction SilentlyContinue }
    if (Test-Path $backup) { Move-Item $backup $Target -Force }
    throw
  }
} catch {
  Add-Content -LiteralPath (Join-Path $WorkDir 'update_error.log') -Value $_.Exception.Message
}
'''
    ps1.write_text(script, encoding="utf-8")
    args = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(ps1), str(os.getpid()), str(new_file), str(target), str(tmpdir)]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen(args, close_fds=True, creationflags=creationflags)
    return str(target)


def check_async(callback):
    def worker():
        try:
            callback(check_latest(), None)
        except Exception as exc:
            callback(None, str(exc))
    threading.Thread(target=worker, daemon=True, name="PSYHOS-UpdateCheck").start()
