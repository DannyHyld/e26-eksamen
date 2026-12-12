<#
Giver container app'en forbindelsen til MySQL, API-nøglerne og CORS.
Kør efter opret_mysql.ps1, med værdierne sat i din PowerShell. De havner ikke i git:
    $env:MYSQL_ADMIN_ADGANGSKODE = "..."
    $env:API_NOEGLE_SEARCHER = "..."
    $env:API_NOEGLE_BI_LAESER = "..."
    .\infra\azure\saet_app_indstillinger.ps1

Hemmelighederne gemmes som secrets i Container Apps, og app'en læser dem gennem secretref.
Så står de hverken i imaget, i git eller i app'ens almindelige miljøvariabler.
#>

$ResourceGroup = "rg-e26-eksamen"
$App = "ca-e26-eksamen"
$Server = "mysql-e26-eksamen"

foreach ($navn in "MYSQL_ADMIN_ADGANGSKODE", "API_NOEGLE_SEARCHER", "API_NOEGLE_BI_LAESER") {
    if (-not (Get-Item "env:$navn" -ErrorAction SilentlyContinue)) {
        throw "Sæt `$env:$navn først."
    }
}

# az er en .cmd-fil i Windows PowerShell, så en fejl i az stopper ikke scriptet af sig selv.
# Fejlbeskeden viser kun de første ord af kommandoen, så en adgangskode aldrig havner i loggen.
function Invoke-Az {
    & az @args
    if ($LASTEXITCODE -ne 0) {
        throw "az fejlede: az $(($args | Select-Object -First 3) -join ' ')"
    }
}

$vaert = az mysql flexible-server show --name $Server --resource-group $ResourceGroup `
    --query fullyQualifiedDomainName --output tsv
if ($LASTEXITCODE -ne 0) {
    throw "Fandt ikke MySQL-serveren $Server. Kør opret_mysql.ps1 først."
}

Write-Host "1/2 Hemmeligheder i $App"
Invoke-Az containerapp secret set --name $App --resource-group $ResourceGroup --secrets `
    "mysql-adgangskode=$env:MYSQL_ADMIN_ADGANGSKODE" `
    "api-noegle-searcher=$env:API_NOEGLE_SEARCHER" `
    "api-noegle-bi-laeser=$env:API_NOEGLE_BI_LAESER" --output none

Write-Host "2/2 Miljøvariabler i $App"
# Certifikatfilen findes i python:3.14-slim, så TLS-forbindelsen kan tjekke Azures certifikat.
Invoke-Az containerapp update --name $App --resource-group $ResourceGroup --set-env-vars `
    "MYSQL_HOST=$vaert" "MYSQL_PORT=3306" "MYSQL_USER=e26admin" "MYSQL_DATABASE=eksamen" `
    "MYSQL_SSL_CA=/etc/ssl/certs/ca-certificates.crt" `
    "MYSQL_PASSWORD=secretref:mysql-adgangskode" `
    "API_NOEGLE_SEARCHER=secretref:api-noegle-searcher" `
    "API_NOEGLE_BI_LAESER=secretref:api-noegle-bi-laeser" `
    "CORS_TILLADTE_OPRINDELSER=https://*.lovable.app,https://*.lovableproject.com" `
    --output none

Write-Host "Færdig. Tjek /ready på app'ens adresse. Den svarer klar, når MySQL kan nås."
