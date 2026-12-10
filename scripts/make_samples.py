"""Gera arquivos de exemplo (DOCX e PPTX) em samples/ para testes manuais e automáticos.

    python scripts/make_samples.py [pasta]
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

from docx import Document
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.util import Inches, Pt


def _image() -> bytes:
    img = Image.new("RGB", (640, 360), (37, 99, 235))
    draw = ImageDraw.Draw(img)
    draw.ellipse((220, 80, 420, 280), fill=(250, 204, 21))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def make_docx(path: Path) -> None:
    doc = Document()
    doc.add_heading("Relatório de Exemplo", level=0)
    doc.add_paragraph("Conversor local — documento de teste", style="Subtitle")
    doc.add_heading("Introdução", level=1)
    p = doc.add_paragraph("Este documento tem ")
    p.add_run("negrito").bold = True
    p.add_run(", ")
    p.add_run("itálico").italic = True
    p.add_run(" e acentuação: ação, coração, pé, você.")
    doc.add_paragraph("Primeiro item da lista", style="List Bullet")
    doc.add_paragraph("Segundo item da lista", style="List Bullet")
    doc.add_paragraph("Subitem", style="List Bullet 2")
    doc.add_heading("Resultados", level=1)
    doc.add_heading("Tabela de vendas", level=2)
    table = doc.add_table(rows=4, cols=3)
    table.style = "Table Grid"
    for r, row in enumerate([["Mês", "Vendas", "Meta"], ["Jan", "120", "100"],
                             ["Fev", "95", "100"], ["Mar", "140", "110"]]):
        for c, value in enumerate(row):
            table.cell(r, c).text = value
    doc.add_heading("Imagem", level=2)
    doc.add_picture(io.BytesIO(_image()), width=Inches(4))
    doc.add_heading("Conclusão", level=1)
    for i in range(1, 10):
        doc.add_paragraph(f"Parágrafo de conclusão número {i}, com texto suficiente para "
                          "testar a divisão automática de slides longos.")
    doc.save(path)


def make_pptx(path: Path) -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Apresentação de Exemplo"
    slide.placeholders[1].text = "Conversor local"

    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Tópicos"
    tf = slide.placeholders[1].text_frame
    tf.text = "Primeiro tópico"
    for text, level in [("Detalhe do primeiro", 1), ("Segundo tópico", 0), ("Acentuação: ção, é", 0)]:
        para = tf.add_paragraph()
        para.text, para.level = text, level
    slide.notes_slide.notes_text_frame.text = "Lembrar de falar sobre os tópicos."

    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = "Tabela e imagem"
    shape = slide.shapes.add_table(3, 2, Inches(0.5), Inches(1.8), Inches(4), Inches(1.5))
    for r, row in enumerate([["Item", "Valor"], ["A", "10"], ["B", "20"]]):
        for c, value in enumerate(row):
            shape.table.cell(r, c).text = value
    slide.shapes.add_picture(io.BytesIO(_image()), Inches(5), Inches(1.8), width=Inches(4.5))
    box = slide.shapes.add_textbox(Inches(0.5), Inches(5.5), Inches(9), Inches(1))
    box.text_frame.text = "Caixa de texto solta"
    box.text_frame.paragraphs[0].runs[0].font.size = Pt(20)
    prs.save(path)


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "samples"
    out.mkdir(parents=True, exist_ok=True)
    make_docx(out / "exemplo.docx")
    make_pptx(out / "exemplo.pptx")
    print(f"Exemplos gerados em {out}")


if __name__ == "__main__":
    main()
