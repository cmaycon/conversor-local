# Baixa os idiomas do OCR (Tesseract) para vendor\tessdata.
# O mecanismo de OCR já vem dentro do PyMuPDF; faltam só estes arquivos.
#
# Uso (na pasta do projeto):
#   powershell -ExecutionPolicy Bypass -File scripts\setup_ocr.ps1
#
# Fonte: repositório oficial tesseract-ocr/tessdata_best (Apache 2.0), numa
# versão fixa, com o SHA-256 de cada arquivo conferido.

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$Root = Split-Path -Parent $PSScriptRoot
$Dest = Join-Path $Root "vendor\tessdata"
$Commit = "e12c65a915945e4c28e237a9b52bc4a8f39a0cec"
$Files = @(
    @{ Name = "por.traineddata"; Sha256 = "711de9dbb8052067bd42f16b9119967f30bada80d57e2ef24f65d09f531adb04" },
    @{ Name = "eng.traineddata"; Sha256 = "8280aed0782fe27257a68ea10fe7ef324ca0f8d85bd2fd145d1c2b560bcb66ba" }
)

New-Item -ItemType Directory -Force $Dest | Out-Null
foreach ($f in $Files) {
    $target = Join-Path $Dest $f.Name
    if ((Test-Path $target) -and ((Get-FileHash $target -Algorithm SHA256).Hash.ToLower() -eq $f.Sha256)) {
        Write-Host "Já baixado: $($f.Name)"
        continue
    }
    $url = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/$Commit/$($f.Name)"
    Write-Host "Baixando $($f.Name)…"
    $part = "$target.part"
    Invoke-WebRequest -Uri $url -OutFile $part -UseBasicParsing
    if ((Get-FileHash $part -Algorithm SHA256).Hash.ToLower() -ne $f.Sha256) {
        Remove-Item $part -Force
        throw "SHA-256 diferente do esperado em $($f.Name). O download foi descartado."
    }
    Move-Item $part $target -Force
    Write-Host "  SHA-256 conferido."
}
Write-Host "Idiomas do OCR instalados em vendor\tessdata"
