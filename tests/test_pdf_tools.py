"""Testes de juntar e sobrepor PDFs."""

from __future__ import annotations

import sys
from pathlib import Path

import pymupdf
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from conversor.core import ConversionError, pdf_tools  # noqa: E402
from conversor.core.pdf_tools import (  # noqa: E402
    CUSTOM,
    INTERLEAVE,
    MERGE,
    OVERLAY,
    describe_order,
    interleave_order,
    parse_page_order,
    run,
)


def make_pdf(path: Path, pages: int, text: str, size=(595, 842), y: int = 100) -> Path:
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page(width=size[0], height=size[1])
        page.insert_text((72, y), f"{text} {i + 1}", fontsize=20)
    doc.save(path)
    return path


def texts(path: Path) -> list[str]:
    with pymupdf.open(path) as doc:
        return [" | ".join(page.get_text().split("\n")).strip(" |") for page in doc]


@pytest.fixture()
def pdfs(tmp_path: Path) -> tuple[Path, Path]:
    return make_pdf(tmp_path / "a.pdf", 3, "A"), make_pdf(tmp_path / "b.pdf", 2, "B", y=300)


# ----------------------------------------------------------------- ordem
@pytest.mark.parametrize("spec, expected", [
    ("A1-3, B, A4-fim", "A1-3, B1-3, A4-5"),
    ("B fim-1", "B3, B2, B1"),
    ("b2 a 3; A", "B2-3, A1-5"),
    ("A4-", "A4-5"),
    ("A última", "A5"),
])
def test_parse_page_order(spec: str, expected: str) -> None:
    assert describe_order(parse_page_order(spec, [5, 3])) == expected


def test_single_file_needs_no_letter() -> None:
    assert parse_page_order("1-2, fim", [4]) == [(0, 0), (0, 1), (0, 3)]


@pytest.mark.parametrize("spec, message", [
    ("C1", "Não há arquivo C"),
    ("1-2", "letra"),
    ("A9", "não existe"),
    ("", "vazia"),
])
def test_parse_page_order_errors(spec: str, message: str) -> None:
    with pytest.raises(ConversionError, match=message):
        parse_page_order(spec, [5, 3])


def test_interleave_continues_when_one_file_ends() -> None:
    assert describe_order(interleave_order([3, 1])) == "A1, B1, A2-3"


def test_letters() -> None:
    assert [pdf_tools.letter(i) for i in (0, 1, 25, 26)] == ["A", "B", "Z", "AA"]


# ----------------------------------------------------------------- juntar
def test_merge_sequence(pdfs) -> None:
    result = run(MERGE, list(pdfs))
    assert result.output.name == "a - juntado.pdf"
    assert texts(result.output) == ["A 1", "A 2", "A 3", "B 1", "B 2"]
    assert run(MERGE, list(pdfs)).output.name == "a - juntado (1).pdf"  # não sobrescreve


def test_merge_interleave(pdfs) -> None:
    result = run(MERGE, list(pdfs), order=INTERLEAVE)
    assert texts(result.output) == ["A 1", "B 1", "A 2", "B 2", "A 3"]


def test_merge_custom(pdfs) -> None:
    result = run(MERGE, list(pdfs), order=CUSTOM, custom_order="B fim-1, A2")
    assert texts(result.output) == ["B 2", "B 1", "A 2"]
    assert result.pages == 3


def test_merge_keeps_rotation(tmp_path: Path, pdfs) -> None:
    doc = pymupdf.open(pdfs[1])
    doc[0].set_rotation(90)
    doc.save(tmp_path / "girado.pdf")
    result = run(MERGE, [pdfs[0], tmp_path / "girado.pdf"])
    with pymupdf.open(result.output) as out:
        assert out[3].rotation == 90


def test_merge_errors(tmp_path: Path, pdfs) -> None:
    with pytest.raises(ConversionError, match="dois PDFs"):
        run(MERGE, [pdfs[0]])
    (tmp_path / "ruim.pdf").write_text("não é pdf")
    with pytest.raises(ConversionError, match="ruim.pdf"):
        run(MERGE, [pdfs[0], tmp_path / "ruim.pdf"])
    with pytest.raises(ConversionError, match="não existe"):
        run(MERGE, list(pdfs), order=CUSTOM, custom_order="A9")
    assert not list(tmp_path.glob("* - juntado*"))  # nada pela metade


# ----------------------------------------------------------------- sobrepor
def test_overlay_page_by_page(pdfs) -> None:
    result = run(OVERLAY, list(pdfs))
    assert texts(result.output) == ["A 1 | B 1", "A 2 | B 2", "A 3"]
    assert any("Nem todos" in w for w in result.warnings)


def test_overlay_letterhead_repeats(tmp_path: Path, pdfs) -> None:
    timbre = make_pdf(tmp_path / "timbre.pdf", 1, "TIMBRE", y=40)
    result = run(OVERLAY, [timbre, pdfs[0]])
    assert result.output.name == "a - sobreposto.pdf"  # nome do documento, não do timbre
    assert texts(result.output) == ["TIMBRE 1 | A 1", "TIMBRE 1 | A 2", "TIMBRE 1 | A 3"]
    assert result.warnings == []

    once = run(OVERLAY, [timbre, pdfs[0]], repeat_single=False)
    assert texts(once.output) == ["TIMBRE 1 | A 1", "A 2", "A 3"]


def test_overlay_respects_rotation_and_size(tmp_path: Path, pdfs) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "GIRADA", fontsize=20)
    page.set_rotation(90)
    doc.save(tmp_path / "girada.pdf")
    landscape = make_pdf(tmp_path / "paisagem.pdf", 1, "P", size=(842, 595))
    result = run(OVERLAY, [landscape, tmp_path / "girada.pdf"])
    with pymupdf.open(result.output) as out:
        assert out[0].rect.width > out[0].rect.height  # tamanho do primeiro
        words = {w[4]: w for w in out[0].get_text("words")}
        x0, y0, x1, y1 = words["GIRADA"][:4]
        assert y1 - y0 > x1 - x0  # o texto continua na vertical, como na tela
    assert result.warnings == []


def test_overlay_warns_about_opaque_layer(tmp_path: Path, pdfs) -> None:
    src = pymupdf.open(pdfs[1])
    scan = pymupdf.open()
    for page in src:
        new = scan.new_page(width=page.rect.width, height=page.rect.height)
        new.insert_image(new.rect, stream=page.get_pixmap(dpi=50).tobytes("png"))
    scan.save(tmp_path / "scan.pdf")
    result = run(OVERLAY, [pdfs[0], tmp_path / "scan.pdf"])
    assert any("scan.pdf" in w and "esconde" in w for w in result.warnings)
    assert not any("esconde" in w for w in run(OVERLAY, [tmp_path / "scan.pdf", pdfs[0]]).warnings)


def test_overlay_keeps_filled_form_fields(tmp_path: Path, pdfs) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    widget.field_name = "nome"
    widget.rect = pymupdf.Rect(72, 300, 300, 330)
    widget.field_value = "Maria Preenchida"
    page.add_widget(widget)
    doc.save(tmp_path / "formulario.pdf")
    result = run(OVERLAY, [pdfs[0], tmp_path / "formulario.pdf"])
    assert "Maria Preenchida" in texts(result.output)[0]
    assert "Maria Preenchida" in "".join(texts(tmp_path / "formulario.pdf"))  # original intacto
