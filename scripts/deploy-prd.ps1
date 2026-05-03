#Requires -Version 5.1
<#
.SYNOPSIS
    Deploy do ambiente de Producao.
.PARAMETER PlanOnly
    Executa apenas terraform plan sem aplicar (RECOMENDADO antes de aplicar em prd).
.PARAMETER Destroy
    Destroi todos os recursos do ambiente prd (REQUER CONFIRMACAO DUPLA).
.EXAMPLE
    .\scripts\deploy-prd.ps1 -PlanOnly   # sempre revise antes de aplicar em prd
    .\scripts\deploy-prd.ps1
#>
param(
    [switch]$PlanOnly,
    [switch]$Destroy
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Env     = 'prd'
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

Write-Step "Ambiente: PRODUCAO (prd)"
Write-Warn "Qualquer alteracao afeta usuarios reais."

# ── Seleciona ou cria o workspace ────────────────────────────────────────────
Write-Step "Selecionando workspace '$Env'..."
if ((Invoke-Terraform 'workspace', 'select', $Env) -ne 0) {
    Write-Ok "Workspace '$Env' nao existe. Criando..."
    if ((Invoke-Terraform 'workspace', 'new', $Env) -ne 0) { Write-Error "Falha ao criar workspace."; exit 1 }
}
Write-Ok "Workspace '$Env' ativo."

# ── Destroy (dupla confirmacao em prd) ───────────────────────────────────────
if ($Destroy) {
    Write-Warn "ATENCAO: Voce esta prestes a DESTRUIR PRODUCAO."
    Write-Warn "Isso apagara tabelas DynamoDB, Lambda e API Gateway de producao."
    $c1 = Read-Host "Confirme digitando 'DESTRUIR'"
    if ($c1 -ne 'DESTRUIR') { Write-Host "Cancelado." -ForegroundColor Red; exit 0 }
    $c2 = Read-Host "Confirme novamente digitando o ambiente ($Env)"
    if ($c2 -ne $Env) { Write-Host "Cancelado." -ForegroundColor Red; exit 0 }
    terraform destroy -var-file="$VarFile"
    exit $LASTEXITCODE
}

# ── Init ─────────────────────────────────────────────────────────────────────
Write-Step "Inicializando Terraform..."
terraform init -upgrade
if ($LASTEXITCODE -ne 0) { Write-Error "Falha no terraform init."; exit 1 }

# ── Plan ─────────────────────────────────────────────────────────────────────
Write-Step "Executando plan..."
terraform plan -var-file="$VarFile" -out="prd.tfplan"
if ($LASTEXITCODE -ne 0) { Write-Error "Falha no terraform plan."; exit 1 }

if ($PlanOnly) { exit 0 }

# ── Confirmacao antes de aplicar em prd ──────────────────────────────────────
Write-Host ""
Write-Warn "Revise o plan acima antes de continuar."
$confirm = Read-Host "Aplicar em PRODUCAO? Digite 'sim' para confirmar"
if ($confirm -ne 'sim') { Write-Host "Deploy cancelado." -ForegroundColor Yellow; exit 0 }

# ── Apply ─────────────────────────────────────────────────────────────────────
Write-Step "Aplicando infraestrutura em PRODUCAO..."
terraform apply -var-file="$VarFile" "-replace=null_resource.build_package"
if ($LASTEXITCODE -ne 0) { Write-Error "Falha no terraform apply."; exit 1 }
Remove-Item "prd.tfplan" -ErrorAction SilentlyContinue

# ── Outputs ──────────────────────────────────────────────────────────────────
Write-Step "Deploy de PRODUCAO concluido!"
Write-Host ""
terraform output
