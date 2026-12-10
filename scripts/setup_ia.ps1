# Baixa o motor de IA local (llama.cpp, versão só CPU) e o modelo de linguagem
# para dentro de vendor\. Depois disso o Assistente funciona sem internet.
#
# Uso (na pasta do projeto):
#   powershell -ExecutionPolicy Bypass -File scripts\setup_ia.ps1
#
# Os arquivos vêm das fontes oficiais (GitHub do ggml-org e Hugging Face do
# ggml-org) e o SHA-256 de cada um é conferido antes de usar.

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # o Invoke-WebRequest fica muito mais rápido

$Root = Split-Path -Parent $PSScriptRoot
$Vendor = Join-Path $Root "vendor"
$Downloads = Join-Path $Vendor "_downloads"

$Llama = @{
    Name   = "llama-b13145-bin-win-cpu-x64.zip"
    Url    = "https://github.com/ggml-org/llama.cpp/releases/download/b13145/llama-b13145-bin-win-cpu-x64.zip"
    Sha256 = "133c17df7c92dca90e69a66f986448286f0fe83f79df602e4fef8f91f4bbb5e8"
}
$Model = @{
    Name   = "Qwen3.5-4B-Q4_K_M.gguf"
    Url    = "https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf"
    Sha256 = "217002fa8008ef4fc6d548353a3aebef055a96e6ff8e0e2c0953ef8254a89c14"
}

function Get-Verified($item, $dest) {
    if (Test-Path $dest) {
        $hash = (Get-FileHash $dest -Algorithm SHA256).Hash.ToLower()
        if ($hash -eq $item.Sha256) { Write-Host "Já baixado: $($item.Name)"; return }
        Remove-Item $dest -Force
    }
    Write-Host "Baixando $($item.Name)…"
    $part = "$dest.part"
    Invoke-WebRequest -Uri $item.Url -OutFile $part -UseBasicParsing
    $hash = (Get-FileHash $part -Algorithm SHA256).Hash.ToLower()
    if ($hash -ne $item.Sha256) {
        Remove-Item $part -Force
        throw "SHA-256 diferente do esperado em $($item.Name). O download foi descartado."
    }
    Move-Item $part $dest -Force
    Write-Host "  SHA-256 conferido."
}

New-Item -ItemType Directory -Force $Downloads | Out-Null

# Motor: extrai numa pasta nova e só então troca a antiga
$zip = Join-Path $Downloads $Llama.Name
Get-Verified $Llama $zip
$llamaDir = Join-Path $Vendor "llama"
$tmp = Join-Path $Vendor "_llama_novo"
if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
Expand-Archive $zip -DestinationPath $tmp
$server = Get-ChildItem $tmp -Recurse -Filter "llama-server.exe" | Select-Object -First 1
if (-not $server) { throw "llama-server.exe não encontrado no pacote." }
if (Test-Path $llamaDir) { Remove-Item $llamaDir -Recurse -Force }
Move-Item $server.Directory.FullName $llamaDir
if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
Write-Host "Motor instalado em vendor\llama"

# Modelo
$models = Join-Path $Vendor "models"
New-Item -ItemType Directory -Force $models | Out-Null
Get-Verified $Model (Join-Path $models $Model.Name)
Write-Host "Modelo instalado em vendor\models"

Remove-Item $Downloads -Recurse -Force
Write-Host "Pronto."
