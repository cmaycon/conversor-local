# vendor/

Programas embutidos para o modo portátil. O conteúdo desta pasta **não vai
para o Git** (é grande demais); só este arquivo é versionado.

## LibreOffice (motor padrão para gerar PDF)

Rode, na pasta do projeto:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_libreoffice.ps1
```

O script baixa o instalador oficial da The Document Foundation, confere o
SHA-256 e a assinatura digital e **extrai** os arquivos em `vendor\libreoffice`
sem instalar nada no Windows. As fontes do pacote (incluindo Carlito e Caladea,
com as mesmas medidas de Calibri e Cambria) ficam dentro dessa pasta.

```
vendor/
└── libreoffice/
    └── program/soffice.exe
```

O programa também encontra o LibreOffice Portable do PortableApps.com em
`vendor\LibreOfficePortable` e uma instalação normal em `C:\Program Files\LibreOffice`.

## IA local (Assistente)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_ia.ps1
```

Baixa o llama.cpp oficial (só CPU) e o modelo Qwen3.5-4B, confere o SHA-256 de
cada um e deixa assim:

```
vendor/
├── llama/llama-server.exe
└── models/Qwen3.5-4B-Q4_K_M.gguf
```

Para trocar de modelo, basta pôr outro arquivo `.gguf` em `vendor/models/` (o
programa usa o maior que encontrar).

## OCR (PDFs escaneados)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_ocr.ps1
```

O Tesseract já vem dentro do PyMuPDF; o script baixa só os idiomas português e
inglês (`tessdata_best`, versão fixa, SHA-256 conferido) para `vendor/tessdata/`.
