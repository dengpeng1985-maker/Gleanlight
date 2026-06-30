# ============================================================
# Knowledge Base - Environment Setup Script
# Usage: After copying the KB template to a new location, run:
#        powershell -ExecutionPolicy Bypass -File setup.ps1
#
# What it does: rebuild .venv inside the KB and install deps.
#               (data & model cache travel with the folder; no re-init needed)
# Prereqs: 1) Python 3.12 installed (adjust $PythonExe below)
#          2) Latest VC++ 2015-2022 Redistributable installed
#             (otherwise onnxruntime DLL load fails)
# ============================================================

$ErrorActionPreference = 'Stop'

# Python 3.12 interpreter path (edit if needed)
$PythonExe = 'D:\Apps\Python312\python.exe'

# KB root = parent of this scripts/ folder
$KBRoot = Split-Path -Parent $PSScriptRoot
$Venv   = Join-Path $KBRoot '.venv'
$VenvPy = Join-Path $Venv 'Scripts\python.exe'
$Req    = Join-Path $PSScriptRoot 'requirements.txt'

Write-Host "KB root: $KBRoot" -ForegroundColor Cyan

# 1) Check Python
if (-not (Test-Path $PythonExe)) {
    Write-Host "[X] Python not found: $PythonExe . Edit PythonExe at top of script." -ForegroundColor Red
    exit 1
}
& $PythonExe -V

# 2) Backup old .venv (rename, not delete — safe rollback if install fails)
if (Test-Path $Venv) {
    $Backup = "$Venv.bak"
    if (Test-Path $Backup) { Remove-Item $Backup -Recurse -Force }
    Write-Host "Backing up old .venv -> $Backup (rollback safety) ..." -ForegroundColor Yellow
    Rename-Item $Venv $Backup
}

# 3) Create venv
Write-Host "Creating .venv ..." -ForegroundColor Cyan
& $PythonExe -m venv $Venv

# 4) Install dependencies
Write-Host "Installing dependencies (requirements.txt) ..." -ForegroundColor Cyan
& $VenvPy -m pip install --upgrade pip
& $VenvPy -m pip install -r $Req

# 5) Verify onnxruntime can load
Write-Host "Verifying onnxruntime ..." -ForegroundColor Cyan
& $VenvPy -c "import onnxruntime,qdrant_client,fastembed; print('environment ready OK')"

# 6) Init storage (skips if already exists)
Write-Host "Initializing storage (skips if exists) ..." -ForegroundColor Cyan
& $VenvPy (Join-Path $PSScriptRoot 'init_sqlite.py')
& $VenvPy (Join-Path $PSScriptRoot 'init_qdrant.py')

# 7) Preload embedding models (avoids long wait on first ingest)
Write-Host "Preloading embedding models (dense + sparse) ..." -ForegroundColor Cyan
& $VenvPy -c "import sys; sys.path.insert(0, r'$PSScriptRoot'); from fastembed import TextEmbedding, SparseTextEmbedding; from kb_common import CACHE_DIR, DENSE_MODEL, SPARSE_MODEL; print('Loading dense model...'); TextEmbedding(model_name=DENSE_MODEL, cache_dir=CACHE_DIR); print('Loading sparse model...'); SparseTextEmbedding(model_name=SPARSE_MODEL, cache_dir=CACHE_DIR); print('Models ready')"

Write-Host "`n[OK] Done. Knowledge base environment is ready." -ForegroundColor Green
$RunSlice = Join-Path $PSScriptRoot 'run_slice.py'
Write-Host ("  Run end-to-end check: " + $VenvPy + " " + $RunSlice) -ForegroundColor Gray
