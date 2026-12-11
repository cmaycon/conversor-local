"""Ferramentas de PDF: juntar e sobrepor.

Juntar: as páginas de vários PDFs viram um só arquivo, na ordem escolhida.
A ordem pode ser "um arquivo depois do outro", "intercalada" (A1, B1, A2,
B2…, útil para frente e verso escaneados separados) ou personalizada, com
cada arquivo identificado por uma letra na ordem da lista:

    "A1-3, B, A4-fim"   -> páginas 1 a 3 do A, todas do B, da 4 ao fim do A
    "B fim-1"           -> o B de trás para frente

Sobrepor: as páginas de mesmo número são empilhadas numa só. O primeiro
arquivo é a camada de baixo; cada arquivo seguinte vai por cima. Um arquivo
de uma página só (um papel timbrado, um carimbo, uma marca d'água) pode ser
repetido em todas as páginas.
"""

from __future__ import annotations

import os
import re
import shutil
import string
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from .converters.common import Progress, no_progress, open_pdf
from .formats import ConversionError

MERGE, OVERLAY = "juntar", "sobrepor"
SEQUENCE, INTERLEAVE, CUSTOM = "sequencia", "intercalar", "personalizada"

LETTERS = string.ascii_uppercase


@dataclass
class PdfToolResult:
    output: Path
    pages: int
    warnings: list[str] = field(default_factory=list)


def letter(index: int) -> str:
    """Letra que identifica o arquivo na ordem personalizada (A, B, …, Z, AA…)."""
    name = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        name = LETTERS[rest] + name
    return name


def _letter_index(name: str) -> int:
    index = 0
    for ch in name.upper():
        index = index * 26 + LETTERS.index(ch) + 1
    return index - 1


# --------------------------------------------------------------------------- #
# Ordem das páginas
# --------------------------------------------------------------------------- #
_END_WORDS = {"fim", "final", "ultima", "última", "ult", "últ", "end", "last"}
# Letra do arquivo: 1 ou 2 letras que não continuam numa palavra ("fim" não é arquivo)
_FILE = re.compile(r"^([A-Za-z]{1,2})(?![^\W\d_])\s*:?\s*(.*)$")
# Páginas: "3", "2-5", "4-fim", "4-", "fim-1", "2 a 5", "2 até 5"
_RANGE = re.compile(r"^(\d+|[^\W\d_]+)\s*(?:(?:-|–|\ba\b|at[ée])\s*(\d+|[^\W\d_]+)?)?$", re.I)


def _page_number(text: str, count: int, token: str) -> int:
    if text.isdigit():
        number = int(text)
        if not 1 <= number <= count:
            raise ConversionError(
                f"A página {number} não existe (em \"{token}\"): o arquivo tem {count} página"
                + ("s." if count != 1 else ".")
            )
        return number - 1
    if text.lower() in _END_WORDS:
        return count - 1
    raise ConversionError(f"Não entendi \"{token}\" na ordem das páginas. Exemplo: A1-3, B, A4-fim")


def parse_page_order(spec: str, page_counts: list[int]) -> list[tuple[int, int]]:
    """Converte a ordem escrita pelo usuário em [(arquivo, página)], tudo a partir de 0.

    Cada trecho (separado por vírgula ou ponto e vírgula) é a letra do arquivo
    e, opcionalmente, as páginas: "A", "A3", "A2-5", "A4-fim", "B fim-1". Com
    um arquivo só, a letra pode ser omitida: "1-3, 5".
    """
    order: list[tuple[int, int]] = []
    tokens = [t.strip() for t in re.split(r"[,;\n]+", spec or "") if t.strip()]
    if not tokens:
        raise ConversionError("A ordem das páginas está vazia.")
    for token in tokens:
        match = _FILE.match(token)
        if match:
            index, pages = _letter_index(match[1]), match[2].strip()
            if index >= len(page_counts):
                raise ConversionError(
                    f"Não há arquivo {match[1].upper()} (os arquivos são "
                    f"{', '.join(letter(i) for i in range(len(page_counts)))})."
                )
        elif len(page_counts) == 1:
            index, pages = 0, token
        else:
            raise ConversionError(
                f"Em \"{token}\", diga de qual arquivo são as páginas, com a letra dele (A, B, C…)."
            )
        count = page_counts[index]
        if not pages:
            first, last = 0, count - 1  # "B": o arquivo inteiro
        else:
            rng = _RANGE.match(pages)
            if not rng:
                raise ConversionError(f"Não entendi \"{token}\" na ordem das páginas. Exemplo: A1-3, B, A4-fim")
            first = _page_number(rng[1], count, token)
            has_dash = rng.end(1) < len(pages)
            last = (_page_number(rng[2], count, token) if rng[2] else count - 1) if has_dash else first
        step = 1 if last >= first else -1
        order.extend((index, p) for p in range(first, last + step, step))
    return order


def sequence_order(page_counts: list[int]) -> list[tuple[int, int]]:
    return [(f, p) for f, count in enumerate(page_counts) for p in range(count)]


def interleave_order(page_counts: list[int]) -> list[tuple[int, int]]:
    """A1, B1, C1, A2, B2, C2… Quando um arquivo acaba, os outros seguem."""
    return [(f, p) for p in range(max(page_counts)) for f, count in enumerate(page_counts) if p < count]


def describe_order(order: list[tuple[int, int]]) -> str:
    """Resumo legível de uma ordem, agrupando páginas seguidas: "A1-3, B1-2, A4"."""
    parts: list[str] = []
    i = 0
    while i < len(order):
        f, start = order[i]
        j = i
        while j + 1 < len(order) and order[j + 1][0] == f and order[j + 1][1] == order[j][1] + 1:
            j += 1
        end = order[j][1]
        parts.append(f"{letter(f)}{start + 1}" + (f"-{end + 1}" if end != start else ""))
        i = j + 1
    return ", ".join(parts)


# --------------------------------------------------------------------------- #
# Execução
# --------------------------------------------------------------------------- #
def _open_all(files: list[Path]) -> list[pymupdf.Document]:
    docs: list[pymupdf.Document] = []
    try:
        for path in files:
            if not path.is_file():
                raise ConversionError(f"Arquivo não encontrado: {path.name}")
            if path.suffix.lower() != ".pdf":
                raise ConversionError(f"{path.name} não é um PDF. Converta-o para PDF antes.")
            try:
                docs.append(open_pdf(path))
            except ConversionError as exc:
                raise ConversionError(f"{path.name}: {exc}") from None
    except Exception:
        for doc in docs:
            doc.close()
        raise
    return docs


def output_name(name_from: Path, operation: str, out_dir: Path | None = None) -> Path:
    """'contrato - juntado.pdf', 'contrato - juntado (1).pdf'… sem sobrescrever nada."""
    folder = out_dir or name_from.parent
    suffix = {MERGE: "juntado", OVERLAY: "sobreposto"}[operation]
    stem = f"{name_from.stem} - {suffix}"
    candidate = folder / f"{stem}.pdf"
    n = 1
    while candidate.exists():
        candidate = folder / f"{stem} ({n}).pdf"
        n += 1
    return candidate


def _merge(docs: list[pymupdf.Document], out: pymupdf.Document, order: list[tuple[int, int]],
           progress: Progress) -> None:
    # Páginas seguidas do mesmo arquivo vão num bloco só: mantém os links internos
    i = 0
    while i < len(order):
        f, start = order[i]
        j = i
        while j + 1 < len(order) and order[j + 1][0] == f and order[j + 1][1] == order[j][1] + 1:
            j += 1
        progress(i / len(order), f"Juntando páginas ({i + 1} de {len(order)})")
        out.insert_pdf(docs[f], from_page=start, to_page=order[j][1])
        i = j + 1


def _covers_page(page: pymupdf.Page) -> bool:
    """Se a página tem uma imagem que cobre quase tudo (ex.: página escaneada)."""
    area = abs(page.rect)
    if not area:
        return False
    for info in page.get_image_info():
        if abs(pymupdf.Rect(info["bbox"]) & page.rect) >= 0.85 * area:
            return True
    return False


def _overlay(docs: list[pymupdf.Document], files: list[Path], out: pymupdf.Document,
             repeat_single: bool, progress: Progress) -> list[str]:
    warnings: list[str] = []
    counts = [d.page_count for d in docs]
    repeats = [repeat_single and c == 1 for c in counts]
    # show_pdf_page desenha a página sem a rotação dela; "assar" a rotação no
    # conteúdo (só na cópia em memória) faz a camada sair como aparece na tela.
    # Campos de formulário preenchidos e anotações também não iriam junto:
    # viram conteúdo fixo da página.
    for doc in docs:
        try:
            doc.bake()
        except Exception:
            pass  # PDF com anotações estranhas: segue só com o conteúdo
        for page in doc:
            if page.rotation:
                page.remove_rotation()
    multi = [c for c, r in zip(counts, repeats) if not r]
    total = max(multi) if multi else 1

    opaque: set[int] = set()
    for i in range(total):
        progress(i / total, f"Sobrepondo página {i + 1} de {total}")
        layers = [(f, 0 if repeats[f] else i) for f in range(len(docs)) if repeats[f] or i < counts[f]]
        base = docs[layers[0][0]][layers[0][1]].rect  # tamanho da camada mais de baixo
        page = out.new_page(width=base.width, height=base.height)
        for depth, (f, p) in enumerate(layers):
            src = docs[f][p]
            # Mantém a proporção e centraliza, se os tamanhos forem diferentes
            page.show_pdf_page(page.rect, docs[f], p)
            if depth > 0 and f not in opaque and _covers_page(src):
                opaque.add(f)

    for f in sorted(opaque):
        warnings.append(
            f"{files[f].name} tem páginas que são uma imagem inteira (como um escaneado) e "
            "esconde o que está embaixo dela. Se a camada de baixo sumiu, coloque esse arquivo "
            "primeiro (embaixo)."
        )
    sizes = {(round(d[0].rect.width), round(d[0].rect.height)) for d in docs}
    if len(sizes) > 1:
        warnings.append("Os arquivos têm tamanhos de página diferentes: as camadas foram "
                        "ajustadas ao tamanho do primeiro, mantendo a proporção.")
    uneven = sorted({c for c, r in zip(counts, repeats) if not r and c != total})
    if uneven:
        warnings.append(f"Nem todos os arquivos têm {total} páginas: nas páginas que faltam, "
                        "aparece só o que os outros arquivos têm.")
    return warnings


def run(
    operation: str,
    files: list[str | Path],
    out_dir: str | Path | None = None,
    *,
    order: str = SEQUENCE,
    custom_order: str = "",
    repeat_single: bool = True,
    progress: Progress = no_progress,
) -> PdfToolResult:
    """Junta ou sobrepõe PDFs e grava o resultado sem sobrescrever nada.

    ``order`` (só para juntar): SEQUENCE, INTERLEAVE ou CUSTOM (usa ``custom_order``).
    ``repeat_single`` (só para sobrepor): arquivo de uma página repete em todas.
    """
    paths = [Path(f).resolve() for f in files]
    if operation not in (MERGE, OVERLAY):
        raise ConversionError(f"Operação desconhecida: {operation}")
    minimum = 1 if operation == MERGE and order == CUSTOM else 2
    if len(paths) < minimum:
        raise ConversionError("Escolha pelo menos dois PDFs.")

    docs = _open_all(paths)
    out = pymupdf.open()
    warnings: list[str] = []
    try:
        counts = [d.page_count for d in docs]
        if operation == MERGE:
            if order == CUSTOM:
                pages = parse_page_order(custom_order, counts)
            elif order == INTERLEAVE:
                pages = interleave_order(counts)
            else:
                pages = sequence_order(counts)
            _merge(docs, out, pages, progress)
        else:
            warnings = _overlay(docs, paths, out, repeat_single, progress)

        # Na sobreposição, nome e pasta vêm do documento principal (o de mais
        # páginas), e não do papel timbrado que costuma ficar embaixo
        main = paths[counts.index(max(counts))] if operation == OVERLAY else paths[0]
        folder = Path(out_dir).resolve() if out_dir else main.parent
        folder.mkdir(parents=True, exist_ok=True)
        progress(None, "Salvando o PDF…")
        # Grava num temporário e só move no final: nada fica pela metade
        fd, tmp_name = tempfile.mkstemp(suffix=".pdf", prefix="conversor-")
        os.close(fd)
        tmp = Path(tmp_name)
        try:
            out.save(str(tmp), garbage=3, deflate=True)
            page_count = out.page_count
            final = output_name(main, operation, folder)
            shutil.move(str(tmp), str(final))
        finally:
            tmp.unlink(missing_ok=True)
    finally:
        out.close()
        for doc in docs:
            doc.close()

    progress(1.0, "Concluído")
    return PdfToolResult(final, page_count, warnings)
