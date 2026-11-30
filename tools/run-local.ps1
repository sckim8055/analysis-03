# analysis-03 로컬 실행 (Windows PowerShell). 저장소 루트에서:  .\tools\run-local.ps1
# - 저장소 루트의 .env 파일에서 설정을 읽는다 (.env 는 커밋되지 않는다).
# - 분석 워커를 새 창으로 띄우고, 이 창에서 서버를 실행한다. 서버가 출력하는 주소를 브라우저로 연다.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$envFile = Join-Path $root ".env"
if (-not (Test-Path $envFile)) {
    Write-Host ".env 파일이 없습니다. docs\setup-windows.md 의 2번을 따라 만드세요." -ForegroundColor Red
    exit 2
}
Get-Content $envFile -Encoding UTF8 | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#")) {
        $i = $line.IndexOf("=")
        if ($i -gt 0) {
            $name = $line.Substring(0, $i).Trim()
            $value = $line.Substring($i + 1).Trim()
            [Environment]::SetEnvironmentVariable($name, $value, "Process")
        }
    }
}
if (-not $env:ANALYSIS03_DSN) {
    Write-Host ".env 에 ANALYSIS03_DSN 이 없습니다." -ForegroundColor Red
    exit 2
}
if (-not (Test-Path (Join-Path $root "web\dist\index.html"))) {
    Write-Host "화면 빌드(web\dist)가 없습니다. docs\setup-windows.md 의 3번(화면 빌드)을 먼저 실행하세요." -ForegroundColor Yellow
}

# 워커 (분석을 실제로 계산하는 별도 프로세스). 환경 변수는 이 창에서 물려받는다.
Start-Process powershell -ArgumentList "-NoExit", "-Command", "uv run python -m server.worker" -WorkingDirectory $root

# 서버 (127.0.0.1 전용). 출력되는 http://127.0.0.1:8765/#launch=... 주소(일회용, 5분)를 그대로 브라우저에 붙여 넣는다.
uv run python -m server
