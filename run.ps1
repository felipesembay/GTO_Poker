# Script de lançamento do GTO Solver
# Uso: .\run.ps1           (abre GUI)
#      .\run.ps1 --train 50000
#      .\run.ps1 --analyze Ah Kd

$env:PYTHONIOENCODING = "utf-8"
$venv = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
& $venv (Join-Path $PSScriptRoot "main.py") @args
