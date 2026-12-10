# Gera a versão portátil do Conversor Local, que roda sem o Python instalado.
#
#   powershell -ExecutionPolicy Bypass -File scripts\build.ps1
#
# Resultado: dist\ConversorLocal\ (pasta com "Conversor Local.exe") e
# dist\ConversorLocal-<versão>-windows.zip. Os componentes grandes (LibreOffice,
# IA, idiomas do OCR) não entram no pacote: os scripts de instalação vão junto
# e baixam tudo para dentro da pasta do programa, como na versão com Python.
# Use -ComComponentes para copiar a pasta vendor atual para dentro do pacote.

param([switch]$ComComponentes)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    throw "Ambiente .venv não encontrado. Rode iniciar.bat uma vez antes."
}

Write-Host "Instalando ferramentas de build..."
& $Python -m pip install --quiet -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar as dependências de build." }

$Version = (& $Python -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])").Trim()
$Build = Join-Path $Root "build"
$Dist = Join-Path $Root "dist"
$Name = "ConversorLocal"
$Out = Join-Path $Dist $Name
New-Item -ItemType Directory -Force $Build | Out-Null

Write-Host "Gerando o ícone..."
& $Python scripts\make_icon.py (Join-Path $Build "app.ico")
if ($LASTEXITCODE -ne 0) { throw "Falha ao gerar o ícone." }

Write-Host "Empacotando (leva alguns minutos)..."
& $Python -m PyInstaller --noconfirm --clean --windowed `
    --name "Conversor Local" `
    --icon (Join-Path $Build "app.ico") `
    --distpath $Dist --workpath (Join-Path $Build "pyinstaller") --specpath $Build `
    --add-data "$Root\conversor\ui\assets;conversor\ui\assets" `
    --collect-data docx --collect-data pptx --collect-data pdf2docx `
    --exclude-module tkinter --exclude-module pytest `
    (Join-Path $Root "scripts\entrada.py")
if ($LASTEXITCODE -ne 0) { throw "Falha no PyInstaller." }

# O PyInstaller cria a pasta com o nome do executável
if (Test-Path $Out) { Remove-Item -Recurse -Force $Out }
Rename-Item (Join-Path $Dist "Conversor Local") $Name

# Peso morto: codec de vídeo do OpenCV (o pdf2docx só usa imagens) e o
# OpenGL por software do Qt (a interface não usa OpenGL). ~60 MB.
Get-ChildItem (Join-Path $Out "_internal") -Recurse -Include "opencv_videoio_ffmpeg*.dll", "opengl32sw.dll" |
    Remove-Item -Force

# Scripts de instalação dos componentes, documentação e licença
$Scripts = Join-Path $Out "scripts"
New-Item -ItemType Directory -Force $Scripts | Out-Null
foreach ($script in "setup_libreoffice.ps1", "setup_ia.ps1", "setup_ocr.ps1") {
    Copy-Item (Join-Path $Root "scripts\$script") $Scripts
}
Copy-Item (Join-Path $Root "scripts\instalar_componentes.bat") $Out
Copy-Item README.md, LICENSE $Out
New-Item -ItemType Directory -Force (Join-Path $Out "vendor") | Out-Null
Copy-Item vendor\README.md (Join-Path $Out "vendor")

if ($ComComponentes) {
    Write-Host "Copiando os componentes já instalados (vendor)..."
    Get-ChildItem vendor -Directory | ForEach-Object {
        Copy-Item -Recurse -Force $_.FullName (Join-Path $Out "vendor")
    }
} else {
    $Zip = Join-Path $Dist "$Name-$Version-windows.zip"
    if (Test-Path $Zip) { Remove-Item -Force $Zip }
    Write-Host "Compactando..."
    Compress-Archive -Path $Out -DestinationPath $Zip
    Write-Host "Pacote: $Zip"
}
Write-Host "Pronto: $Out"
