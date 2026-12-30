param(
    [string]$ServerUrl = "",
    [string]$Python = "C:\python\.venv\Scripts\python.exe",
    [switch]$SkipFrontend
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$FrontendDir = Join-Path $RepoRoot "desktop\frontend"
$DefaultsJson = Join-Path $PSScriptRoot "desktop_defaults.json"
$DistExe = Join-Path $RepoRoot "dist\Argument\Argument.exe"
$IssFile = Join-Path $PSScriptRoot "argument.iss"

Write-Host "=== Сборка установщика «Аргумент» ===" -ForegroundColor Cyan

if (-not $SkipFrontend) {
    Write-Host "[1/5] Сборка фронтенда (npm run build)..."
    Push-Location $FrontendDir
    try {
        if (-not (Test-Path "node_modules")) {
            npm install
            if ($LASTEXITCODE -ne 0) { throw "npm install завершился с ошибкой ($LASTEXITCODE)" }
        }
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "npm run build завершился с ошибкой ($LASTEXITCODE)" }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "[1/5] Сборка фронтенда пропущена (-SkipFrontend)."
}

Write-Host "[2/5] Генерация иконки argument.ico..."
& $Python (Join-Path $PSScriptRoot "make_icon.py")
if ($LASTEXITCODE -ne 0) { throw "make_icon.py завершился с ошибкой ($LASTEXITCODE)" }

if ($ServerUrl.Trim()) {
    Write-Host "[3/5] Вшивание адреса сервера по умолчанию: $ServerUrl"
    $payload = @{ server_url = $ServerUrl.Trim().TrimEnd("/") } | ConvertTo-Json
    [System.IO.File]::WriteAllText($DefaultsJson, $payload, (New-Object System.Text.UTF8Encoding($false)))
} else {
    if (Test-Path $DefaultsJson) { Remove-Item $DefaultsJson -Force }
    Write-Host "[3/5] Адрес сервера по умолчанию: http://localhost:8000"
}

Write-Host "[4/5] Сборка Argument.exe (PyInstaller)..."
Push-Location $RepoRoot
try {
    & $Python -m PyInstaller --noconfirm --clean (Join-Path $PSScriptRoot "argument.spec")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller завершился с ошибкой ($LASTEXITCODE)" }
} finally {
    Pop-Location
}

Write-Host "[4.5/5] Проверка сборки (smoke-test)..."
$TmpData = Join-Path $env:TEMP ("argument_smoke_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force $TmpData | Out-Null
$env:MENTOR_DATA_DIR = $TmpData
try {
    $proc = Start-Process -FilePath $DistExe -ArgumentList "--smoke-test" -Wait -PassThru -NoNewWindow
    $LogFile = Join-Path $TmpData "argument.log"
    if (Test-Path $LogFile) {
        Get-Content $LogFile -Encoding UTF8 | ForEach-Object { Write-Host "  LOG: $_" }
    }
    if ($proc.ExitCode -ne 0) {
        throw "Smoke-test завершился с ошибкой (код $($proc.ExitCode))"
    }
} finally {
    Remove-Item Env:MENTOR_DATA_DIR -ErrorAction SilentlyContinue
    if (Test-Path $TmpData) { Remove-Item $TmpData -Recurse -Force -ErrorAction SilentlyContinue }
}

Write-Host "[5/5] Компиляция установщика ArgumentSetup.exe (Inno Setup)..."
$IsccCandidates = @(
    (Get-Command iscc -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -and (Test-Path $_) }

$Iscc = $IsccCandidates | Select-Object -First 1
if (-not $Iscc) {
    throw "ISCC.exe (Inno Setup 6) не найден. Установите: winget install --id JRSoftware.InnoSetup --exact"
}

& $Iscc $IssFile
if ($LASTEXITCODE -ne 0) { throw "ISCC завершился с ошибкой ($LASTEXITCODE)" }

$OutSetup = Join-Path $PSScriptRoot "output\ArgumentSetup.exe"
if (-not (Test-Path $OutSetup)) {
    throw "Ожидаемый файл установщика не найден: $OutSetup"
}
$SizeMb = [math]::Round((Get-Item $OutSetup).Length / 1MB, 1)
Write-Host ""
Write-Host "ГОТОВО: $OutSetup ($SizeMb МБ)" -ForegroundColor Green
