"""Testes do motor de conversão.

Os testes que dependem do LibreOffice ou do Microsoft Office são pulados
quando o motor não está disponível na máquina.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pymupdf
import pytest
from docx import Document
from pptx import Presentation

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from conversor.core import (  # noqa: E402
    ConversionError,
    ConversionOptions,
    Engine,
    Format,
    Mode,
    convert,
    output_path,
)
from conversor.core.converters import ocr  # noqa: E402
from conversor.core.engines import libreoffice, msoffice  # noqa: E402
import make_samples  # noqa: E402

ENGINES = [
    pytest.param(Engine.LIBREOFFICE, marks=pytest.mark.skipif(
        not libreoffice.is_available(), reason="LibreOffice não encontrado")),
    pytest.param(Engine.MSOFFICE, marks=pytest.mark.skipif(
        not msoffice.is_available(), reason="Microsoft Office não instalado")),
]


@pytest.fixture()
def samples(tmp_path: Path) -> Path:
    make_samples.make_docx(tmp_path / "exemplo.docx")
    make_samples.make_pptx(tmp_path / "exemplo.pptx")

    pdf = pymupdf.open()
    for n in range(2):
        page = pdf.new_page()
        page.insert_text((72, 80), f"Título da página {n + 1}", fontsize=20)
        page.insert_text((72, 120), "Texto com acentuação: ação, você.", fontsize=12)
    pdf.save(tmp_path / "texto.pdf")
    return tmp_path


def test_output_path_never_overwrites(tmp_path: Path) -> None:
    src = tmp_path / "a.pdf"
    src.write_bytes(b"")
    assert output_path(src, Format.DOCX).name == "a.docx"
    (tmp_path / "a.docx").write_bytes(b"x")
    assert output_path(src, Format.DOCX).name == "a (1).docx"


def test_rejects_unknown_format(tmp_path: Path) -> None:
    src = tmp_path / "planilha.xlsx"
    src.write_bytes(b"")
    with pytest.raises(ConversionError):
        convert(src, Format.PDF)


def test_corrupt_pdf_gives_friendly_error(tmp_path: Path) -> None:
    src = tmp_path / "ruim.pdf"
    src.write_text("não é pdf")
    with pytest.raises(ConversionError, match="corrompido"):
        convert(src, Format.DOCX)
    assert not (tmp_path / "ruim.docx").exists()  # nada pela metade


TXBX = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}txbx"
W_T = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"


def text_box_texts(doc) -> list[str]:
    """Textos das caixas de texto flutuantes (modo "manter a aparência")."""
    return ["".join(t.text for t in box.iter(W_T)) for box in doc.element.body.iter(TXBX)]


def test_pdf_to_docx_structural(samples: Path) -> None:
    result = convert(samples / "texto.pdf", Format.DOCX, ConversionOptions(mode=Mode.STRUCTURAL))
    text = "\n".join(p.text for p in Document(str(result.output)).paragraphs)
    assert "Título da página 1" in text
    assert "ação" in text


@pytest.mark.parametrize("editable", [True, False])
def test_pdf_to_docx_visual(samples: Path, editable: bool) -> None:
    options = ConversionOptions(mode=Mode.VISUAL, editable_text=editable)
    result = convert(samples / "texto.pdf", Format.DOCX, options)
    doc = Document(str(result.output))
    assert len(doc.sections) == 2  # uma seção (página) por página do PDF
    assert abs(doc.sections[0].page_width.pt - 595) < 1  # mesmo tamanho (A4)
    assert all(s.left_margin == 0 for s in doc.sections)
    texts = text_box_texts(doc)
    if editable:
        assert "Título da página 1" in texts
        assert any("ação, você" in t for t in texts)
    else:
        assert texts == []


needs_ocr = pytest.mark.skipif(not ocr.is_available(), reason="idiomas do OCR não instalados")


@pytest.fixture()
def scanned_pdf(samples: Path) -> Path:
    """O texto.pdf "escaneado": cada página vira só uma imagem."""
    src = pymupdf.open(samples / "texto.pdf")
    out = pymupdf.open()
    for page in src:
        png = page.get_pixmap(dpi=200).tobytes("png")
        out.new_page(width=page.rect.width, height=page.rect.height).insert_image(page.rect, stream=png)
    out.save(samples / "escaneado.pdf")
    return samples / "escaneado.pdf"


@needs_ocr
def test_ocr_visual(scanned_pdf: Path) -> None:
    result = convert(scanned_pdf, Format.DOCX, ConversionOptions(mode=Mode.VISUAL))
    texts = " ".join(text_box_texts(Document(str(result.output))))
    assert "Título da página 1" in texts
    assert "acentuação" in texts
    assert any("OCR" in w for w in result.warnings)


@needs_ocr
def test_ocr_flow(scanned_pdf: Path) -> None:
    result = convert(scanned_pdf, Format.DOCX, ConversionOptions(mode=Mode.STRUCTURAL))
    text = "\n".join(p.text for p in Document(str(result.output)).paragraphs)
    assert "Título da página 2" in text
    assert "acentuação" in text
    assert not list(scanned_pdf.parent.glob("*.ocr-tmp.pdf"))  # sem sobras


def test_ocr_off_keeps_image(scanned_pdf: Path) -> None:
    options = ConversionOptions(mode=Mode.VISUAL, ocr=False)
    result = convert(scanned_pdf, Format.DOCX, options)
    assert text_box_texts(Document(str(result.output))) == []
    assert any("escaneado" in w for w in result.warnings)


@pytest.mark.parametrize("editable", [True, False])
def test_pdf_to_pptx(samples: Path, editable: bool) -> None:
    options = ConversionOptions(editable_text=editable)
    result = convert(samples / "texto.pdf", Format.PPTX, options)
    prs = Presentation(str(result.output))
    assert len(prs.slides) == 2
    texts = [s.text_frame.text for s in prs.slides[0].shapes if s.has_text_frame]
    if editable:
        assert any("Título da página 1" in t for t in texts)
    else:
        assert texts == []


def test_docx_to_pptx_structural(samples: Path) -> None:
    options = ConversionOptions(mode=Mode.STRUCTURAL)
    result = convert(samples / "exemplo.docx", Format.PPTX, options)
    prs = Presentation(str(result.output))
    titles = [s.shapes.title.text for s in prs.slides if s.shapes.title is not None]
    assert titles[0] == "Relatório de Exemplo"
    assert "Introdução" in titles
    assert any(t.startswith("Conclusão") for t in titles)
    assert any(sh.has_table for s in prs.slides for sh in s.shapes if hasattr(sh, "has_table"))


def test_pptx_to_docx_structural(samples: Path) -> None:
    options = ConversionOptions(mode=Mode.STRUCTURAL)
    result = convert(samples / "exemplo.pptx", Format.DOCX, options)
    doc = Document(str(result.output))
    headings = [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")]
    assert headings == ["Apresentação de Exemplo", "Tópicos", "Tabela e imagem"]
    body = "\n".join(p.text for p in doc.paragraphs)
    assert body.count("Apresentação de Exemplo") == 1  # título não se repete
    assert "Lembrar de falar sobre os tópicos." in body
    assert len(doc.tables) == 1
    assert len(doc.inline_shapes) == 1


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("name", ["exemplo.docx", "exemplo.pptx"])
def test_office_to_pdf(samples: Path, engine: Engine, name: str) -> None:
    result = convert(samples / name, Format.PDF, ConversionOptions(engine=engine))
    with pymupdf.open(result.output) as pdf:
        assert pdf.page_count >= 1


@pytest.mark.parametrize("engine", ENGINES)
def test_visual_modes(samples: Path, engine: Engine) -> None:
    options = ConversionOptions(engine=engine, mode=Mode.VISUAL)
    pptx = convert(samples / "exemplo.docx", Format.PPTX, options)
    assert len(Presentation(str(pptx.output)).slides) >= 1
    docx = Document(str(convert(samples / "exemplo.pptx", Format.DOCX, options).output))
    assert len(docx.sections) == 3  # um slide por página
    assert docx.sections[0].page_width > docx.sections[0].page_height  # slide deitado
    assert any("Apresentação de Exemplo" in t for t in text_box_texts(docx))
