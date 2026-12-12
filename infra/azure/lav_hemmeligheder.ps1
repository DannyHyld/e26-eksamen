<#
Laver hemmelighederne til Azure i filen .env.azure i repo-mappen, hvis den ikke findes.
Kør den én gang fra repo-mappen:
    .\infra\azure\lav_hemmeligheder.ps1

Værdierne vises ikke. Filen står i .gitignore og må aldrig committes. Kopiér værdierne til din
adgangskodemanager. Searcher-nøglen skal bruges i Lovable-interfacet.
#>

$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$fil = Join-Path $repo ".env.azure"
if (Test-Path $fil) {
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
$linjer = @(
    "MYSQL_ADMIN_ADGANGSKODE=$(New-Hemmelighed 24)-K7q",
    "API_NOEGLE_SEARCHER=$(New-Hemmelighed 32)",
    "API_NOEGLE_BI_LAESER=$(New-Hemmelighed 32)"
)
Set-Content -Path $fil -Value $linjer -Encoding ascii
Write-Host "Hemmelighederne er gemt i $fil. Kopiér dem til din adgangskodemanager."
