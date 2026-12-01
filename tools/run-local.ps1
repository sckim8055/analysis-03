# analysis-03 로컬 실행 (Windows PowerShell 5.1 이상). 저장소 루트에서:  .\tools\run-local.ps1
# - 설정은 저장소 루트의 .env 파일 (.env.example 을 복사해 만든다; 커밋되지 않는다).
# - 이 창("analysis-03") 하나에서 서버와 분석 워커를 함께 실행한다 (python -m server --with-worker; 두 번째 창 없음).
#   서버가 출력하는 주소를 브라우저로 연다.
# - 이 파일은 UTF-8 (BOM 있음) 이다: Windows PowerShell 5.1 이 한글을 바르게 읽으려면 BOM 이 필요하다.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$Host.UI.RawUI.WindowTitle = "analysis-03"

$envFile = Join-Path $root ".env"
if (-not (Test-Path $envFile)) {
    Write-Host ".env 파일이 없습니다. docs\setup-windows.md 의 2번을 따라 만드세요." -ForegroundColor Red
    exit 2
}
# .env 는 서버·워커가 직접 읽는다 (이 스크립트는 값을 읽거나 출력하지 않는다).
if (-not (Test-Path (Join-Path $root "web\dist\index.html"))) {
    Write-Host "화면 빌드(web\dist)가 없습니다. docs\setup-windows.md 의 3번(화면 빌드)을 먼저 실행하세요." -ForegroundColor Yellow
}

# 서버와 분석 워커를 이 창 하나에서 함께 실행한다 (F9: --with-worker — 워커는 서버의 하위 프로세스이며, 죽으면 서버가
# 다시 띄우고 서버가 끝나면 함께 끝난다). 출력되는 http://127.0.0.1:8765/#launch=... 주소(일회용, 5분)를 그대로
# 브라우저에 붙여 넣는다 (.env 에 ACCESS=local 이면 평범한 주소 http://127.0.0.1:8765/ 와 경고 한 줄).
# 끝내려면 이 창에서 Ctrl+C ("분석 워커를 끝냈습니다." 와 "서버를 끝냈습니다." 가 나옴).
# 서비스 관리 화면에서 실행하는 방법은 docs\service-manager.md.
uv run python -m server --with-worker
