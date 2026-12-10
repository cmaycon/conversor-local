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
