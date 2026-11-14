param([switch]$Stop, [switch]$Restart)
$ErrorActionPreference = "Continue"
$root = "C:\Users\HP G8\AppData\Local\Temp\opencode\pgsql-bin"
$bin  = "$root\bin"
$data = "C:\Users\HP G8\AppData\Local\Temp\opencode\pgt3\data"
$env:PATH = "$bin;C:\Windows\system32;C:\Windows"

function Stop-Pg {
  $pidFile = "$data\postmaster.pid"
  if (Test-Path $pidFile) {
    $pm = [int](Get-Content $pidFile -TotalCount 1)
    if (Get-Process -Id $pm -ErrorAction SilentlyContinue) {
      & "$bin\pg_ctl.exe" -D $data -m immediate stop 2>&1 | Out-Null
      Start-Sleep -Seconds 3
    }
    if (Test-Path $pidFile) { Remove-Item $pidFile -Force }
  }
}

if ($Stop) { Stop-Pg; Write-Output "stopped"; return }

Stop-Pg

if ($Restart -or -not (Test-Path "$data\PG_VERSION")) {
  if (Test-Path $data) { Remove-Item -Recurse -Force $data }
  & "$bin\initdb.exe" -D $data -U oristoria -A trust --encoding=UTF8 --locale=C 2>&1 | Select-Object -Last 3
  Add-Content "$data\postgresql.conf" "`nport = 5433`nlisten_addresses = '127.0.0.1'"
  Add-Content "$data\pg_hba.conf" "host    all             all             127.0.0.1/32            trust"
}

$a = "-D `"$data`" -l `"C:\Users\HP G8\AppData\Local\Temp\opencode\pgt3\pg.log`" -w start"
Start-Process -FilePath "$bin\pg_ctl.exe" -ArgumentList $a -WindowStyle Hidden -Wait
Start-Sleep -Seconds 3
& "$bin\pg_ctl.exe" -D $data status 2>&1
