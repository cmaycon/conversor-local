# Conversor Local

Conversor de arquivos **PDF, Word (.docx) e PowerPoint (.pptx)** que roda 100%
no seu computador, no estilo do ILovePDF, mas **offline**: nenhum arquivo sai da
máquina e funciona sem internet.

| De ↓ / Para → | PDF | Word | PowerPoint |
|---|:---:|:---:|:---:|
| **PDF** | — | ✅ | ✅ |
| **Word** | ✅ | — | ✅ (Visual / Estrutural) |
| **PowerPoint** | ✅ | ✅ (Visual / Estrutural) | — |

## Como usar

1. Na primeira vez, coloque o LibreOffice dentro da pasta do programa:

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\setup_libreoffice.ps1
   ```

2. Dê dois cliques em **`iniciar.bat`**. Na primeira vez ele cria o ambiente
   Python e instala as dependências.
3. Escolha a ferramenta (ou arraste o arquivo direto para a janela), adicione os
   arquivos e clique em **Converter**.

Requisitos: Windows 10/11 e Python 3.11 ou mais novo.

### Motor para gerar PDF

Word → PDF e PowerPoint → PDF precisam de um programa que "desenhe" o documento:

- **LibreOffice** (padrão): gratuito e portátil. O script acima baixa a versão
  oficial, confere o checksum e a assinatura e extrai em `vendor\libreoffice`,
  com as fontes Carlito e Caladea (mesmas medidas de Calibri e Cambria).
- **Microsoft Office**: usa o Word/PowerPoint instalados na máquina, se houver.

O motor é escolhido em cada conversão e o padrão fica em **Configurações**.

### Word ↔ PowerPoint: dois modos

- **Manter a aparência**: passa pelo PDF, então cada página vira um slide (ou
  cada slide vira uma página).
- **Conteúdo editável**: títulos viram slides e parágrafos viram tópicos (ou o
  contrário). Fica fácil de editar, mas o layout original não é mantido. Rodapés
  repetidos em todos os slides são descartados.

### Linha de comando

```powershell
.venv\Scripts\python.exe -m conversor relatorio.pdf --para docx
.venv\Scripts\python.exe -m conversor aula.pptx --para docx --modo structural
.venv\Scripts\python.exe -m conversor contrato.docx --para pdf --motor msoffice --saida C:\saida
```

## Como funciona cada conversão

| Conversão | Técnica |
|---|---|
| Word/PowerPoint → PDF | LibreOffice headless ou Microsoft Office (COM) |
| PDF → Word | [pdf2docx](https://github.com/ArtifexSoftware/pdf2docx) (análise de layout com PyMuPDF) |
| PDF → PowerPoint | PyMuPDF: a página vira o fundo do slide, sem o texto; o texto é recriado por cima em caixas editáveis, na mesma posição, fonte e cor |
| Word → PowerPoint (estrutural) | python-docx lê títulos, listas, tabelas e imagens → python-pptx monta os slides |
| PowerPoint → Word (estrutural) | python-pptx lê títulos, textos, tabelas, imagens e notas → python-docx monta o documento |

Limitações conhecidas:

- PDFs **escaneados** (só imagem) não ganham texto editável. Isso virá com OCR no módulo de IA.
- PDF para Word funciona bem com documentos de texto, mas PDFs muito diagramados
  (caixas coloridas, colunas, ícones) saem com sobreposições. Esses casos também
  são alvo do módulo de IA.
- No modo Estrutural, **gráficos** do PowerPoint não são convertidos (use o modo Visual).
- Cancelar uma conversão no meio de uma etapa do **Microsoft Office** pode
  deixar um processo do Word/PowerPoint aberto em segundo plano.

## Estrutura do projeto

```
conversor/
├── core/              # motor de conversão (não depende da interface)
│   ├── formats.py     # formatos, opções, erros
│   ├── engines/       # LibreOffice e Microsoft Office (geração de PDF)
│   └── converters/    # uma implementação por conversão
├── ui/                # interface desktop (PySide6)
│   ├── app.py         # janela principal e barra lateral
│   ├── pages.py       # Converter, Conversão, Assistente, Configurações
│   ├── widgets.py     # folhas desenhadas, cards, bandeja de arquivos, listas
│   ├── theme.py       # cores, fontes e folha de estilo
│   ├── icons.py       # ícones vetoriais
│   ├── worker.py      # conversões em processo separado (não trava a tela)
│   └── settings.py    # configurações em data/settings.json
└── paths.py           # tudo fica dentro da pasta do programa (portátil)
scripts/
├── setup_libreoffice.ps1  # baixa e extrai o LibreOffice em vendor/
└── make_samples.py        # gera arquivos de exemplo
tests/                     # testes (pytest)
vendor/                    # LibreOffice, modelos de IA (fora do Git)
```

## Desenvolvimento

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m conversor
```

Os testes que dependem do LibreOffice ou do Microsoft Office são pulados quando
o motor não está disponível.

## Roteiro

- [x] Etapa 1: as 6 conversões, interface desktop, motor configurável, modos Visual/Estrutural
- [x] LibreOffice portátil com fontes embutidas (Carlito/Caladea)
- [x] Interface redesenhada: arrastar e soltar na tela inicial, resumo de cada lote
- [ ] Empacotamento portátil (pasta única com Python embutido, sem instalar nada)
- [ ] Etapa 2: Assistente IA local (chat): OCR para PDFs escaneados, Docling para layouts
      complexos e modelo de visão via llama.cpp para casos difíceis

## Licença

[AGPL-3.0](LICENSE). O projeto usa o PyMuPDF, que é AGPL, então o código deste
projeto também precisa ser aberto.
