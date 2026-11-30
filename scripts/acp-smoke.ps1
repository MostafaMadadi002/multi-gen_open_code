#Requires -Version 5.1
<#
  Minimal OpenCode ACP smoke test over stdio (no VS Code).
  Proves session/prompt reaches free-proxy on :8877.
#>
$ErrorActionPreference = "Stop"
$exe = Join-Path $env:APPDATA "npm\node_modules\opencode-ai\bin\opencode.exe"
if (-not (Test-Path $exe)) { throw "opencode.exe missing: $exe" }

try {
  $h = Invoke-WebRequest "http://127.0.0.1:8877/health" -UseBasicParsing -TimeoutSec 5
  if ($h.StatusCode -ne 200) { throw "proxy unhealthy" }
} catch {
  throw "Proxy not up on :8877 — run .\start-agent.ps1 first. $_"
}

$cwd = if (Test-Path "D:\projects\Jumakhan") { "D:\projects\Jumakhan" } else { (Get-Location).Path }
$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = $exe
$psi.Arguments = "acp"
$psi.WorkingDirectory = $cwd
$psi.UseShellExecute = $false
$psi.RedirectStandardInput = $true
$psi.RedirectStandardOutput = $true
$psi.RedirectStandardError = $true
$psi.CreateNoWindow = $true
$p = [System.Diagnostics.Process]::Start($psi)

function Send-Rpc($obj) {
  $line = ($obj | ConvertTo-Json -Compress -Depth 20)
  $p.StandardInput.WriteLine($line)
  $p.StandardInput.Flush()
}

$reader = $p.StandardOutput
$deadline = (Get-Date).AddSeconds(90)
$gotPromptOk = $false
$sessionId = $null
$buf = New-Object System.Collections.Generic.List[string]

# initialize
Send-Rpc @{
  jsonrpc = "2.0"; id = 1; method = "initialize"
  params = @{
    protocolVersion = 1
    clientInfo = @{ name = "acp-smoke"; version = "0.1" }
    clientCapabilities = @{ fs = @{ readTextFile = $true; writeTextFile = $true } }
  }
}

while ((Get-Date) -lt $deadline -and -not $p.HasExited) {
  if (-not $reader.EndOfStream) {
    $line = $reader.ReadLine()
    if (-not $line) { continue }
    $buf.Add($line)
    try { $msg = $line | ConvertFrom-Json } catch { continue }

    if ($msg.id -eq 1 -and $msg.result) {
      Send-Rpc @{ jsonrpc = "2.0"; method = "initialized"; params = @{} }
      Send-Rpc @{
        jsonrpc = "2.0"; id = 2; method = "session/new"
        params = @{
          cwd = $cwd
          mcpServers = @()
        }
      }
    }
    elseif ($msg.id -eq 2 -and $msg.result) {
      $sessionId = $msg.result.sessionId
      if (-not $sessionId) { $sessionId = $msg.result.sessionID }
      Write-Host "session=$sessionId"
      # set model knobs if supported
      Send-Rpc @{
        jsonrpc = "2.0"; id = 3; method = "session/set_config_option"
        params = @{
          sessionId = $sessionId
          configId = "model"
          value = "free-proxy/coding"
        }
      }
      Send-Rpc @{
        jsonrpc = "2.0"; id = 4; method = "session/prompt"
        params = @{
          sessionId = $sessionId
          prompt = @(
            @{ type = "text"; text = "Reply with exactly: ACP_OK" }
          )
        }
      }
    }
    elseif ($msg.id -eq 4) {
      if ($msg.error) {
        Write-Host "PROMPT_ERROR $($msg.error | ConvertTo-Json -Compress)"
        break
      }
      Write-Host "PROMPT_RESULT $($msg.result | ConvertTo-Json -Compress -Depth 6)"
      $gotPromptOk = $true
      break
    }
    elseif ($msg.method -eq "session/update" -and $msg.params) {
      $u = $msg.params.update
      if ($u -and $u.sessionUpdate -eq "agent_message_chunk" -and $u.content.text) {
        Write-Host "chunk: $($u.content.text)"
      }
    }
  } else {
    Start-Sleep -Milliseconds 50
  }
}

try { $p.StandardInput.Close() } catch {}
if (-not $p.HasExited) { $p.Kill() }
$p.WaitForExit(3000) | Out-Null

if (-not $gotPromptOk) {
  Write-Host "---- last stdout ----"
  $buf | Select-Object -Last 20 | ForEach-Object { $_ }
  throw "ACP smoke failed (no successful session/prompt result)"
}
Write-Host "ACP_SMOKE_OK"
