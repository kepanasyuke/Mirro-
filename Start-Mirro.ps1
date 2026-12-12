# Start-Mirro.ps1 — запуск Mirro в фоне, без блокировки окна.
# Использование: powershell -ExecutionPolicy Bypass -File .\Start-Mirro.ps1 [-NoBrowser]
param([switch]$NoBrowser)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogDir = Join-Path $Root "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

function Resolve-Python {
    # PATH может указывать на заглушку WindowsApps, поэтому проверяем,
    # что найденный python реально запускается.
    $candidates = @()
    if ($env:MIRRO_PYTHON) { $candidates += $env:MIRRO_PYTHON }
    $candidates += (Join-Path $env:LOCALAPPDATA "Python\pythoncore-3.14-64\python.exe")
    $candidates += (Join-Path $env:LOCALAPPDATA "Python\bin\python.exe")
    $candidates += @("C:\Python314\python.exe", "C:\Python313\python.exe",
                     "C:\Python312\python.exe", "C:\Python311\python.exe")
    $onPath = (Get-Command python -ErrorAction SilentlyContinue).Source
    if ($onPath) { $candidates += $onPath }
    foreach ($c in $candidates) {
        if (-not $c) { continue }
        if (-not (Test-Path $c)) { continue }
        & $c -c "import sys" 2>$null
        if ($LASTEXITCODE -eq 0) { return $c }
    }
    return $null
}

$Py = Resolve-Python
if (-not $Py) {
    Write-Host "[!] Python не найден. Задай MIRRO_PYTHON с полным путём к python.exe." -ForegroundColor Red
    exit 1
}
Write-Host "[OK] Python: $Py" -ForegroundColor Green

# zstandard нужен только для датасетов; ставим при отсутствии
& $Py -c "import zstandard" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[!] Устанавливаю zstandard..."
    & $Py -m pip install zstandard --quiet
}

# Освобождаем порт 3443
$conn = Get-NetTCPConnection -LocalPort 3443 -State Listen -ErrorAction SilentlyContinue
if ($conn) {
    $oldPid = ($conn | Select-Object -First 1).OwningProcess
    Stop-Process -Id $oldPid -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3
    Write-Host "[OK] Остановлен старый сервер (PID $oldPid)"
}
Write-Host "[OK] Порт 3443 свободен"

# Запуск в фоне: вывод в логи, скрипт не ждёт завершения сервера
$out = Join-Path $LogDir "mirro_out.log"
$err = Join-Path $LogDir "mirro_err.log"
$p = Start-Process -FilePath $Py `
    -ArgumentList @("-u", "`"$Root\core\mirro_core.py`"") `
    -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput $out -RedirectStandardError $err
Write-Host "[OK] Mirro запущена (PID $($p.Id)), жду /health до 5 минут..."

$ready = $false
for ($i = 0; $i -lt 100; $i++) {
    Start-Sleep -Seconds 3
    try {
        $r = Invoke-WebRequest "http://127.0.0.1:3443/health" -UseBasicParsing -TimeoutSec 5
        if ($r.StatusCode -eq 200) { $ready = $true; break }
    } catch {}
}

if (-not $ready) {
    Write-Host "[!] Сервер не ответил за 5 минут. Последние строки ${err}:" -ForegroundColor Red
    if (Test-Path $err) { Get-Content $err -Tail 10 }
    exit 1
}

Write-Host "[OK] Сервер готов: http://127.0.0.1:3443" -ForegroundColor Green
if (-not $NoBrowser) { Start-Process "http://127.0.0.1:3443" }
exit 0
