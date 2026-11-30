# analysis-03 로컬 실행 (Windows PowerShell 5.1 이상). 저장소 루트에서:  .\tools\run-local.ps1
# - 설정은 저장소 루트의 .env 파일 (.env.example 을 복사해 만든다; 커밋되지 않는다).
# - 분석 워커를 새 창("analysis-03 워커")으로 띄우고, 이 창("analysis-03 서버")에서 서버를 실행한다.
#   서버가 출력하는 주소를 브라우저로 연다.
# - 서버가 끝나면 (Ctrl+C 등) 워커 창도 닫으라고 알린다 (워커 창은 이 스크립트가 닫지 않는다: 계산 중인 분석이
#   있으면 워커 창에서 Ctrl+C 로 끝내야 깨끗하게 끝난다).
# - 이 파일은 UTF-8 (BOM 있음) 이다: Windows PowerShell 5.1 이 한글을 바르게 읽으려면 BOM 이 필요하다.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$Host.UI.RawUI.WindowTitle = "analysis-03 서버"

$envFile = Join-Path $root ".env"
if (-not (Test-Path $envFile)) {
    Write-Host ".env 파일이 없습니다. docs\setup-windows.md 의 2번을 따라 만드세요." -ForegroundColor Red
    exit 2
}
# .env 는 서버·워커가 직접 읽는다 (이 스크립트는 값을 읽거나 출력하지 않는다).
if (-not (Test-Path (Join-Path $root "web\dist\index.html"))) {
    Write-Host "화면 빌드(web\dist)가 없습니다. docs\setup-windows.md 의 3번(화면 빌드)을 먼저 실행하세요." -ForegroundColor Yellow
}

# 워커 (분석을 실제로 계산하는 별도 프로세스). 환경 변수는 이 창에서 물려받는다. 창 제목은 "analysis-03 워커".
$workerCommand = '$Host.UI.RawUI.WindowTitle = ''analysis-03 워커''; uv run python -m server.worker'
Start-Process powershell -ArgumentList "-NoExit", "-Command", $workerCommand -WorkingDirectory $root

# 서버 (127.0.0.1 전용). 출력되는 http://127.0.0.1:8765/#launch=... 주소(일회용, 5분)를 그대로 브라우저에 붙여 넣는다.
# 끝내려면 이 창에서 Ctrl+C ("서버를 끝냈습니다." 가 나옴).
try {
    uv run python -m server
}
finally {
    Write-Host ""
    Write-Host "서버가 끝났습니다. 'analysis-03 워커' 창에서도 Ctrl+C 를 누른 뒤 그 창을 닫으세요." -ForegroundColor Yellow
}
