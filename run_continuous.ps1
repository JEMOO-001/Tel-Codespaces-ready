$ErrorActionPreference = 'Continue'
$PSNativeCommandUseErrorActionPreference = $false
$root = 'D:\claudeCode CLI\telegram_bridge'
$python = 'C:\Python314\python.exe'
$script = Join-Path $root 'bot_bridge.py'
$logDir = Join-Path $root 'logs'
$logFile = Join-Path $logDir 'bridge.log'

if (!(Test-Path $logDir)) {
  New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}

Set-Location $root

while ($true) {
  $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
  Add-Content -Path $logFile -Value "[$stamp] Starting bot_bridge.py"

  & $python $script 1>> $logFile 2>> $logFile
  $exitCode = $LASTEXITCODE

  $stampExit = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
  Add-Content -Path $logFile -Value "[$stampExit] bot_bridge.py exited with code $exitCode. Restarting in 5 seconds."
  Start-Sleep -Seconds 5
}
