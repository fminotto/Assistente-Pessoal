#Requires -Version 5.1
<#
.SYNOPSIS
    Deploy do ambiente de Desenvolvimento.
.PARAMETER PlanOnly
    Executa apenas terraform plan sem aplicar.
.PARAMETER Destroy
    Destroi todos os recursos do ambiente dev.
.EXAMPLE
    .\scripts\deploy-dev.ps1
    .\scripts\deploy-dev.ps1 -PlanOnly
    .\scripts\deploy-dev.ps1 -Destroy
#>
param(
    [switch]$PlanOnly,
    [switch]$Destroy
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Env     = 'dev'
$VarFile = "envs\$Env.tfvars"

function Write-Step { param($msg) Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Write-Ok   { param($msg) Write-Host "    $msg" -ForegroundColor Green }
function Write-Warn { param($msg) Write-Host "    AVISO: $msg" -ForegroundColor Yellow }

function Invoke-Terraform {
    param([string[]]$TfArgs)
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'SilentlyContinue'
    & terraform @TfArgs 2>&1 | Out-Null
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prev
    return $code
}

Write-Step "Ambiente: $($Env.ToUpper())"

# ── Seleciona ou cria o workspace ────────────────────────────────────────────
Write-Step "Selecionando workspace '$Env'..."
if ((Invoke-Terraform 'workspace', 'select', $Env) -ne 0) {
    Write-Ok "Workspace '$Env' nao existe. Criando..."
    if ((Invoke-Terraform 'workspace', 'new', $Env) -ne 0) { Write-Error "Falha ao criar workspace."; exit 1 }
}
Write-Ok "Workspace '$Env' ativo."

# ── Destroy ──────────────────────────────────────────────────────────────────
if ($Destroy) {
    Write-Warn "Você está prestes a DESTRUIR todos os recursos de $($Env.ToUpper())."
    $confirm = Read-Host "Digite o nome do ambiente para confirmar ($Env)"
    if ($confirm -ne $Env) { Write-Host "Cancelado." -ForegroundColor Red; exit 0 }
    terraform destroy -var-file="$VarFile"
    exit $LASTEXITCODE
}

# ── Init ─────────────────────────────────────────────────────────────────────
Write-Step "Inicializando Terraform..."
terraform init -upgrade
if ($LASTEXITCODE -ne 0) { Write-Error "Falha no terraform init."; exit 1 }

# ── Plan / Apply ──────────────────────────────────────────────────────────────
if ($PlanOnly) {
    Write-Step "Executando plan..."
    terraform plan -var-file="$VarFile"
    exit $LASTEXITCODE
}

Write-Step "Aplicando infraestrutura..."
terraform apply -var-file="$VarFile" -auto-approve "-replace=null_resource.build_package"
if ($LASTEXITCODE -ne 0) { Write-Error "Falha no terraform apply."; exit 1 }

# ── Outputs ──────────────────────────────────────────────────────────────────
Write-Step "Deploy concluido!"
Write-Host ""
terraform output
