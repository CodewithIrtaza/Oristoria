param(
  [switch]$Stop
)
$ErrorActionPreference = "Continue"
$bin = "C:\Program Files\PostgreSQL\18\bin"
$pg  = "C:\Users\HP G8\AppData\Local\Temp\opencode\proj-pg\pgdata"

if ($Stop) {
  & "$bin\pg_ctl.exe" -D $pg -m immediate stop 2>&1 | Out-String | Write-Output
  Start-Sleep -Seconds 2
  return
}

# Kill leftovers for this cluster only (postmaster + children of the temp cluster).
$pidFile = "$pg\postmaster.pid"
if (Test-Path $pidFile) {
  $pm = [int](Get-Content $pidFile -TotalCount 1)
  $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$pm" -ErrorAction SilentlyContinue
  if ($proc) {
    Write-Output "stopping postmaster $pm"
    & "$bin\pg_ctl.exe" -D $pg -m immediate stop 2>&1 | Out-String | Write-Output
    Start-Sleep -Seconds 3
  }
  if (Test-Path $pidFile) { Remove-Item $pidFile -Force }
}

# Clean, minimal environment for the postmaster: its children inherit it.
$env:PATH = "$bin;C:\Windows\system32;C:\Windows"
Start-Process -FilePath "$bin\pg_ctl.exe" `
  -ArgumentList @("-D", $pg, "-l", "$pg\server.log", "-w", "start") `
  -WindowStyle Hidden -Wait
Start-Sleep -Seconds 2
Write-Output "--- status ---"
& "$bin\pg_ctl.exe" -D $pg status 2>&1 | Out-String | Write-Output
