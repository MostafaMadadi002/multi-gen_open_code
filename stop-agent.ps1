#Requires -Version 5.1
<#
.SYNOPSIS
  Stop OpenCode (:4096), agent-data MCP (:8876), and free-proxy (:8877) started for this stack.
#>
$ErrorActionPreference = "Continue"
$AgentData = Join-Path $env:USERPROFILE "agent-data"
$LogDir = Join-Path $AgentData "logs"

function Stop-ByPidFile([string]$Name, [string]$PidFile) {
  if (Test-Path $PidFile) {
    $raw = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    $id = 0
    if ([int]::TryParse("$raw", [ref]$id) -and $id -gt 0) {
      $proc = Get-Process -Id $id -ErrorAction SilentlyContinue
      if ($proc) {
        Write-Host "[..] stopping $Name pid=$id ($($proc.ProcessName))"
        Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
      } else {
        Write-Host "[ok] $Name pid file stale (no process $id)"
      }
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
  }
}

Stop-ByPidFile "OpenCode" (Join-Path $LogDir "opencode.pid")
Stop-ByPidFile "MCP" (Join-Path $LogDir "mcp.pid")
Stop-ByPidFile "proxy" (Join-Path $LogDir "proxy.pid")

# Fallback: free known ports if still held by our stack processes
function Stop-Listeners([int]$Port, [string]$Hint) {
  $conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
  foreach ($c in $conns) {
    $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
    if (-not $p) { continue }
    $n = $p.ProcessName
    if ($n -match "opencode|python|uvicorn" -or $Hint -eq "force") {
      Write-Host "[..] kill port $Port pid=$($p.Id) ($n)"
      Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    }
  }
}

Stop-Listeners 4097 "opencode"
Stop-Listeners 4096 "opencode"
Stop-Listeners 8876 "mcp"
Stop-Listeners 8877 "proxy"
Stop-Listeners 8765 "mcp"
Stop-Listeners 8787 "proxy"

Start-Sleep -Seconds 1
Write-Host ""
Write-Host "Stop done. Re-start with: .\start-agent.ps1"
