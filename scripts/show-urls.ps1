#Requires -Version 5.1
param()

Set-StrictMode -Version Latest

$envs = @('dev', 'hml', 'prd')
$results = @()

foreach ($env in $envs) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'SilentlyContinue'
    terraform workspace select $env 2>&1 | Out-Null
    $ok = $LASTEXITCODE -eq 0
    $ErrorActionPreference = $prev

    if (-not $ok) {
        $results += [PSCustomObject]@{ Ambiente = $env.ToUpper(); URL = '(workspace nao existe — execute o deploy primeiro)' }
        continue
    }

    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'SilentlyContinue'
    $url = terraform output -raw api_gateway_url 2>&1
    $ok = $LASTEXITCODE -eq 0
    $ErrorActionPreference = $prev

    if (-not $ok -or [string]::IsNullOrWhiteSpace($url)) {
        $results += [PSCustomObject]@{ Ambiente = $env.ToUpper(); URL = '(nao deployado)' }
    } else {
        $results += [PSCustomObject]@{ Ambiente = $env.ToUpper(); URL = $url }
    }
}

$prev = $ErrorActionPreference
$ErrorActionPreference = 'SilentlyContinue'
terraform workspace select prd 2>&1 | Out-Null
$ErrorActionPreference = $prev

Write-Host ''
Write-Host 'URLs de Webhook - Twilio' -ForegroundColor Cyan
Write-Host ('=' * 80) -ForegroundColor Cyan
foreach ($r in $results) {
    $color = if ($r.Ambiente -eq 'PRD') { 'Green' } elseif ($r.Ambiente -eq 'HML') { 'Cyan' } else { 'Yellow' }
    Write-Host ('  ' + $r.Ambiente.PadRight(6) + '  ' + $r.URL) -ForegroundColor $color
}
Write-Host ('=' * 80) -ForegroundColor Cyan
Write-Host ''
Write-Host 'Configure cada URL no painel do Twilio (Sandbox Settings).' -ForegroundColor Gray
Write-Host ''
