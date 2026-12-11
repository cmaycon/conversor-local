"""O Assistente: conversa com o usuário e usa as ferramentas do programa.

Divisão de trabalho:
- A IA local entende o pedido (qual arquivo, para qual formato, se o usuário
  já disse como quer) e conversa. Ela não converte nada sozinha.
- O programa analisa o arquivo, pergunta como o usuário quer o resultado
  (botões fixos, com a recomendação tirada da análise) e converte com os
  mesmos conversores da tela "Converter".

Assim a pergunta é sempre clara e correta, a resposta do botão converte na
hora, e um modelo pequeno, que roda só no processador, dá conta do recado.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..core import ConversionError, ConversionOptions, Format, Mode, has_modes, pdf_tools, uses_engine
from ..core.converters import ocr
from .analysis import FileReport, analyze
from .server import LlamaServer

SYSTEM_PROMPT = """\
Você é o Assistente do Conversor Local, um programa que converte arquivos PDF, Word (.docx) e \
PowerPoint (.pptx) no próprio computador, sem internet. Fale português do Brasil, em frases \
curtas e simples, sem termos técnicos.

O que o programa sabe fazer:
- PDF → Word, PDF → PowerPoint, Word → PowerPoint e PowerPoint → Word, de dois jeitos: \
mantendo a aparência (cada página fica igual, com o texto editável por cima) ou em texto \
corrido (fácil de editar, mas o visual muda).
- Word ou PowerPoint → PDF, igual ao original.
- PDF escaneado: lê o texto por OCR, no próprio computador (pode ter pequenos erros de leitura).
- Juntar: vários arquivos viram um PDF só, com as páginas uma atrás da outra (o resultado tem \
a soma das páginas). Pode ser um arquivo depois do outro, intercalado (A1, B1, A2, B2…) ou numa \
ordem escolhida página por página.
- Sobrepor: as páginas de mesmo número se empilham numa só, como folhas transparentes (a página \
1 de cada arquivo vira a página 1 do resultado). Serve para papel timbrado, carimbo, assinatura \
ou marca d'água; um arquivo de uma página só é repetido em todas as páginas.
- Juntar e sobrepor aceitam PDF, Word e PowerPoint misturados: o programa converte para PDF \
antes, sozinho. "Quero esses dois PowerPoint num PDF só" é juntar.
Ainda não sabe: dividir um arquivo em vários, traduzir, resumir ou mudar o conteúdo. Se pedirem, diga com honestidade que ainda não dá e ofereça o que dá.

Como trabalhar:
1. Quando o usuário anexa um arquivo, você recebe uma análise com fatos sobre ele.
2. Se ele pedir uma conversão, chame "converter" na hora. Não pergunte como ele quer: o \
programa pergunta sozinho quando precisa, com botões. Só preencha "modo" se o usuário disse: \
"igual", "igualzinho", "mesma cara" ou "fiel" = aparencia; "texto corrido", "só o texto" ou \
"em tópicos" = texto_corrido.
3. Para juntar ("juntar", "unir", "mesclar num só", "combinar", "num único PDF", "num arquivo \
só") chame "juntar_pdfs"; para pôr um em cima do outro ("sobrepor", "por cima", "timbrado", \
"carimbo", "marca d'água") chame "sobrepor_pdfs". Chame mesmo que haja Word ou PowerPoint ou \
que nada tenha sido anexado: o programa converte, pede o anexo ou pergunta a ordem sozinho, com \
botões. Nunca pergunte a ordem nem peça nomes de arquivos você mesmo. Liste os arquivos na \
ordem que o usuário disse. Escolher páginas também é juntar: "só as páginas 1 e 2 do contrato e \
depois o anexo inteiro" é juntar_pdfs com arquivos [contrato, anexo] e ordem "A1-2, B". Só \
preencha "ordem" quando o usuário disser quais páginas, com a letra de cada arquivo na ordem da \
lista (A, B, C…), ex.: "A1-3, B, A4-fim".
4. Se faltar o arquivo para converter, peça para anexar (clipe ou arrastando para a conversa). \
Se não der para saber o formato de destino, chame "perguntar" com as opções de formato.
5. Para dúvidas sobre o arquivo ou sobre o programa, responda em poucas frases, só com o que está na análise ou nesta conversa. Se não souber, diga que não sabe.
Nunca invente arquivos, resultados ou recursos."""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "converter",
            "description": "Converte um arquivo anexado. Se houver mais de um jeito, o programa pergunta ao usuário.",
            "parameters": {
                "type": "object",
                "properties": {
                    "arquivo": {"type": "string", "description": "Nome do arquivo anexado."},
                    "para": {"type": "string", "enum": ["pdf", "docx", "pptx"]},
                    "modo": {
                        "type": "string",
                        "enum": ["aparencia", "texto_corrido"],
                        "description": "Só se o usuário disse como quer.",
                    },
                },
                "required": ["arquivo", "para"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "juntar_pdfs",
            "description": "Junta dois ou mais arquivos anexados (PDF, Word ou PowerPoint) num PDF só.",
            "parameters": {
                "type": "object",
                "properties": {
                    "arquivos": {"type": "array", "items": {"type": "string"},
                                 "description": "Nomes dos arquivos, na ordem em que devem entrar."},
                    "ordem": {"type": "string",
                              "description": "Só se o usuário escolheu as páginas. Cada arquivo é uma "
                                             "letra na ordem da lista. Ex.: 'A1-3, B, A4-fim'."},
                    "intercalar": {"type": "boolean",
                                   "description": "Só se o usuário pediu páginas intercaladas (A1, B1, A2, B2…)."},
                },
                "required": ["arquivos"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sobrepor_pdfs",
            "description": "Sobrepõe arquivos anexados (PDF, Word ou PowerPoint), página com página, num PDF só.",
            "parameters": {
                "type": "object",
                "properties": {
                    "arquivos": {"type": "array", "items": {"type": "string"},
                                 "description": "Nomes dos arquivos, do que fica embaixo para o que fica por cima."},
                    "repetir": {"type": "boolean",
                                "description": "Repetir em todas as páginas um PDF de uma página só "
                                               "(padrão: sim). Use false só se o usuário pedir."},
                },
                "required": ["arquivos"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "perguntar",
            "description": "Mostra uma pergunta ao usuário com opções em botões (ex.: para qual formato).",
            "parameters": {
                "type": "object",
                "properties": {
                    "pergunta": {"type": "string"},
                    "opcoes": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["pergunta", "opcoes"],
            },
        },
    },
]

# Palavras que mostram que o próprio usuário já disse como quer o resultado
_APPEARANCE_WORDS = re.compile(r"apar[eê]ncia|visual|igualzinh|igual ao|id[eê]ntic|fiel|mesma cara|layout", re.I)
_FLOW_WORDS = re.compile(r"corrido|estrutur|t[oó]picos|s[oó] o texto|somente o texto", re.I)

FORMAT_BY_NAME = {"pdf": Format.PDF, "docx": Format.DOCX, "pptx": Format.PPTX, "word": Format.DOCX,
                  "powerpoint": Format.PPTX}

Emit = Callable[[str, object], None]
Converter = Callable[[Path, Format, ConversionOptions], tuple[Path, list[str]]]
# (operação, arquivos, parâmetros de pdf_tools.run) -> (arquivo gerado, avisos)
PdfToolRunner = Callable[[str, list[Path], dict], tuple[Path, list[str]]]


@dataclass
class Option:
    id: str
    title: str
    description: str = ""


@dataclass
class Question:
    text: str
    options: list[Option]
    kind: str = "text"  # "mode": como converter; "pdf": ordem ao juntar/sobrepor; "text": vira mensagem


@dataclass
class _Request:
    report: FileReport
    target: Format


@dataclass
class _PdfRequest:
    operation: str              # pdf_tools.MERGE ou pdf_tools.OVERLAY
    reports: list[FileReport]   # na ordem da lista (A, B, C…)
    repeat_single: bool = True
    converted: list[str] = field(default_factory=list)  # Word/PowerPoint convertidos antes
    temp_files: list[Path] = field(default_factory=list)  # esses PDFs, apagados no final


# O que cada conversão faz com o conteúdo: vai para o histórico, para a IA
# responder perguntas sobre o resultado sem inventar.
_LOOK = "Cada página ficou igual ao original: o fundo é uma imagem e o texto está em caixas editáveis por cima."
RESULT_FACTS = {
    (Format.PDF, Format.DOCX, "aparencia"): _LOOK,
    (Format.PPTX, Format.DOCX, "aparencia"): _LOOK,
    (Format.DOCX, Format.PPTX, "aparencia"): _LOOK.replace("página", "slide"),
    (Format.PDF, Format.PPTX, "aparencia"): _LOOK.replace("página", "slide"),
    (Format.PDF, Format.PPTX, "so_imagem"): "Cada slide é só a imagem da página, sem texto editável.",
    (Format.PDF, Format.DOCX, "texto_corrido"): "Documento corrido; tabelas viraram tabelas do Word e imagens foram mantidas.",
    (Format.PPTX, Format.DOCX, "texto_corrido"): "Cada slide virou um título com seus textos; tabelas, imagens e anotações foram mantidas; gráficos não.",
    (Format.DOCX, Format.PPTX, "texto_corrido"): "Cada título virou um slide e os parágrafos viraram tópicos; cada tabela virou um slide com tabela e cada imagem um slide com a imagem.",
    (Format.DOCX, Format.PDF, "aparencia"): "PDF igual ao documento original.",
    (Format.PPTX, Format.PDF, "aparencia"): "PDF igual à apresentação original, um slide por página.",
}


# --------------------------------------------------------------------------- #
# Opções e recomendação para cada conversão (código, não IA)
# --------------------------------------------------------------------------- #
APPEARANCE, FLOW, IMAGE_ONLY = "aparencia", "texto_corrido", "so_imagem"


def mode_question(report: FileReport, target: Format) -> Question | None:
    src, flags = report.format, report.flags
    pair = (src, target)

    if pair == (Format.PDF, Format.PPTX):
        if flags.get("scanned") and not ocr.is_available():
            return None  # não há texto para deixar editável
        options = [
            Option(APPEARANCE, "Texto editável", "Cada página vira um slide igual, com o texto editável por cima."),
            Option(IMAGE_ONLY, "Só a imagem", "Cada slide é a imagem da página. Mais leve, mas sem editar o texto."),
        ]
        return Question("Quer poder editar o texto nos slides? Recomendo deixar editável.", options, "mode")

    if not has_modes(src, target):
        return None

    appearance = Option(APPEARANCE, "Manter a aparência", {
        Format.DOCX: "Cada página fica igual ao original, com o texto editável por cima.",
        Format.PPTX: "Cada página vira um slide igual, com o texto editável por cima.",
    }[target])
    flow = Option(FLOW, "Slides com tópicos" if target is Format.PPTX else "Texto corrido", {
        (Format.PDF, Format.DOCX): "Documento simples, fácil de editar. O visual do PDF não é mantido.",
        (Format.PPTX, Format.DOCX): "Títulos e textos dos slides viram um documento corrido.",
        (Format.DOCX, Format.PPTX): "Os títulos viram slides e os parágrafos viram tópicos.",
    }[pair])

    if pair == (Format.PDF, Format.DOCX):
        if flags.get("scanned") and ocr.is_available():
            reason = ("O PDF é escaneado: vou ler o texto por OCR. Mantendo a aparência, o texto "
                      "lido fica por cima da página original; no texto corrido, vira um documento simples.")
            first = APPEARANCE
        elif flags.get("scanned"):
            reason = ("O PDF é escaneado e o OCR não está instalado: o texto não fica editável "
                      "em nenhum dos jeitos. Recomendo manter a aparência.")
            first = APPEARANCE
        elif flags.get("designed"):
            reason = "Como o PDF é bem diagramado, recomendo manter a aparência."
            first = APPEARANCE
        else:
            reason = "Como o PDF é quase só texto, recomendo o texto corrido: fica mais fácil de editar."
            first = FLOW
    elif pair == (Format.PPTX, Format.DOCX):
        if flags.get("charts"):
            reason = "A apresentação tem gráficos, que só são mantidos na aparência. Recomendo manter a aparência."
        else:
            reason = "Recomendo manter a aparência, para os slides ficarem iguais no Word."
        first = APPEARANCE
    else:  # Word -> PowerPoint
        if flags.get("has_headings"):
            reason = "O documento tem títulos, então dá para montar slides de apresentação. Recomendo essa opção."
            first = FLOW
        else:
            reason = "O documento não usa estilos de título, então recomendo manter a aparência."
            first = APPEARANCE
    options = [appearance, flow] if first == APPEARANCE else [flow, appearance]
    return Question(f"Como você quer o resultado? {reason}", options, "mode")


# --------------------------------------------------------------------------- #
# Assistente
# --------------------------------------------------------------------------- #
@dataclass
class Assistant:
    server: LlamaServer
    run_conversion: Converter                      # executa a conversão (processo separado)
    base_options: Callable[[], ConversionOptions]  # motor, DPI etc. das Configurações
    messages: list[dict] = field(default_factory=list)
    files: dict[str, FileReport] = field(default_factory=dict)
    pending: _Request | None = None                # conversão esperando a escolha do usuário
    run_pdf_tool: PdfToolRunner | None = None      # junta/sobrepõe (processo separado)
    pending_pdf: _PdfRequest | None = None         # juntar/sobrepor esperando a ordem
    _new_reports: list[FileReport] = field(default_factory=list)
    _last_user_text: str = ""
    _deferred: list[dict] = field(default_factory=list)  # entra no histórico depois do resultado da ferramenta

    def __post_init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        if getattr(self, "pending_pdf", None) is not None:
            _discard(self.pending_pdf)
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        self.files = {}
        self.pending = None
        self.pending_pdf = None
        self._new_reports = []
        self._last_user_text = ""

    def warm_up(self) -> None:
        """Faz a IA ler as instruções logo ao iniciar.

        O llama.cpp guarda o texto já lido; assim a primeira resposta de verdade
        não precisa reler as instruções e as ferramentas.
        """
        self.server.chat(self.messages + [{"role": "user", "content": "Oi"}], TOOLS, max_tokens=1)

    # ------------------------------------------------------------------ anexos
    def attach(self, path: Path) -> FileReport:
        report = analyze(path)
        self.files[report.path.name] = report
        self._new_reports.append(report)
        return report

    def _find_file(self, name: str) -> FileReport | None:
        if name in self.files:
            return self.files[name]
        lower = Path(name).name.lower()
        for key, report in self.files.items():
            if key.lower() == lower or Path(key).stem.lower() == Path(lower).stem:
                return report
        usable = [r for r in self.files.values() if not r.error]
        return usable[-1] if usable else None  # na dúvida, o último anexado

    # --------------------------------------------------------------- conversa
    def send(self, text: str, emit: Emit, cancelled: Callable[[], bool] = lambda: False) -> None:
        """Processa uma mensagem do usuário até a IA responder ou o programa perguntar."""
        self.pending = None
        pending_pdf, self.pending_pdf = self.pending_pdf, None
        if pending_pdf is not None and not self._new_reports and self._typed_page_order(pending_pdf, text, emit, cancelled):
            return
        if pending_pdf is not None:
            _discard(pending_pdf)  # mudou de assunto: a pergunta da ordem ficou para trás
        self._last_user_text = text
        content = text.strip() or "(sem mensagem, só o anexo)"
        if self._new_reports:
            context = "\n\n".join(r.to_prompt() for r in self._new_reports)
            content = f"[Anexei arquivo. Análise feita pelo programa:]\n{context}\n\n[Minha mensagem:] {content}"
            self._new_reports = []
        self.messages.append({"role": "user", "content": content})

        for _step in range(4):  # limite de idas e voltas com as ferramentas
            if cancelled():
                return
            emit("thinking", None)
            reply = self.server.chat(self.messages, TOOLS, on_text=lambda t: emit("text", t))
            content = _strip_think(reply["content"])
            calls = reply["tool_calls"][:1]  # uma ação por vez deixa a conversa previsível

            message: dict = {"role": "assistant", "content": content}
            if calls:
                message["tool_calls"] = [{"id": c["id"], "type": "function",
                                          "function": {"name": c["name"], "arguments": c["arguments"]}}
                                         for c in calls]
            self.messages.append(message)
            if content:
                emit("text_done", content)
            if not calls:
                return

            result, ends_turn = self._run_tool(calls[0], emit, cancelled)
            self.messages.append({"role": "tool", "tool_call_id": calls[0]["id"], "content": result})
            self._flush()
            if ends_turn:
                return
        emit("text_done", "Não consegui concluir. Pode reformular o pedido?")

    def answer(self, option: Option, question: Question, emit: Emit,
               cancelled: Callable[[], bool] = lambda: False) -> None:
        """O usuário clicou num botão."""
        if question.kind == "pdf" and self.pending_pdf is not None:
            request, self.pending_pdf = self.pending_pdf, None
            self.messages.append({"role": "user", "content": f"Quero: {option.title}."})
            self._answer_pdf(request, option.id, emit, cancelled)
            self._flush()
            return
        if question.kind != "mode" or self.pending is None:
            self.send(option.title, emit, cancelled)
            return
        request, self.pending = self.pending, None
        self.messages.append({"role": "user", "content": f"Quero: {option.title}."})
        self._do_convert(request, option.id, emit, cancelled)
        self._flush()

    def _flush(self) -> None:
        self.messages.extend(self._deferred)
        self._deferred = []

    # ------------------------------------------------------------ ferramentas
    def _run_tool(self, call: dict, emit: Emit, cancelled) -> tuple[str, bool]:
        try:
            args = json.loads(call["arguments"] or "{}")
        except json.JSONDecodeError:
            return "Erro: argumentos inválidos (JSON).", False

        if call["name"] == "perguntar":
            options = [Option(str(o), str(o).strip()) for o in args.get("opcoes") or [] if str(o).strip()][:4]
            emit("ask", Question(str(args.get("pergunta") or "Como você prefere?"), options))
            return "Pergunta mostrada ao usuário com botões. Espere a resposta dele.", True

        if call["name"] == "converter":
            return self._convert_tool(args, emit, cancelled)
        if call["name"] == "juntar_pdfs":
            return self._pdf_tool(pdf_tools.MERGE, args, emit, cancelled)
        if call["name"] == "sobrepor_pdfs":
            return self._pdf_tool(pdf_tools.OVERLAY, args, emit, cancelled)
        return f"Erro: a ferramenta {call['name']} não existe.", False

    def _convert_tool(self, args: dict, emit: Emit, cancelled) -> tuple[str, bool]:
        report = self._find_file(str(args.get("arquivo") or ""))
        if report is None:
            ask = "Anexe o arquivo que você quer converter (botão de clipe ou arrastando para cá)."
            emit("text_done", ask)
            self._deferred.append({"role": "assistant", "content": ask})
            return "Nenhum arquivo anexado. Pedi para anexar.", True
        if report.error:
            return f"Erro com o arquivo: {report.error} Explique ao usuário.", False
        target = FORMAT_BY_NAME.get(str(args.get("para") or "").lower().strip("."))
        if target is None:
            return "Erro: 'para' deve ser pdf, docx ou pptx.", False
        if target is report.format:
            return f"O arquivo já é {target.label}. Explique isso ao usuário.", False

        request = _Request(report, target)
        question = mode_question(report, target)
        if question is None:
            return self._do_convert(request, APPEARANCE, emit, cancelled)

        # O usuário já disse como quer? (as palavras dele valem mais que o palpite da IA)
        said = self._last_user_text
        if _APPEARANCE_WORDS.search(said) and not _FLOW_WORDS.search(said):
            return self._do_convert(request, APPEARANCE, emit, cancelled)
        if _FLOW_WORDS.search(said) and not _APPEARANCE_WORDS.search(said) and question.options[0].id != IMAGE_ONLY:
            return self._do_convert(request, FLOW, emit, cancelled)

        self.pending = request
        emit("ask", question)
        return "O programa perguntou ao usuário como ele quer o resultado, com botões.", True

    def _do_convert(self, request: _Request, choice: str, emit: Emit, cancelled) -> tuple[str, bool]:
        report, target = request.report, request.target
        options = self.base_options()
        options.mode = Mode.STRUCTURAL if choice == FLOW else Mode.VISUAL
        options.editable_text = choice != IMAGE_ONLY

        what = f"{report.path.name} para {target.label}"
        if has_modes(report.format, target):
            if options.mode is Mode.VISUAL:
                what += ", mantendo a aparência"
            else:
                what += ", com os títulos virando slides" if target is Format.PPTX else ", em texto corrido"
        elif choice == IMAGE_ONLY:
            what += ", só com a imagem das páginas"
        emit("converting", (report.path, target, what, uses_engine(report.format, target, options.mode)))
        try:
            output, warnings = self.run_conversion(report.path, target, options)
        except Exception as exc:
            text = f"Não consegui converter {report.path.name}: {exc}"
            emit("convert_failed", text)
            self._deferred.append({"role": "assistant", "content": text})
            return f"Falhou: {exc}", True
        if cancelled():
            return "Cancelado pelo usuário.", True

        final = f"Pronto! Converti {what}."
        emit("converted", (output, warnings))
        emit("text_done", final)
        self._deferred.append({"role": "assistant", "content": f"{final} Arquivo: {output.name}. "
                               f"Como ficou: {RESULT_FACTS.get((report.format, target, choice), '')}"})
        return f"Convertido: {output.name}.", True


    # ------------------------------------------------- juntar e sobrepor PDFs
    def _match_file(self, name: str) -> FileReport | None:
        """Arquivo anexado com esse nome (sem o palpite do "último anexado")."""
        wanted = Path(name.strip()).name.lower()
        for key, report in self.files.items():
            if key.lower() == wanted or Path(key).stem.lower() == Path(wanted).stem:
                return report
        return None

    def _pdf_tool(self, operation: str, args: dict, emit: Emit, cancelled) -> tuple[str, bool]:
        verb = "juntar" if operation == pdf_tools.MERGE else "sobrepor"
        chosen: list[FileReport] = []
        names = args.get("arquivos") or []
        if isinstance(names, str):
            names = [names]
        for name in names:
            report = self._match_file(str(name))
            if report is None or report in chosen:
                continue
            if report.error:
                return f"Erro com o arquivo {report.path.name}: {report.error} Explique ao usuário.", False
            chosen.append(report)  # Word e PowerPoint viram PDF antes (logo abaixo)

        custom = str(args.get("ordem") or "").strip() if operation == pdf_tools.MERGE else ""
        minimum = 1 if custom else 2
        attached = [r for r in self.files.values() if not r.error]
        if len(chosen) < minimum:
            chosen = attached  # a IA não listou direito: usa os arquivos anexados
        if len(chosen) < minimum:
            ask = (f"Para {verb}, anexe pelo menos dois arquivos: PDF, Word ou PowerPoint (botão de "
                   "clipe ou arrastando para cá)." if len(attached) < 2 else f"Quais arquivos você quer {verb}?")
            emit("text_done", ask)
            self._deferred.append({"role": "assistant", "content": ask})
            return "Faltam PDFs. Pedi para o usuário anexar.", True

        said = self._last_user_text
        mentioned = _mentioned_order(chosen, said)
        if mentioned:
            chosen = mentioned  # a ordem em que o usuário citou os arquivos vale mais
        request = _PdfRequest(operation, chosen, repeat_single=args.get("repetir") is not False)
        failure = self._convert_to_pdf(request, emit, cancelled)
        if failure:
            return failure
        chosen = request.reports

        if operation == pdf_tools.MERGE:
            if custom:
                custom = names_to_letters(custom, chosen)
                counts = [_pages(r) for r in chosen]
                try:
                    pdf_tools.parse_page_order(custom, counts)
                except ConversionError as exc:
                    return (f"A ordem \"{custom}\" não vale: {exc} Arquivos: {_letters(chosen)}. "
                            "Explique e peça ao usuário para escrever a ordem, ex.: A1-3, B."), False
                return self._do_pdf(request, {"order": pdf_tools.CUSTOM, "custom_order": custom}, emit, cancelled)
            if args.get("intercalar") is True or _INTERLEAVE_WORDS.search(said):
                return self._do_pdf(request, {"order": pdf_tools.INTERLEAVE}, emit, cancelled)
            if mentioned or _SAME_ORDER_WORDS.search(said):
                return self._do_pdf(request, {"order": pdf_tools.SEQUENCE}, emit, cancelled)
            question = merge_question(chosen)
        else:
            request.reports = overlay_recommended(chosen)
            question = overlay_question(request.reports)

        self.pending_pdf = request
        emit("ask", question)
        return "O programa perguntou ao usuário a ordem, com botões.", True

    def _convert_to_pdf(self, request: _PdfRequest, emit: Emit, cancelled) -> tuple[str, bool] | None:
        """Word e PowerPoint do pedido viram PDF (temporário) antes de juntar/sobrepor."""
        others = [r for r in request.reports if r.format is not Format.PDF]
        for n, report in enumerate(others, 1):
            if cancelled():
                _discard(request)
                return "Cancelado pelo usuário.", True
            count = f" ({n} de {len(others)})" if len(others) > 1 else ""
            emit("status", f"Convertendo {report.path.name} para PDF{count}…")
            try:
                output, _warnings = self.run_conversion(report.path, Format.PDF, self.base_options())
            except Exception as exc:
                _discard(request)
                text = f"Não consegui converter {report.path.name} para PDF: {exc}"
                emit("text_done", text)
                self._deferred.append({"role": "assistant", "content": text})
                return f"Falhou: {exc}", True
            request.temp_files.append(output)
            request.converted.append(report.path.name)
            pdf = analyze(output)
            pdf.display_name = report.path.name
            request.reports = [pdf if r is report else r for r in request.reports]
        return None

    def _answer_pdf(self, request: _PdfRequest, choice: str, emit: Emit, cancelled) -> None:
        if choice == "inverter":
            request.reports = list(reversed(request.reports))
        if request.operation == pdf_tools.OVERLAY:
            self._do_pdf(request, {}, emit, cancelled)
        else:
            order = pdf_tools.INTERLEAVE if choice == "intercalar" else pdf_tools.SEQUENCE
            self._do_pdf(request, {"order": order}, emit, cancelled)

    def _typed_page_order(self, request: _PdfRequest, text: str, emit: Emit, cancelled) -> bool:
        """Depois da pergunta da ordem, o usuário escreveu algo como "A1-3, B"? Junta direto."""
        if request.operation != pdf_tools.MERGE:
            return False
        typed = names_to_letters(text, request.reports)
        if not re.search(r"\d|^\s*[A-Za-z]{1,2}\s*(,|;|$)", typed):
            return False
        try:
            pdf_tools.parse_page_order(typed, [_pages(r) for r in request.reports])
        except ConversionError:
            return False
        self._last_user_text = text
        self.messages.append({"role": "user", "content": text})
        self._do_pdf(request, {"order": pdf_tools.CUSTOM, "custom_order": typed}, emit, cancelled)
        self._flush()
        return True

    def _do_pdf(self, request: _PdfRequest, params: dict, emit: Emit, cancelled) -> tuple[str, bool]:
        try:
            return self._run_pdf(request, params, emit, cancelled)
        finally:
            _discard(request)  # os PDFs intermediários não ficam espalhados

    def _run_pdf(self, request: _PdfRequest, params: dict, emit: Emit, cancelled) -> tuple[str, bool]:
        reports, operation = request.reports, request.operation
        names = [_name(r) for r in reports]
        if operation == pdf_tools.MERGE:
            order = params.get("order", pdf_tools.SEQUENCE)
            if order == pdf_tools.CUSTOM:
                pages = pdf_tools.parse_page_order(params["custom_order"], [_pages(r) for r in reports])
                what = f"{_join(names)}, com as páginas na ordem {pdf_tools.describe_order(pages)}"
            elif order == pdf_tools.INTERLEAVE:
                what = f"{_join(names)}, intercalando as páginas"
            else:
                what = f"{_join(names)}, um depois do outro"
            title, done_verb = "Juntando", "Juntei"
        else:
            params = {"repeat_single": request.repeat_single}
            what = f"{_join(names[1:])} por cima de {names[0]}"
            title, done_verb = "Sobrepondo", "Sobrepus"

        emit("pdf_tool", (reports[0].path, f"{title} {what}"))
        runner = self.run_pdf_tool or _run_pdf_inline
        try:
            output, warnings = runner(operation, [r.path for r in reports], params)
        except Exception as exc:
            text = f"Não consegui {'juntar' if operation == pdf_tools.MERGE else 'sobrepor'} os PDFs: {exc}"
            emit("convert_failed", text)
            self._deferred.append({"role": "assistant", "content": text})
            return f"Falhou: {exc}", True
        if cancelled():
            return "Cancelado pelo usuário.", True

        result = analyze(output)
        self.files[output.name] = result  # dá para continuar a partir do resultado
        pages = result.facts.get("Páginas")
        final = f"Pronto! {done_verb} {what}." + (f" O resultado tem {pages} páginas." if pages else "")
        if request.converted:
            final += f" Antes, converti {_join(request.converted)} para PDF."
        emit("converted", (output, warnings, "Juntado em" if operation == pdf_tools.MERGE else "Sobreposto em"))
        emit("text_done", final)
        facts = f"Arquivos usados: {_letters(reports)}."
        if operation == pdf_tools.OVERLAY:
            facts += (" O primeiro ficou embaixo. Um PDF de uma página só foi repetido em todas as páginas."
                      if request.repeat_single else " O primeiro ficou embaixo.")
        self._deferred.append({"role": "assistant", "content": f"{final} Arquivo: {output.name} (fica "
                               f"disponível como anexo para outros pedidos). {facts}"})
        return f"Feito: {output.name}.", True


# --------------------------------------------------------------------------- #
# Perguntas de ordem (código, não IA)
# --------------------------------------------------------------------------- #
_INTERLEAVE_WORDS = re.compile(r"intercal|altern|frente e verso|frentes e versos", re.I)
_SAME_ORDER_WORDS = re.compile(r"nessa ordem|nesta ordem|na ordem (em )?que|mesma ordem|ordem dos anexos", re.I)


def _discard(request: _PdfRequest) -> None:
    """Apaga os PDFs temporários criados a partir de Word/PowerPoint."""
    for path in request.temp_files:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass  # aberto em outro programa: fica para trás, sem quebrar nada
    request.temp_files = []


def _pages(report: FileReport) -> int:
    return int(report.facts.get("Páginas") or 0)


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " e " + names[-1]


def _name(report: FileReport) -> str:
    """Nome para mostrar: o do arquivo anexado, mesmo quando virou um PDF temporário."""
    return getattr(report, "display_name", None) or report.path.name


def _letters(reports: list[FileReport]) -> str:
    return ", ".join(f"{pdf_tools.letter(i)} = {_name(r)} ({_pages(r)} pág.)" for i, r in enumerate(reports))


def names_to_letters(text: str, reports: list[FileReport]) -> str:
    """Ordem escrita com os nomes dos arquivos vira a ordem com letras.

    "contrato 1, anexo, contrato 2 até o fim" -> "A 1, B, A 2-fim"
    (contrato.pdf é o A e anexo.pdf é o B). Também tira "página(s)" e
    entende "até o fim". O que já está com letras continua igual.
    """
    out = text
    # Nomes mais longos primeiro: "contrato assinado" antes de "contrato"
    named = sorted(enumerate(reports), key=lambda ir: -len(Path(_name(ir[1])).stem))
    for i, report in named:
        shown = Path(_name(report))
        for name in dict.fromkeys((shown.name, report.path.name, shown.stem, report.path.stem)):
            if len(name) < 3:
                continue  # "A.pdf" ou "B" se confundiriam com as letras
            pattern = r"(?<![\w])" + re.escape(name) + r"(?![\w])"
            out = re.sub(pattern, f" {pdf_tools.letter(i)} ", out, flags=re.I)
    out = re.sub(r"\b(?:p[áa]ginas?|p[áa]gs?\.?)(?=\s|\d|$)", " ", out, flags=re.I)
    out = re.sub(r"\b(?:at[ée]|a)\s+(?:o|a)\s+(fim|final|[úu]ltima)\b", r"-\1", out, flags=re.I)
    out = re.sub(r"\b(?:inteiro|inteira|todo|toda|completo)\b", " ", out, flags=re.I)
    out = re.sub(r"\s*-\s*", "-", out)          # "2 -fim" -> "2-fim"
    out = re.sub(r"\s+([,;])", r"\1", out)     # "B , A" -> "B, A"
    return re.sub(r"\s+", " ", out).strip(" ,;")


def _mentioned_order(reports: list[FileReport], text: str) -> list[FileReport] | None:
    """A ordem em que o usuário citou os arquivos pelo nome.

    Se só um ficou sem ser citado ("primeiro o relatório"), ele vai por último.
    """
    lower = text.lower()
    positions = []
    for report in reports:
        pos = lower.find(report.path.name.lower())
        stem = report.path.stem.lower()
        if pos < 0 and len(stem) >= 3:
            pos = lower.find(stem)
        if pos < 0:
            pos = len(lower) + 1  # não citado: vai depois dos citados
        positions.append((pos, report))
    missing = sum(1 for p, _ in positions if p > len(lower))
    if len(reports) < 2 or missing > 1 or len({p for p, _ in positions}) < len(positions):
        return None
    return [r for _, r in sorted(positions, key=lambda pr: pr[0])]


def merge_question(reports: list[FileReport]) -> Question:
    letters = [pdf_tools.letter(i) for i in range(len(reports))]
    names = [_name(r) for r in reports]
    options = [Option("sequencia", f"Um depois do outro ({', '.join(letters)})", f"{_join(names)}, nessa ordem.")]
    reverse = list(reversed(letters))
    options.append(Option("inverter", f"Ordem inversa ({', '.join(reverse)})",
                          f"{_join(list(reversed(names)))}, nessa ordem."))
    options.append(Option("intercalar", "Intercalar as páginas",
                          f"{', '.join(l + '1' for l in letters)}, {', '.join(l + '2' for l in letters)}… "
                          "Bom para frentes e versos escaneados separados."))
    text = (f"Em que ordem junto as páginas? {_letters(reports)}. Se quiser escolher as páginas, "
            "escreva a ordem, por exemplo: A1-3, B, A4-fim.")
    return Question(text, options, "pdf")


def overlay_recommended(reports: list[FileReport]) -> list[FileReport]:
    """Escaneados (página = imagem inteira) ficam embaixo, senão escondem o resto."""
    return sorted(reports, key=lambda r: 0 if r.flags.get("scanned") else 1)


def overlay_question(reports: list[FileReport]) -> Question:
    names = [_name(r) for r in reports]
    keep = Option("manter", f"{names[0]} embaixo", f"Por cima: {_join(names[1:])}.")
    flipped = list(reversed(names))
    flip = Option("inverter", f"{flipped[0]} embaixo", f"Por cima: {_join(flipped[1:])}.")
    text = "Qual PDF fica embaixo? O de cima aparece sobre o de baixo onde tiver conteúdo."
    scanned = [_name(r) for r in reports if r.flags.get("scanned")]
    if scanned:
        text += (f" Recomendo {scanned[0]} embaixo: ele é escaneado (a página é uma imagem inteira) "
                 "e esconderia o que ficasse sob ele.")
    counts = [_pages(r) for r in reports]
    if 1 in counts and max(counts) > 1:
        single = next(_name(r) for r, c in zip(reports, counts) if c == 1)
        text += f" {single} tem uma página só e vai se repetir em todas as páginas."
    return Question(text, [keep, flip], "pdf")


def _run_pdf_inline(operation: str, files: list[Path], params: dict) -> tuple[Path, list[str]]:
    result = pdf_tools.run(operation, files, **params)
    return result.output, result.warnings


def _strip_think(text: str) -> str:
    """Remove blocos de raciocínio, caso o modelo os escreva mesmo assim."""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
