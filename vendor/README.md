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

## Próximas etapas

- `vendor/models/`: modelos de IA locais (etapa 2).
