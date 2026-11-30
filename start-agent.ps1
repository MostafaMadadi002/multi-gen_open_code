#Requires -Version 5.1
<#
.SYNOPSIS
  Start free-proxy (:8877), agent-data MCP (:8876), OpenCode web (:4096) if not already up.
  Note: old ports 8787/8765/8788 are blocked by Windows excluded port ranges on this PC.
#>
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Py = Join-Path $Root ".venv-agent\Scripts\python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }
$AgentData = Join-Path $env:USERPROFILE "agent-data"
$LogDir = Join-Path $AgentData "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

function Test-Url([string]$Url) {
  try {
    $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
    return ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500)
  } catch { return $false }
}

function Ensure-Service {
  param(
    [string]$Name,
    [string]$HealthUrl,
    [scriptblock]$Start,
    [string]$PidFile
  )
  if (Test-Url $HealthUrl) {
    Write-Host "[ok] $Name already running  ($HealthUrl)"
    return
  }
  Write-Host "[..] starting $Name ..."
  & $Start
  $deadline = (Get-Date).AddSeconds(45)
  while ((Get-Date) -lt $deadline) {
    if (Test-Url $HealthUrl) {
      Write-Host "[ok] $Name up  ($HealthUrl)"
      return
    }
    Start-Sleep -Milliseconds 500
  }
  Write-Host "[FAIL] $Name did not become healthy: $HealthUrl"
  exit 1
}

$env:PYTHONPATH = $Root

# Proxy :8877
Ensure-Service -Name "proxy" -HealthUrl "http://127.0.0.1:8877/health" -PidFile (Join-Path $LogDir "proxy.pid") -Start {
  $out = Join-Path $LogDir "proxy.out.log"
  $err = Join-Path $LogDir "proxy.err.log"
  $p = Start-Process -FilePath "cmd.exe" -ArgumentList "/c","set PYTHONPATH=$Root&& `"$Py`" -m agent.proxy.server" `
    -WorkingDirectory $Root -WindowStyle Hidden `
    -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
  Set-Content -Path (Join-Path $LogDir "proxy.pid") -Value $p.Id
}

# MCP SSE :8876
Ensure-Service -Name "agent-data MCP" -HealthUrl "http://127.0.0.1:8876/health" -PidFile (Join-Path $LogDir "mcp.pid") -Start {
  $out = Join-Path $LogDir "mcp.out.log"
  $err = Join-Path $LogDir "mcp.err.log"
  $p = Start-Process -FilePath "cmd.exe" -ArgumentList "/c","set PYTHONPATH=$Root&& `"$Py`" -m agent.mcp_http" `
    -WorkingDirectory $Root -WindowStyle Hidden `
    -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
  Set-Content -Path (Join-Path $LogDir "mcp.pid") -Value $p.Id
}

# OpenCode web :4096 — cwd = agent-data so web UI has a real project folder
# :4096 is often taken by Kilo Code extension on this machine — use 4097.
Ensure-Service -Name "OpenCode web" -HealthUrl "http://127.0.0.1:4097/" -PidFile (Join-Path $LogDir "opencode.pid") -Start {
  $out = Join-Path $LogDir "opencode.out.log"
  $err = Join-Path $LogDir "opencode.err.log"
  if (-not (Test-Path $AgentData)) { New-Item -ItemType Directory -Force -Path $AgentData | Out-Null }
  $ocCmd = "$env:APPDATA\npm\opencode.cmd"
  if (-not (Test-Path $ocCmd)) {
    $ocCmd = (Get-Command opencode -ErrorAction SilentlyContinue).Source
  }
  # .cmd must be launched via cmd.exe (Start-Process cannot run npm shims directly)
  $p = Start-Process -FilePath "cmd.exe" `
    -ArgumentList "/c","`"$ocCmd`" web --port 4097 --hostname 127.0.0.1" `
    -WorkingDirectory $AgentData -WindowStyle Hidden `
    -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
  Set-Content -Path (Join-Path $LogDir "opencode.pid") -Value $p.Id
}

# Deep-link URL for agent-data project (base64url of Windows path with backslashes)
$enc = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($AgentData)).TrimEnd("=").Replace("+","-").Replace("/","_")
$sessionUrl = "http://127.0.0.1:4097/$enc/session"

Write-Host ""
Write-Host "=== agent stack ready ==="
Write-Host "Proxy:     http://127.0.0.1:8877/health"
Write-Host "MCP:       http://127.0.0.1:8876/health"
Write-Host "OpenCode:  http://127.0.0.1:4097/   (4096 is Kilo on this PC)"
Write-Host "Session:   $sessionUrl"
Write-Host ""
Write-Host "Stop:      .\stop-agent.ps1"
Write-Host "Note:      If the browser page is blank, disable VPN for localhost."
