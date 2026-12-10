# Conversor Local

Conversor de arquivos **PDF, Word (.docx) e PowerPoint (.pptx)** que roda 100%
no seu computador, no estilo do ILovePDF, mas **offline**: nenhum arquivo sai da
máquina e funciona sem internet.

| De ↓ / Para → | PDF | Word | PowerPoint |
|---|:---:|:---:|:---:|
| **PDF** | — | ✅ (Aparência / Texto corrido) | ✅ |
| **Word** | ✅ | — | ✅ (Aparência / Texto corrido) |
| **PowerPoint** | ✅ | ✅ (Aparência / Texto corrido) | — |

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

### Dois modos: aparência ou texto corrido

Em PDF → Word, Word → PowerPoint e PowerPoint → Word você escolhe:

- **Manter a aparência** (fiel e editável): cada página ou slide fica igual ao
  original. Formas, cores, ícones e fotos viram o fundo da página e o texto é
  recriado por cima em caixas editáveis, na mesma posição, fonte, tamanho e cor.
  Se uma fonte do original não estiver instalada, ela é trocada por uma parecida
  e o programa avisa.
- **Conteúdo editável** (texto corrido): títulos viram slides e parágrafos viram
  tópicos (ou o contrário); no PDF → Word, o texto vira um documento corrido com
  tabelas. Fica fácil de editar, mas o layout original não é mantido. Rodapés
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
| PDF → Word (aparência) | PyMuPDF: a página vira o fundo, sem o texto; o texto volta por cima em caixas de texto flutuantes do Word (DrawingML), na mesma posição, fonte e cor |
| PDF → Word (texto corrido) | [pdf2docx](https://github.com/ArtifexSoftware/pdf2docx) (análise de layout com PyMuPDF) |
| PDF → PowerPoint | A mesma técnica do PDF → Word (aparência), com o fundo e as caixas de texto no slide |
| Word ↔ PowerPoint (aparência) | Motor de PDF → PDF → mesma técnica acima |
| Word → PowerPoint (estrutural) | python-docx lê títulos, listas, tabelas e imagens → python-pptx monta os slides |
| PowerPoint → Word (estrutural) | python-pptx lê títulos, textos, tabelas, imagens e notas → python-docx monta o documento |

Limitações conhecidas:

- PDFs **escaneados** (só imagem) não ganham texto editável. Isso virá com OCR no módulo de IA.
- No modo **Manter a aparência**, formas e ícones fazem parte da imagem de fundo:
  o texto é editável, mas as formas não. Cada linha ou parágrafo é uma caixa
  separada, então o texto não "flui" de uma caixa para outra.
- PDF → Word em **texto corrido** funciona bem com documentos de texto, mas PDFs
  muito diagramados saem com sobreposições (use Manter a aparência). Reorganizar
  esses documentos em texto corrido é tarefa para o módulo de IA.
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
- [x] Modo "Manter a aparência" com texto editável em PDF → Word e PowerPoint → Word
- [ ] Etapa 2: Assistente IA local (chat). A IA conhece as ferramentas do programa,
      analisa o arquivo, pergunta como o usuário quer o resultado (só a aparência,
      aparência com texto editável, texto corrido…) e escolhe o caminho: as
      ferramentas prontas, OCR para PDFs escaneados, Docling para layouts complexos
      ou um modelo de visão via llama.cpp para casos difíceis

## Licença

[AGPL-3.0](LICENSE). O projeto usa o PyMuPDF, que é AGPL, então o código deste
projeto também precisa ser aberto.
