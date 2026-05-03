#Requires -Version 5.1
<#
.SYNOPSIS
    Limpa todas as tabelas do ambiente HML.
.PARAMETER SemConfirmacao
    Executa sem pedir confirmacao.
.EXAMPLE
    .\scripts\reset-hml-demo.ps1
    .\scripts\reset-hml-demo.ps1 -SemConfirmacao
#>
param([switch]$SemConfirmacao)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

Write-Host "`n==> Reset HML" -ForegroundColor Cyan
Write-Host "    AVISO: Todos os dados do ambiente HML serao apagados." -ForegroundColor Yellow

if (-not $SemConfirmacao) {
    $confirm = Read-Host "`n    Confirmar? (s/N)"
    if ($confirm -notmatch '^[sS]$') { Write-Host "    Cancelado." -ForegroundColor Red; exit 0 }
}

python scripts/reset-hml-demo.py

if ($LASTEXITCODE -ne 0) {
    Write-Host "`n    Falha. Verifique as credenciais AWS e se o ambiente HML foi deployado." -ForegroundColor Red
    exit 1
}
