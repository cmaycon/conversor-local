<#
.SYNOPSIS
    Baixa o LibreOffice oficial e extrai uma cópia portátil em vendor\libreoffice.

.DESCRIPTION
    Usa o instalador MSI da The Document Foundation em modo "instalação
    administrativa" (msiexec /a): só extrai os arquivos, não instala nada no
    Windows. Confere o SHA-256 publicado pela TDF e a assinatura digital.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\setup_libreoffice.ps1
    powershell -ExecutionPolicy Bypass -File scripts\setup_libreoffice.ps1 -Version 26.2.7
#>
param(
    [string]$Version = "26.2.7"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$vendor = Join-Path $root "vendor"
$dest = Join-Path $vendor "libreoffice"
$work = Join-Path $env:TEMP "conversor-libreoffice-$Version"
$file = "LibreOffice_${Version}_Win_x86-64.msi"
$url = "https://download.documentfoundation.org/libreoffice/stable/$Version/win/x86_64/$file"

if (Test-Path (Join-Path $dest "program\soffice.exe")) {
    Write-Host "O LibreOffice já está em $dest"
    exit 0
}

New-Item -ItemType Directory -Force $work | Out-Null
$msi = Join-Path $work $file

Write-Host "Baixando $file (~370 MB)..."
curl.exe -L --fail -o $msi $url

Write-Host "Conferindo o SHA-256..."
$mirrorlist = (Invoke-WebRequest -UseBasicParsing "$url.mirrorlist").Content
$expected = [regex]::Match($mirrorlist, "[0-9a-f]{64}").Value
$actual = (Get-FileHash $msi -Algorithm SHA256).Hash.ToLower()
if (-not $expected -or $expected -ne $actual) {
    throw "Checksum não confere (esperado '$expected', obtido '$actual')."
}

$signature = Get-AuthenticodeSignature $msi
if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notmatch "The Document Foundation") {
    throw "Assinatura digital inválida: $($signature.Status)"
}

Write-Host "Extraindo (sem instalar)..."
$extract = Join-Path $work "extract"
$proc = Start-Process msiexec.exe -ArgumentList "/a `"$msi`" /qn TARGETDIR=`"$extract`"" -Wait -PassThru
if ($proc.ExitCode -ne 0) { throw "msiexec terminou com código $($proc.ExitCode)" }

# Fontes do pacote (inclui Carlito/Caladea, compatíveis com Calibri/Cambria)
# vão para a pasta de fontes do próprio LibreOffice, e as DLLs do runtime do
# Visual C++ ficam ao lado do programa: funciona em máquinas sem nada instalado.
$fonts = Join-Path $extract "share\fonts\truetype"
New-Item -ItemType Directory -Force $fonts | Out-Null
Move-Item (Join-Path $extract "Fonts\*") $fonts -Force
Copy-Item (Join-Path $extract "System64\*.dll") (Join-Path $extract "program") -Force
foreach ($extra in "Fonts", "System", "System64", "help", $file) {
    $path = Join-Path $extract $extra
    if (Test-Path $path) { Remove-Item -Recurse -Force $path }
}

New-Item -ItemType Directory -Force $vendor | Out-Null
Move-Item $extract $dest
Remove-Item -Recurse -Force $work
Write-Host "Pronto: $dest"
