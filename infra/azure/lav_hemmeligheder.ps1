<#
Laver hemmelighederne til Azure i filen .env.azure i repo-mappen, hvis den ikke findes.
Kør den én gang fra repo-mappen:
    .\infra\azure\lav_hemmeligheder.ps1
Med -FornyMysql laves kun en ny MySQL-adgangskode, fx hvis den gamle er blevet vist et sted:
    .\infra\azure\lav_hemmeligheder.ps1 -FornyMysql

Værdierne vises ikke. Filen står i .gitignore og må aldrig committes. Kopiér værdierne til din
adgangskodemanager. Searcher-nøglen skal bruges i Lovable-interfacet.
#>

param([switch]$FornyMysql)

$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$fil = Join-Path $repo ".env.azure"
if ((Test-Path $fil) -and -not $FornyMysql) {
    Write-Host "$fil findes allerede. Intet er ændret."
    exit 0
}

function New-Hemmelighed {
    param([int]$Bytes)
    $tal = New-Object byte[] $Bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($tal)
    # Kun bogstaver og tal, så værdien aldrig skal citeres i en kommando eller en forbindelse.
    return ([Convert]::ToBase64String($tal) -replace '[+/=]', '')
}

# Azure kræver tre af fire tegntyper i MySQL-adgangskoden. Endelsen sikrer det altid.
$nyMysql = "MYSQL_ADMIN_ADGANGSKODE=$(New-Hemmelighed 24)-K7q"
if ($FornyMysql) {
    if (-not (Test-Path $fil)) {
        throw "$fil findes ikke. Kør scriptet uden -FornyMysql først."
    }
    $linjer = Get-Content $fil | ForEach-Object {
        if ($_ -like "MYSQL_ADMIN_ADGANGSKODE=*") { $nyMysql } else { $_ }
    }
    Set-Content -Path $fil -Value $linjer -Encoding ascii
    Write-Host "Ny MySQL-adgangskode er gemt i $fil. Opdatér den i din adgangskodemanager."
    exit 0
}
$linjer = @(
    $nyMysql,
    "API_NOEGLE_SEARCHER=$(New-Hemmelighed 32)",
    "API_NOEGLE_BI_LAESER=$(New-Hemmelighed 32)"
)
Set-Content -Path $fil -Value $linjer -Encoding ascii
Write-Host "Hemmelighederne er gemt i $fil. Kopiér dem til din adgangskodemanager."
