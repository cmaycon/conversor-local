"""Análise de um arquivo para o Assistente.

É código comum, sem IA: mede o que dá para medir (páginas, texto, imagens,
fontes, se é escaneado, se é muito diagramado) e entrega à IA um resumo com
fatos. Assim o modelo de linguagem decide com base no arquivo real, e não em
suposições.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..core.converters import ocr
from ..core.formats import Format, UnsupportedFormatError

SAMPLE_CHARS = 600


@dataclass
class FileReport:
    path: Path
    format: Format | None
    size_bytes: int
    facts: dict[str, object] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)  # observações que mudam a escolha
    sample: str = ""                                  # começo do texto, para dar contexto
    flags: dict[str, bool] = field(default_factory=dict)  # usado nas recomendações
    error: str = ""

    def to_prompt(self) -> str:
        """Resumo em texto, no formato que vai para a IA."""
        lines = [f"Arquivo: {self.path.name}"]
        if self.error:
            lines.append(f"Problema: {self.error}")
            return "\n".join(lines)
        lines.append(f"Formato: {self.format.label}  |  Tamanho: {self.size_bytes / 1024:.0f} KB")
        lines += [f"- {key}: {value}" for key, value in self.facts.items()]
        lines += [f"- Observação: {note}" for note in self.notes]
        if self.sample:
            lines.append(f'Começo do texto: "{self.sample}"')
        return "\n".join(lines)


def _clip(text: str) -> str:
    text = re.sub(r"[.…_·]{4,}", " … ", text)  # pontilhados de sumário
    text = " ".join(text.split())
    return text[:SAMPLE_CHARS] + ("…" if len(text) > SAMPLE_CHARS else "")


def _yes(value: bool) -> str:
    return "sim" if value else "não"


def _analyze_pdf(report: FileReport) -> None:
    from ..core.converters.common import open_pdf, text_coverage
    from ..core.converters.pdf_layout import font_name, resolve_font

    doc = open_pdf(report.path)
    try:
        first = doc[0].rect
        coverage = text_coverage(doc)
        sample_pages = range(min(doc.page_count, 10))  # PDFs grandes: amostra basta
        images = drawings = blocks = 0
        missing: set[str] = set()
        text = ""
        for i in sample_pages:
            page = doc[i]
            images += len(page.get_images(full=False))
            drawings += len(page.get_drawings())
            blocks += len(page.get_text("blocks"))
            if len(text) < SAMPLE_CHARS * 2:
                text += page.get_text("text") + " "
            for font in page.get_fonts():
                name = font_name(font[3])
                if resolve_font(name)[1]:
                    missing.add(name)
        n = len(sample_pages)
        designed = drawings / n > 25 or images / n >= 2
        report.flags.update(designed=designed, scanned=coverage == 0, partly_scanned=0 < coverage < 0.5)

        report.facts.update({
            "Páginas": doc.page_count,
            "Orientação": "paisagem" if first.width > first.height else "retrato",
            "Tem texto selecionável": f"{coverage:.0%} das páginas",
            "Imagens por página (média)": round(images / n, 1),
            "Formas desenhadas por página (média)": round(drawings / n),
            "Diagramação": "elaborada (caixas, cores, ícones)" if designed else "simples (texto corrido)",
        })
        if coverage < 0.5:
            which = ("o PDF é escaneado (as páginas são só imagens)" if coverage == 0
                     else "várias páginas são escaneadas")
            if ocr.is_available():
                report.notes.append(
                    f"{which}. O programa lê o texto por OCR na conversão (alguns segundos por "
                    "página); o texto lido pode ter pequenos erros."
                )
            else:
                report.notes.append(
                    f"{which}. O OCR não está instalado (scripts\\setup_ocr.ps1), então o texto "
                    "dessas páginas não ficará editável."
                )
        if designed:
            report.notes.append(
                "por ser bem diagramado, em Word o modo 'aparencia' fica fiel; o modo "
                "'texto_corrido' pode sair desalinhado."
            )
        if missing:
            report.notes.append(
                "fontes que não estão instaladas e serão trocadas por parecidas: "
                + ", ".join(sorted(missing))
            )
        report.sample = _clip(text)
    finally:
        doc.close()


def _analyze_docx(report: FileReport) -> None:
    from docx import Document

    doc = Document(str(report.path))
    paragraphs = [p for p in doc.paragraphs if p.text.strip()]
    headings = [p for p in paragraphs if p.style is not None and p.style.name.lower().startswith(("heading", "título", "title"))]
    words = sum(len(p.text.split()) for p in paragraphs)
    report.flags.update(has_headings=bool(headings))
    report.facts.update({
        "Parágrafos com texto": len(paragraphs),
        "Títulos (estilos de título)": len(headings),
        "Tabelas": len(doc.tables),
        "Imagens": len(doc.inline_shapes),
        "Palavras (aprox.)": words,
    })
    if not headings:
        report.notes.append(
            "o documento não usa estilos de título; no modo 'texto_corrido' para PowerPoint os "
            "slides ficam menos organizados."
        )
    report.sample = _clip(" ".join(p.text for p in paragraphs[:15]))


def _analyze_pptx(report: FileReport) -> None:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    prs = Presentation(str(report.path))
    slides = list(prs.slides)
    pictures = tables = charts = words = titled = 0
    texts: list[str] = []
    for slide in slides:
        if slide.shapes.title is not None and slide.shapes.title.has_text_frame and slide.shapes.title.text_frame.text.strip():
            titled += 1
        for shape in slide.shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pictures += 1
            if getattr(shape, "has_table", False) and shape.has_table:
                tables += 1
            if getattr(shape, "has_chart", False) and shape.has_chart:
                charts += 1
            if shape.has_text_frame:
                text = shape.text_frame.text.strip()
                words += len(text.split())
                if text and len(" ".join(texts)) < SAMPLE_CHARS * 2:
                    texts.append(text)
    wide = prs.slide_width > prs.slide_height
    report.flags.update(charts=bool(charts), few_titles=bool(slides) and titled < len(slides) / 2)
    report.facts.update({
        "Slides": len(slides),
        "Formato do slide": "paisagem" if wide else "retrato",
        "Slides com título": f"{titled} de {len(slides)}",
        "Imagens": pictures,
        "Tabelas": tables,
        "Gráficos": charts,
        "Palavras (aprox.)": words,
    })
    if charts:
        report.notes.append("gráficos só são mantidos no modo 'aparencia'.")
    if slides and titled < len(slides) / 2:
        report.notes.append(
            "muitos slides não têm título; no modo 'texto_corrido' o programa usa o primeiro "
            "texto curto de cada slide como título."
        )
    report.sample = _clip(" | ".join(texts))


def analyze(path: Path) -> FileReport:
    path = Path(path)
    try:
        fmt = Format.from_path(path)
    except UnsupportedFormatError as exc:
        return FileReport(path, None, 0, error=str(exc))
    report = FileReport(path, fmt, path.stat().st_size if path.exists() else 0)
    if not path.is_file():
        report.error = "o arquivo não foi encontrado."
        return report
    try:
        {Format.PDF: _analyze_pdf, Format.DOCX: _analyze_docx, Format.PPTX: _analyze_pptx}[fmt](report)
    except Exception as exc:  # arquivo corrompido, protegido etc.
        report.error = f"não foi possível ler o arquivo ({exc})."
    return report
