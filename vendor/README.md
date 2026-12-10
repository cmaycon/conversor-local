# vendor/

Programas embutidos para o modo portátil. O conteúdo desta pasta **não vai
para o Git** (é grande demais); só este arquivo é versionado.

## LibreOffice Portable (motor padrão para gerar PDF)

1. Baixe o **LibreOffice Portable** em <https://portableapps.com/apps/office/libreoffice_portable>.
2. Rode o instalador e escolha como destino esta pasta, de modo que fique assim:

```
vendor/
└── LibreOfficePortable/
    └── App/libreoffice/program/soffice.exe
```

O programa também encontra `vendor/libreoffice/program/soffice.exe` e uma
instalação normal do LibreOffice em `C:\Program Files\LibreOffice`.

## Próximas etapas

- `vendor/fonts/` — fontes com métricas compatíveis (Carlito, Caladea) para
  documentos que usam Calibri/Cambria em máquinas sem essas fontes.
- `vendor/models/` — modelos de IA locais (etapa 2).
