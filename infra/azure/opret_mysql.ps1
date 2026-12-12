<#
Opretter MySQL-databasen til e26-eksamen i Azure Database for MySQL (Flexible Server).
Kør fra repo-mappen i Windows PowerShell, efter at du har logget ind med az login:
    $env:MYSQL_ADMIN_ADGANGSKODE = "<lang tilfældig adgangskode>"
    .\infra\azure\opret_mysql.ps1 -MinIp <din offentlige IP-adresse>

Burstable B1ms er den mindste størrelse. Den koster af studiekreditten, så længe den kører, også
når ingen bruger den. Stop den efter eksamen med:
    az mysql flexible-server stop --name mysql-e26-eksamen --resource-group rg-e26-eksamen
Scriptet kan køres igen. Findes serveren, springes oprettelsen over.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$MinIp,
    # Kan 8.4 ikke vælges i regionen, så brug 8.0.21.
    [string]$Version = "8.4",
    # Studieabonnementets politik tillader kun Belgium Central, Denmark East, Germany West Central,
    # Norway East og Switzerland North. Af dem har kun Denmark East og Belgium Central MySQL
    # (december 2026). Denmark East holder data i Danmark, hvor resource group'en også ligger.
    [string]$Location = "denmarkeast"
)

$ResourceGroup = "rg-e26-eksamen"
$Server = "mysql-e26-eksamen"
$Admin = "e26admin"
$Database = "eksamen"

if (-not $env:MYSQL_ADMIN_ADGANGSKODE) {
    throw "Sæt `$env:MYSQL_ADMIN_ADGANGSKODE først. Adgangskoden må aldrig stå i scriptet."
}

# az er en .cmd-fil i Windows PowerShell, så en fejl i az stopper ikke scriptet af sig selv.
# Fejlbeskeden viser kun de første ord af kommandoen, så en adgangskode aldrig havner i loggen.
function Invoke-Az {
    & az @args
    if ($LASTEXITCODE -ne 0) {
        throw "az fejlede: az $(($args | Select-Object -First 3) -join ' ')"
    }
}

Write-Host "Abonnement, der bruges:"
Invoke-Az account show --query name --output tsv

Write-Host "Registrerer MySQL-tjenesten i abonnementet (kun første gang)"
Invoke-Az provider register --namespace Microsoft.DBforMySQL --wait

Write-Host "1/3 MySQL-server $Server i $Location"
az mysql flexible-server show --name $Server --resource-group $ResourceGroup --output none 2>$null
if ($LASTEXITCODE -ne 0) {
    # --public-access 0.0.0.0 er Azures regel for "tjenester i Azure", så Container Apps kan
    # forbinde. TLS er slået til som standard, og API'et kræver det med MYSQL_SSL_CA.
    Invoke-Az mysql flexible-server create --name $Server --resource-group $ResourceGroup `
        --location $Location --tier Burstable --sku-name Standard_B1ms --storage-size 20 `
        --version $Version --admin-user $Admin --admin-password $env:MYSQL_ADMIN_ADGANGSKODE `
        --public-access 0.0.0.0 --high-availability Disabled --backup-retention 7 `
        --yes --output none
}

Write-Host "2/3 Databasen $Database og adgang fra din IP $MinIp"
Invoke-Az mysql flexible-server db create --server-name $Server --resource-group $ResourceGroup `
    --database-name $Database --charset utf8mb4 --collation utf8mb4_0900_ai_ci --output none
# Kun din egen IP, så du kan oprette skemaet og indlæse CV'erne fra din pc.
Invoke-Az mysql flexible-server firewall-rule create --name $Server --resource-group $ResourceGroup `
    --rule-name dannys-pc --start-ip-address $MinIp --end-ip-address $MinIp --output none

Write-Host "3/3 Færdig. Værtsnavnet skal bruges som MYSQL_HOST:"
Invoke-Az mysql flexible-server show --name $Server --resource-group $ResourceGroup `
    --query fullyQualifiedDomainName --output tsv
