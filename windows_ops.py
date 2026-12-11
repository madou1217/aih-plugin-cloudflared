"""User-scoped, hash-verified Cloudflare Tunnel runtime for Windows."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import urllib.request


def binary(directory):
    candidate = directory / "bin" / "cloudflared.exe"
    return str(candidate) if candidate.is_file() else ""


def install(directory):
    # GitHub's official release asset supplies the SHA256 digest. Do not execute
    # an unverified download or require an administrator for a portable binary.
    req = urllib.request.Request("https://api.github.com/repos/cloudflare/cloudflared/releases/latest",
                                 headers={"User-Agent": "AIH-network-cloudflared"})
    with urllib.request.urlopen(req, timeout=30) as response:
        release = json.load(response)
    asset = next((item for item in release.get("assets", [])
                  if item.get("name") == "cloudflared-windows-amd64.exe"), None)
    if not asset or not str(asset.get("digest", "")).startswith("sha256:"):
        raise ValueError("官方发布缺少 SHA256 校验信息")
    url = asset["browser_download_url"]
    if not url.startswith("https://github.com/cloudflare/cloudflared/releases/download/"):
        raise ValueError("官方发布地址无效")
    target = directory / "bin" / "cloudflared.exe"
    target.parent.mkdir(parents=True, exist_ok=True)
    pending = target.with_suffix(".download")
    try:
        digest = hashlib.sha256()
        total = 0
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "AIH-network-cloudflared"}), timeout=120) as response, pending.open("wb") as output:
            while True:
                block = response.read(256 * 1024)
                if not block:
                    break
                total += len(block)
                if total > 128 * 1024 * 1024:
                    raise ValueError("官方发布超过大小限制")
                digest.update(block)
                output.write(block)
        if total != asset.get("size") or digest.hexdigest() != asset["digest"].split(":", 1)[1]:
            raise ValueError("cloudflared 官方发布 SHA256 校验失败")
        os.replace(pending, target)
        return {"ok": True, "changed": True, "message": "cloudflared 已从官方发布安装并校验 SHA256"}
    finally:
        pending.unlink(missing_ok=True)


def running(pid, expected):
    # Pass values through a private environment, never build PowerShell code
    # from a path or request. Only the plugin's exact executable is accepted.
    script = "$p=Get-CimInstance Win32_Process -Filter ('ProcessId='+$env:AIH_CF_PID) -ErrorAction SilentlyContinue; if($p -and $p.ExecutablePath -eq $env:AIH_CF_EXE){Write-Output yes}"
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                            capture_output=True, text=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW,
                            env={**os.environ, "AIH_CF_PID": str(pid), "AIH_CF_EXE": expected})
    return result.returncode == 0 and result.stdout.strip() == "yes"


def stop(pid):
    subprocess.run(["taskkill.exe", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=10,
                   creationflags=subprocess.CREATE_NO_WINDOW)
