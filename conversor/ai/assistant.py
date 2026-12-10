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

from ..core import ConversionOptions, Format, Mode, has_modes, uses_engine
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
Ainda não sabe: juntar ou dividir arquivos, traduzir, \
resumir ou mudar o conteúdo. Se pedirem, diga com honestidade que ainda não dá e ofereça o \
que dá.

Como trabalhar:
1. Quando o usuário anexa um arquivo, você recebe uma análise com fatos sobre ele.
2. Se ele pedir uma conversão, chame "converter" na hora. Não pergunte como ele quer: o \
programa pergunta sozinho quando precisa, com botões. Só preencha "modo" se o usuário disse: \
"igual", "igualzinho", "mesma cara" ou "fiel" = aparencia; "texto corrido", "só o texto" ou \
"em tópicos" = texto_corrido.
3. Se faltar o arquivo, peça para anexar. Se não der para saber o formato de destino, chame \
"perguntar" com as opções de formato.
4. Para dúvidas sobre o arquivo ou sobre o programa, responda em poucas frases, só com o que está na análise ou nesta conversa. Se não souber, diga que não sabe.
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


@dataclass
class Option:
    id: str
    title: str
    description: str = ""


@dataclass
class Question:
    text: str
    options: list[Option]
    kind: str = "text"  # "mode": escolha de como converter; "text": resposta vira mensagem


@dataclass
class _Request:
    report: FileReport
    target: Format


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
    _new_reports: list[FileReport] = field(default_factory=list)
    _last_user_text: str = ""
    _deferred: list[dict] = field(default_factory=list)  # entra no histórico depois do resultado da ferramenta

    def __post_init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        self.files = {}
        self.pending = None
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


def _strip_think(text: str) -> str:
    """Remove blocos de raciocínio, caso o modelo os escreva mesmo assim."""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
