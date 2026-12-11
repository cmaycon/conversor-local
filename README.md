# Conversor Local

Converta **PDF, Word e PowerPoint** entre si sem enviar seus documentos para
lugar nenhum. Tudo roda no seu computador, inclusive a inteligência artificial,
e funciona **sem internet**.

## O problema

Conversores online são práticos, mas para usá-los você precisa **enviar o
documento para o servidor de outra empresa**. Contratos, documentos pessoais,
relatórios internos e dados de clientes saem do seu computador, e você não tem
como saber onde eles ficam guardados nem quem tem acesso. Além disso, sem
internet eles simplesmente não funcionam.

O Conversor Local resolve isso: os arquivos nunca saem da sua máquina. Não há
conta, envio nem servidor. Dá para usar até no modo avião.

## O que ele faz

| De ↓ / Para → | PDF | Word | PowerPoint |
|---|:---:|:---:|:---:|
| **PDF** | — | ✅ | ✅ |
| **Word** | ✅ | — | ✅ |
| **PowerPoint** | ✅ | ✅ | — |

Na conversão para Word ou PowerPoint você escolhe como quer o resultado:

- **Manter a aparência**: cada página ou slide fica igual ao original, e o texto
  continua editável por cima.
- **Texto corrido**: o conteúdo vira um documento simples (ou slides com
  tópicos), fácil de editar.

PDFs **escaneados** (só imagem) também viram texto editável: o programa lê o
texto das páginas com OCR, no próprio computador.

### Ferramentas de PDF

- **Juntar PDFs**: dois ou mais PDFs viram um só. Você muda a ordem dos
  arquivos com as setas e escolhe como as páginas entram: um arquivo depois do
  outro, intercaladas (A1, B1, A2, B2…, útil para frentes e versos escaneados
  separados) ou página por página. Cada arquivo ganha uma letra, e a ordem é
  escrita assim: `A1-3, B, A4-fim` (páginas 1 a 3 do A, o B inteiro e do resto
  do A até o fim) ou `B fim-1` (o B de trás para frente).
- **Sobrepor PDFs**: as páginas de mesmo número são empilhadas numa só (a
  página 1 de cada arquivo vira a página 1 do resultado). O primeiro arquivo
  da lista fica embaixo e os outros vão por cima. Um PDF de uma página só
  (papel timbrado, carimbo, assinatura, marca d'água) pode ser repetido em
  todas as páginas. Páginas escaneadas são uma imagem que cobre tudo: deixe-as
  embaixo, senão escondem o que está sob elas (o programa avisa).

## Assistente com IA, 100% local

Na aba **Assistente** você anexa o arquivo e escreve o que precisa, do seu
jeito: *"converte esse PowerPoint em Word pra mim"*, *"junta esses PDFs"* ou
*"coloca o papel timbrado em todas as páginas do contrato"*. A IA entende o pedido, o
programa analisa o arquivo e pergunta como você quer o resultado (com uma
recomendação para aquele arquivo), e a conversão sai na hora. Ao juntar ou
sobrepor, ele pergunta a ordem com botões; você também pode escrever as
páginas que quer, como `A1-3, B`.

A IA roda **no seu processador**, sem placa de vídeo e sem internet. Nenhuma
mensagem ou arquivo é enviado para fora: o motor de IA só aceita conexões do
próprio computador.

## Como baixar e usar

**Requisitos:** Windows 10 ou 11 (64 bits) e, para o Assistente, uns 4 GB de
memória RAM livres. Não precisa instalar o Python nem nada no Windows.

1. **Baixe o programa.** Na página de
   [Releases](https://github.com/cmaycon/conversor-local/releases), baixe o
   arquivo `ConversorLocal-…-windows.zip` (~160 MB) e extraia a pasta onde
   quiser.

2. **Instale os componentes, uma única vez.** Dê dois cliques em
   **`instalar_componentes.bat`**. Ele baixa:

   | Componente | Para quê | Tamanho |
   |---|---|---|
   | LibreOffice | gerar PDFs | ~370 MB (1,5 GB extraído) |
   | Idiomas do OCR | ler PDFs escaneados | ~23 MB |
   | IA do Assistente (opcional, ele pergunta) | o Assistente | ~3 GB |

   Tudo vem das fontes oficiais, tem a integridade conferida e fica dentro da
   pasta do programa.

3. **Abra o programa.** Dê dois cliques em **`Conversor Local.exe`**.

4. **Converta.** Escolha uma ferramenta (ou arraste o arquivo para a janela),
   adicione os arquivos e clique em **Converter**. Ou abra o **Assistente** e
   peça com suas palavras.

Depois disso, o programa funciona sem internet. Para levá-lo a outro
computador (ou num pendrive), copie a pasta inteira: os componentes vão junto.

### Rodar pelo código-fonte

Com o [Python 3.11 ou mais novo](https://www.python.org/downloads/) instalado,
baixe o código (**Code → Download ZIP** ou GitHub Desktop), instale os
componentes com os scripts da pasta `scripts` (`setup_libreoffice.ps1`,
`setup_ocr.ps1` e `setup_ia.ps1`) e abra com **`iniciar.bat`**, que prepara o
ambiente do Python na primeira vez.

### Se você tem o Microsoft Office

Para gerar PDFs, o programa usa o LibreOffice por padrão. Se o Word e o
PowerPoint estiverem instalados, você pode escolher o **Microsoft Office** em
cada conversão ou deixá-lo como padrão em **Configurações**.

## Limitações atuais

- O texto lido por OCR pode ter pequenos erros (confira nomes e números), e
  cada página escaneada leva alguns segundos.
- No modo **Manter a aparência**, formas e ícones ficam no fundo da página: o
  texto é editável, mas as formas não.
- Em **texto corrido**, PDFs muito diagramados podem sair desalinhados, e
  gráficos do PowerPoint não são levados para o Word.

## Para desenvolvedores

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m conversor
```

Para gerar a versão portátil (`dist\ConversorLocal` e o `.zip`):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

Também há linha de comando:

```powershell
.venv\Scripts\python.exe -m conversor relatorio.pdf --para docx
.venv\Scripts\python.exe -m conversor aula.pptx --para docx --modo structural
.venv\Scripts\python.exe -m conversor contrato.docx --para pdf --motor msoffice --saida C:\saida
```

Como funciona por dentro:

| Peça | Tecnologia |
|---|---|
| Interface | PySide6 (Qt) |
| Word/PowerPoint → PDF | LibreOffice ou Microsoft Office |
| Manter a aparência | PyMuPDF: a página vira o fundo, sem o texto, e o texto volta por cima em caixas editáveis na mesma posição, fonte e cor |
| PDF → Word em texto corrido | [pdf2docx](https://github.com/ArtifexSoftware/pdf2docx) |
| Word ↔ PowerPoint em texto corrido | python-docx e python-pptx |
| IA local | [llama.cpp](https://github.com/ggml-org/llama.cpp) (só CPU, em `127.0.0.1`, modo offline) com o modelo [Qwen3.5-4B](https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF) |

No Assistente, a IA entende o pedido e conversa; a análise do arquivo, a
pergunta sobre o modo e a conversão são feitas por código. Assim um modelo
pequeno dá conta só com o processador, e as conversões são sempre as mesmas,
já testadas, da tela Converter.

```
conversor/
├── ai/      # Assistente: análise de arquivos, servidor de IA, conversa
├── core/    # conversões (independe da interface)
├── ui/      # interface desktop
└── paths.py # tudo fica dentro da pasta do programa (portátil)
scripts/     # instalação do LibreOffice e da IA, arquivos de exemplo
tests/       # testes (pytest)
vendor/      # LibreOffice e IA, baixados pelos scripts (fora do Git)
```

## Licença

[AGPL-3.0](LICENSE). O projeto usa o PyMuPDF, que é AGPL, então o código deste
projeto também é aberto.
