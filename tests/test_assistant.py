"""Testes do Assistente sem o modelo de IA.

Um servidor falso responde com chamadas de ferramenta roteirizadas. Assim
dá para testar as regras garantidas por código (perguntar antes de
converter, botão converte direto, nada de arquivo inventado) em qualquer
máquina e em segundos.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from conversor.ai.analysis import analyze  # noqa: E402
from conversor.ai.assistant import APPEARANCE, FLOW, Assistant, Question, mode_question  # noqa: E402
from conversor.core import ConversionOptions, Format, Mode  # noqa: E402
import make_samples  # noqa: E402


class FakeServer:
    """Devolve, em ordem, as respostas roteirizadas da "IA"."""

    def __init__(self, replies: list[dict]) -> None:
        self.replies = list(replies)
        self.seen: list[list[dict]] = []

    def chat(self, messages, tools=None, on_text=None, **_kw):
        self.seen.append(list(messages))
        return self.replies.pop(0)


def call(name: str, **args) -> dict:
    return {"content": "", "tool_calls": [{"id": "c1", "name": name, "arguments": json.dumps(args)}]}


def say(text: str) -> dict:
    return {"content": text, "tool_calls": []}


@pytest.fixture()
def pptx(tmp_path: Path) -> Path:
    path = tmp_path / "aula.pptx"
    make_samples.make_pptx(path)
    return path


def make(replies, conversions):
    def run_conversion(src, target, options):
        conversions.append((src, target, options))
        out = src.with_suffix(target.extension)
        return out, []

    return Assistant(FakeServer(replies), run_conversion, ConversionOptions)


def collect():
    events = []
    return events, lambda kind, data: events.append((kind, data))


def test_asks_before_converting_when_there_are_choices(pptx: Path) -> None:
    conversions: list = []
    bot = make([call("converter", arquivo="aula.pptx", para="docx")], conversions)
    bot.attach(pptx)
    events, emit = collect()
    bot.send("converte pra word", emit)

    asks = [d for k, d in events if k == "ask"]
    assert conversions == []                       # não converteu sem perguntar
    assert len(asks) == 1 and asks[0].kind == "mode"
    assert asks[0].options[0].id == APPEARANCE     # recomendação vem primeiro
    assert "Recomendo" in asks[0].text

    # O clique no botão converte direto, sem nova ida à IA
    bot.answer(asks[0].options[1], asks[0], emit)
    assert len(conversions) == 1
    assert conversions[0][2].mode is Mode.STRUCTURAL
    assert any(k == "converted" for k, _ in events)


def test_user_words_skip_the_question(pptx: Path) -> None:
    conversions: list = []
    bot = make([call("converter", arquivo="aula.pptx", para="docx")], conversions)
    bot.attach(pptx)
    events, emit = collect()
    bot.send("quero em word, igualzinho ao original", emit)
    assert [k for k, _ in events if k == "ask"] == []
    assert conversions[0][1] is Format.DOCX and conversions[0][2].mode is Mode.VISUAL


def test_no_choice_needed_converts_directly(pptx: Path) -> None:
    conversions: list = []
    bot = make([call("converter", arquivo="aula.pptx", para="pdf")], conversions)
    bot.attach(pptx)
    events, emit = collect()
    bot.send("gera um pdf", emit)
    assert len(conversions) == 1 and conversions[0][1] is Format.PDF
    assert events[-1] == ("text_done", "Pronto! Converti aula.pptx para PDF.")


def test_without_attachment_asks_for_file() -> None:
    conversions: list = []
    bot = make([call("converter", arquivo="contrato.pdf", para="docx")], conversions)
    events, emit = collect()
    bot.send("converte meu contrato", emit)
    assert conversions == []
    assert any(k == "text_done" and "Anexe" in d for k, d in events)


def test_history_order_is_valid(pptx: Path) -> None:
    """Resultado da ferramenta logo depois da chamada; mensagem final depois."""
    bot = make([call("converter", arquivo="aula.pptx", para="pdf")], [])
    bot.attach(pptx)
    bot.send("pdf", collect()[1])
    roles = [m["role"] for m in bot.messages]
    assert roles == ["system", "user", "assistant", "tool", "assistant"]
    assert "Análise feita pelo programa" in bot.messages[1]["content"]


def test_free_question_goes_to_the_ai(pptx: Path) -> None:
    bot = make([say("Tem 3 slides.")], [])
    bot.attach(pptx)
    events, emit = collect()
    bot.send("quantos slides tem?", emit)
    assert ("text_done", "Tem 3 slides.") in events
    assert "Slides: 3" in bot.server.seen[0][-1]["content"]  # a IA recebeu a análise


def test_recommendations(tmp_path: Path, pptx: Path) -> None:
    docx = tmp_path / "relatorio.docx"
    make_samples.make_docx(docx)
    q = mode_question(analyze(docx), Format.PPTX)
    assert isinstance(q, Question) and q.options[0].id == FLOW  # tem títulos: slides de tópicos
    assert q.options[0].title == "Slides com tópicos"
    assert mode_question(analyze(pptx), Format.PDF) is None     # PDF não tem o que escolher
    report = analyze(tmp_path / "nao-existe.pdf")
    assert report.error


# --------------------------------------------------------------------------- #
# Juntar e sobrepor PDFs
# --------------------------------------------------------------------------- #
import pymupdf  # noqa: E402

from conversor.core import pdf_tools  # noqa: E402


def _pdf(path: Path, pages: int, text: str) -> Path:
    doc = pymupdf.open()
    for i in range(pages):
        doc.new_page().insert_text((72, 100), f"{text} {i + 1}", fontsize=20)
    doc.save(path)
    return path


@pytest.fixture()
def two_pdfs(tmp_path: Path) -> tuple[Path, Path]:
    return _pdf(tmp_path / "contrato.pdf", 3, "C"), _pdf(tmp_path / "anexo.pdf", 2, "A")


def make_pdf_bot(replies, runs):
    def run_pdf_tool(operation, files, params):
        runs.append((operation, [f.name for f in files], params))
        result = pdf_tools.run(operation, files, **params)
        return result.output, result.warnings

    return Assistant(FakeServer(replies), lambda *a: None, ConversionOptions, run_pdf_tool=run_pdf_tool)


def test_merge_asks_order_then_button_merges(two_pdfs) -> None:
    runs: list = []
    bot = make_pdf_bot([call("juntar_pdfs", arquivos=["contrato.pdf", "anexo.pdf"])], runs)
    for path in two_pdfs:
        bot.attach(path)
    events, emit = collect()
    bot.send("junta esses pdfs pra mim", emit)
    asks = [d for k, d in events if k == "ask"]
    assert runs == [] and len(asks) == 1 and asks[0].kind == "pdf"
    assert "A = contrato.pdf (3 pág.)" in asks[0].text
    assert [o.id for o in asks[0].options] == ["sequencia", "inverter", "intercalar"]

    bot.answer(asks[0].options[1], asks[0], emit)  # ordem inversa
    assert runs == [("juntar", ["anexo.pdf", "contrato.pdf"], {"order": "sequencia"})]
    assert any(k == "converted" for k, _ in events)
    assert events[-1][1].startswith("Pronto! Juntei anexo.pdf e contrato.pdf")
    assert "5 páginas" in events[-1][1]
    assert "contrato - juntado.pdf" not in bot.files and "anexo - juntado.pdf" in bot.files


def test_merge_follows_names_in_user_text(two_pdfs) -> None:
    runs: list = []
    bot = make_pdf_bot([call("juntar_pdfs", arquivos=["contrato.pdf", "anexo.pdf"])], runs)
    for path in two_pdfs:
        bot.attach(path)
    events, emit = collect()
    bot.send("junta o anexo e depois o contrato", emit)
    assert [k for k, _ in events if k == "ask"] == []  # a ordem já estava no pedido
    assert runs[0][1] == ["anexo.pdf", "contrato.pdf"]


def test_merge_custom_order_from_ai_and_typed(two_pdfs) -> None:
    runs: list = []
    bot = make_pdf_bot([call("juntar_pdfs", arquivos=["contrato.pdf", "anexo.pdf"], ordem="A1, B, A3")], runs)
    for path in two_pdfs:
        bot.attach(path)
    events, emit = collect()
    bot.send("quero a página 1 do contrato, o anexo e a página 3 do contrato", emit)
    assert runs[0][2] == {"order": "personalizada", "custom_order": "A1, B, A3"}
    with pymupdf.open(two_pdfs[0].parent / "contrato - juntado.pdf") as out:
        assert [p.get_text().strip() for p in out] == ["C 1", "A 1", "A 2", "C 3"]

    # Depois da pergunta, escrever a ordem junta direto, sem passar pela IA
    runs.clear()
    bot = make_pdf_bot([call("juntar_pdfs", arquivos=[])], runs)
    for path in two_pdfs:
        bot.attach(path)
    bot.send("juntar", emit)
    bot.send("B2, A1-2", emit)
    assert runs == [("juntar", ["contrato.pdf", "anexo.pdf"], {"order": "personalizada", "custom_order": "B2, A1-2"})]
    assert len(bot.server.seen) == 1  # a segunda mensagem não foi para a IA


def test_merge_invalid_order_goes_back_to_ai(two_pdfs) -> None:
    runs: list = []
    bot = make_pdf_bot([call("juntar_pdfs", arquivos=["contrato.pdf", "anexo.pdf"], ordem="A9"),
                        say("O contrato só tem 3 páginas.")], runs)
    for path in two_pdfs:
        bot.attach(path)
    events, emit = collect()
    bot.send("junta com a página 9", emit)
    assert runs == []
    assert "não existe" in bot.messages[-2]["content"]  # o erro foi para a IA explicar


def test_merge_needs_two_files(two_pdfs) -> None:
    runs: list = []
    bot = make_pdf_bot([call("juntar_pdfs", arquivos=["contrato.pdf"])], runs)
    bot.attach(two_pdfs[0])
    events, emit = collect()
    bot.send("junta", emit)
    assert runs == [] and any(k == "text_done" and "dois arquivos" in d for k, d in events)


def test_merge_converts_powerpoint_first(tmp_path: Path, pptx: Path, two_pdfs) -> None:
    """ "Quero o PDF e o PowerPoint num PDF só": converte, junta e não deixa o PDF intermediário."""
    runs: list = []
    converted: list[Path] = []

    def run_conversion(src, target, options):
        out = src.with_suffix(".pdf")
        _pdf(out, 2, "SLIDE")
        converted.append(out)
        return out, []

    def run_pdf_tool(operation, files, params):
        runs.append((operation, [f.name for f in files], params))
        result = pdf_tools.run(operation, files, **params)
        return result.output, result.warnings

    bot = Assistant(FakeServer([call("juntar_pdfs", arquivos=["contrato.pdf", "aula.pptx"])]),
                    run_conversion, ConversionOptions, run_pdf_tool=run_pdf_tool)
    bot.attach(two_pdfs[0])
    bot.attach(pptx)
    events, emit = collect()
    bot.send("junta o contrato e depois a aula num pdf só", emit)
    assert [d for k, d in events if k == "status"] == ["Convertendo aula.pptx para PDF…"]
    assert runs == [("juntar", ["contrato.pdf", "aula.pdf"], {"order": "sequencia"})]
    final = [d for k, d in events if k == "text_done"][-1]
    assert "Juntei contrato.pdf e aula.pptx" in final and "converti aula.pptx para PDF" in final
    assert not converted[0].exists()  # o PDF intermediário foi apagado


def test_typed_order_with_file_names(two_pdfs) -> None:
    runs: list = []
    bot = make_pdf_bot([call("juntar_pdfs", arquivos=["contrato.pdf", "anexo.pdf"])], runs)
    for path in two_pdfs:
        bot.attach(path)
    events, emit = collect()
    bot.send("mescla esses pdfs", emit)
    bot.send("contrato 1, anexo, contrato 2 até o fim", emit)
    assert runs == [("juntar", ["contrato.pdf", "anexo.pdf"],
                     {"order": "personalizada", "custom_order": "A 1, B, A 2-fim"})]


def test_overlay_asks_who_is_below(tmp_path: Path, two_pdfs) -> None:
    runs: list = []
    timbre = _pdf(tmp_path / "timbrado.pdf", 1, "T")
    bot = make_pdf_bot([call("sobrepor_pdfs", arquivos=["timbrado.pdf", "contrato.pdf"])], runs)
    bot.attach(two_pdfs[0])
    bot.attach(timbre)
    events, emit = collect()
    bot.send("coloca o timbrado em todas as páginas do contrato", emit)
    asks = [d for k, d in events if k == "ask"]
    assert len(asks) == 1 and asks[0].kind == "pdf"
    assert asks[0].options[0].title == "timbrado.pdf embaixo"
    assert "vai se repetir" in asks[0].text

    bot.answer(asks[0].options[0], asks[0], emit)
    assert runs == [("sobrepor", ["timbrado.pdf", "contrato.pdf"], {"repeat_single": True})]
    with pymupdf.open(tmp_path / "contrato - sobreposto.pdf") as out:
        assert out.page_count == 3
        assert all("T 1" in p.get_text() for p in out)


def test_overlay_recommends_scanned_below(tmp_path: Path, two_pdfs) -> None:
    src = pymupdf.open(two_pdfs[1])
    scan = pymupdf.open()
    for page in src:
        scan.new_page().insert_image(page.rect, stream=page.get_pixmap(dpi=40).tobytes("png"))
    scan.save(tmp_path / "escaneado.pdf")
    bot = make_pdf_bot([call("sobrepor_pdfs", arquivos=["contrato.pdf", "escaneado.pdf"])], [])
    bot.attach(two_pdfs[0])
    bot.attach(tmp_path / "escaneado.pdf")
    events, emit = collect()
    bot.send("sobrepõe", emit)
    ask = next(d for k, d in events if k == "ask")
    assert ask.options[0].title == "escaneado.pdf embaixo"
    assert "escaneado" in ask.text
