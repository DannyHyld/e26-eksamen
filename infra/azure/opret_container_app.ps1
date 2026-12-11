<#
Opretter eller opdaterer e26-eksamen i Azure Container Apps i Germany West Central.

Kør fra repo-mappen i Windows PowerShell, efter at du har logget ind med az login:

    .\infra\azure\opret_container_app.ps1 -CommitHash <commit-hash>

Commit-hashen er tagget på imaget i GHCR. Scriptet kan køres igen: findes app'en, skifter den
bare til det nye image. Et rollback er derfor at køre scriptet med hashen fra et tidligere commit.

Før første kørsel skal pakken i GHCR være offentlig, så Azure kan hente imaget uden adgangskode.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$CommitHash
)

$ResourceGroup = "rg-e26-eksamen"
# Resource group'en blev oprettet i Denmark East og kan ikke flyttes. Den rummer kun metadata.
$ResourceGroupLocation = "denmarkeast"
# Container Apps findes ikke i Denmark East. Germany West Central er tilladt af skolens
# Azure-politik og ligger i EU, så data om konsulenterne bliver i EU.
$Location = "germanywestcentral"
$Miljoe = "cae-e26-eksamen"
$App = "ca-e26-eksamen"
$Image = "ghcr.io/dannyhyld/e26-eksamen:$CommitHash"

# az er en .cmd-fil i Windows PowerShell, så en fejl i az stopper ikke scriptet af sig selv.
# Funktionen stopper ved første fejl, så en halv opsætning ikke bliver liggende uden at man ser det.
function Invoke-Az {
    & az @args
    if ($LASTEXITCODE -ne 0) {
        throw "az fejlede: az $($args -join ' ')"
    }
}

Write-Host "Abonnement, der bruges:"
Invoke-Az account show --query name --output tsv

Write-Host "1/4 Registrerer de Azure-tjenester, abonnementet skal bruge"
Invoke-Az provider register --namespace Microsoft.App --wait
Invoke-Az provider register --namespace Microsoft.OperationalInsights --wait

Write-Host "2/4 Resource group $ResourceGroup i $ResourceGroupLocation"
Invoke-Az group create --name $ResourceGroup --location $ResourceGroupLocation --output none

Write-Host "3/4 Container Apps-miljø $Miljoe i $Location"
# show fejler, hvis miljøet ikke findes. Fejlteksten skjules, og kun exit-koden bruges.
az containerapp env show --name $Miljoe --resource-group $ResourceGroup --output none 2>$null
if ($LASTEXITCODE -ne 0) {
    # Kun forbrugsplanen. Dedikerede profiler har et fast timegebyr, som ville bruge
    # studiekreditten op før eksamen. Loggene sendes til Log Analytics, så de kan søges i.
    Invoke-Az containerapp env create --name $Miljoe --resource-group $ResourceGroup `
        --location $Location --enable-workload-profiles false `
        --logs-destination log-analytics --output none
}

Write-Host "4/4 Container app $App med $Image"
az containerapp show --name $App --resource-group $ResourceGroup --output none 2>$null
if ($LASTEXITCODE -eq 0) {
    Invoke-Az containerapp update --name $App --resource-group $ResourceGroup `
        --image $Image --output none
}
else {
    # Nul instanser, når ingen bruger den, så den næsten ikke koster noget. Første kald
    # efter en pause tager derfor nogle sekunder, mens en instans starter.
    Invoke-Az containerapp create --name $App --resource-group $ResourceGroup `
        --environment $Miljoe --image $Image --target-port 8000 --ingress external `
        --min-replicas 0 --max-replicas 1 --cpu 0.25 --memory 0.5Gi --output none
}

$adresse = az containerapp show --name $App --resource-group $ResourceGroup `
    --query properties.configuration.ingress.fqdn --output tsv
Write-Host "Færdig. Tjek appen med:"
Write-Host "    Invoke-RestMethod https://$adresse/health"
