#Requires -Version 5.1
<#
.SYNOPSIS
    Limpa todas as tabelas do ambiente DEV.
.PARAMETER SemConfirmacao
    Executa sem pedir confirmacao.
.EXAMPLE
    .\scripts\reset-dev.ps1
    .\scripts\reset-dev.ps1 -SemConfirmacao
#>
param([switch]$SemConfirmacao)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

Write-Host "`n==> Reset DEV" -ForegroundColor Cyan
Write-Host "    AVISO: Todos os dados do ambiente DEV serao apagados." -ForegroundColor Yellow

if (-not $SemConfirmacao) {
    $confirm = Read-Host "`n    Confirmar? (s/N)"
    if ($confirm -notmatch '^[sS]$') { Write-Host "    Cancelado." -ForegroundColor Red; exit 0 }
}

python scripts/reset-dev.py

if ($LASTEXITCODE -ne 0) {
    Write-Host "`n    Falha. Verifique as credenciais AWS e se o ambiente DEV foi deployado." -ForegroundColor Red
    exit 1
}
