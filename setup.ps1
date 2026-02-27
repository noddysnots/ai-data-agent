# Data Agent - Setup script (PowerShell)
# Run from the data_agent folder: .\setup.ps1

$ErrorActionPreference = "Stop"

Write-Host "=== Data Agent Setup ===" -ForegroundColor Cyan

# Step 1: Find Python
$python = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $python = "py"
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $python = "python"
}
if (-not $python) {
    Write-Host "Python not found. Install Python 3.10+ from https://www.python.org/downloads/ and add it to PATH." -ForegroundColor Red
    exit 1
}
Write-Host "Using: $python" -ForegroundColor Green
& $python --version

# Step 2: Create venv if missing
if (-not (Test-Path ".venv")) {
    Write-Host "`nCreating virtual environment (.venv)..." -ForegroundColor Cyan
    & $python -m venv .venv
    Write-Host "Done." -ForegroundColor Green
} else {
    Write-Host "`nVirtual environment .venv already exists." -ForegroundColor Green
}

# Step 3: Activate and install
Write-Host "`nInstalling dependencies (this may take a few minutes)..." -ForegroundColor Cyan
& .\.venv\Scripts\Activate.ps1
& .\.venv\Scripts\python.exe -m pip install --upgrade pip -q
& .\.venv\Scripts\pip.exe install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host "Install failed." -ForegroundColor Red
    exit 1
}
Write-Host "Dependencies installed." -ForegroundColor Green

# Step 4: Verify
Write-Host "`nVerifying..." -ForegroundColor Cyan
& .\.venv\Scripts\python.exe -c "import dask, duckdb, langchain_community, streamlit; print('OK')"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Verification failed." -ForegroundColor Red
    exit 1
}
Write-Host "Verification passed." -ForegroundColor Green

Write-Host "`n=== Setup complete ===" -ForegroundColor Cyan
Write-Host "Activate the environment: .\.venv\Scripts\Activate.ps1" -ForegroundColor Yellow
Write-Host "Then run: python main.py ingest data/raw/sample.csv" -ForegroundColor Yellow
Write-Host "Optional: copy .env.example .env and add OPENAI_API_KEY for natural language queries." -ForegroundColor Yellow
