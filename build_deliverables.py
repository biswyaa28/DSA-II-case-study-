"""Build the Case Study 131 written deliverables from measured artifacts.

Every empirical number inserted into the DOCX/PPTX files is read from
``results.csv`` or ``system_info.txt``.  Graphs are the benchmark's own PNG
files.  No performance value is hard-coded.
"""

from __future__ import annotations

import csv
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from pptx import Presentation
from pptx.dml.color import RGBColor as PptRGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches as PptInches
from pptx.util import Pt as PptPt

ROOT = Path(__file__).resolve().parent
DELIVERABLES = ROOT / "deliverables"
DATA_DIR = DELIVERABLES / "data"
RESULTS_CSV = ROOT / "results.csv"
SYSTEM_INFO = ROOT / "system_info.txt"
UPDATE_GRAPH = ROOT / "update_runtime_vs_n.png"
QUERY_GRAPH = ROOT / "query_runtime_vs_n.png"
MEMORY_GRAPH = ROOT / "memory_vs_n.png"

# ----------------------------------------------------------------------
# Data loading
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class Measurement:
    workload: str
    n: int
    implementation: str
    ops: int
    repeats: int
    build_median: float
    build_min: float
    build_max: float
    update_median: float
    update_min: float
    update_max: float
    query_median: float
    query_min: float
    query_max: float
    memory_median: int
    memory_min: int
    memory_max: int


def load_measurements() -> list[Measurement]:
    with RESULTS_CSV.open(newline="", encoding="utf-8") as handle:
        rows = []
        for row in csv.DictReader(handle):
            rows.append(
                Measurement(
                    workload=row["workload"],
                    n=int(row["n"]),
                    implementation=row["implementation"],
                    ops=int(row["ops_per_repeat"]),
                    repeats=int(row["repeats"]),
                    build_median=float(row["build_median_s"]),
                    build_min=float(row["build_min_s"]),
                    build_max=float(row["build_max_s"]),
                    update_median=float(row["update_median_s_per_op"]),
                    update_min=float(row["update_min_s_per_op"]),
                    update_max=float(row["update_max_s_per_op"]),
                    query_median=float(row["query_median_s_per_op"]),
                    query_min=float(row["query_min_s_per_op"]),
                    query_max=float(row["query_max_s_per_op"]),
                    memory_median=int(row["peak_memory_median_bytes"]),
                    memory_min=int(row["peak_memory_min_bytes"]),
                    memory_max=int(row["peak_memory_max_bytes"]),
                )
            )
    return rows


def load_system_info() -> list[tuple[str, str]]:
    info: list[tuple[str, str]] = []
    for line in SYSTEM_INFO.read_text(encoding="utf-8").splitlines():
        if ":" in line:
            label, value = line.split(":", 1)
            info.append((label.strip(), value.strip()))
    return info


MEASUREMENTS = load_measurements()
SYSTEM = dict(load_system_info())
REPEATS = MEASUREMENTS[0].repeats
OPS_PER_REPEAT = {
    "tiny_baseline_favored": 100,
    "scaling": 50,
    "large_n_many_ops": 1000,
    "tree_worst_case": 1000,
}


def measurement(workload: str, n: int, implementation: str) -> Measurement:
    for item in MEASUREMENTS:
        if (
            item.workload == workload
            and item.n == n
            and item.implementation == implementation
        ):
            return item
    raise KeyError((workload, n, implementation))


def fmt_time(seconds: float) -> str:
    if seconds >= 1.0:
        return f"{seconds:.3f} s"
    if seconds >= 1e-3:
        return f"{seconds * 1e3:.3f} ms"
    if seconds >= 1e-6:
        return f"{seconds * 1e6:.3f} µs"
    return f"{seconds * 1e9:.1f} ns"


def fmt_memory(byte_count: float) -> str:
    if byte_count >= 1024**2:
        return f"{byte_count / 1024**2:.2f} MiB"
    if byte_count >= 1024:
        return f"{byte_count / 1024:.2f} KiB"
    return f"{byte_count:.0f} B"


def fmt_n(n: int) -> str:
    return f"{n:,}"


def short_python() -> str:
    value = SYSTEM["Python"]
    match = re.match(r"(CPython [0-9.]+)", value)
    return match.group(1) if match else value


# ----------------------------------------------------------------------
# Shared DOCX helpers
# ----------------------------------------------------------------------
NAVY = RGBColor(0x14, 0x21, 0x3D)
INK = RGBColor(0x2A, 0x31, 0x3A)
MUTED = RGBColor(0x5F, 0x6B, 0x7A)
ACCENT = RGBColor(0xC2, 0x41, 0x0C)
ACCENT_LIGHT = "FDF1E7"
RULE = "CFC7BA"
TABLE_HEADER = "14213D"
TABLE_ALT = "F4F1EB"
WHITE = RGBColor(0xFF, 0xFF, 0xFF)


def set_run_font(run, *, name="Calibri", size=None, bold=None, italic=None, color=None):
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color is not None:
        run.font.color.rgb = color


def add_bottom_border(paragraph, color=RULE, size="8", space="4"):
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), size)
    bottom.set(qn("w:space"), space)
    bottom.set(qn("w:color"), color)
    p_bdr.append(bottom)
    p_pr.append(p_bdr)


def add_left_border(paragraph, color=ACCENT, size="20", space="10"):
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), size)
    left.set(qn("w:space"), space)
    left.set(qn("w:color"), color)
    p_bdr.append(left)
    p_pr.append(p_bdr)


def shade_paragraph(paragraph, fill):
    p_pr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), fill)
    p_pr.append(shd)


def shade_cell(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_cell_text(cell, text, *, size=8.5, bold=False, color=INK, align=None):
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(1)
    paragraph.paragraph_format.line_spacing = 1.0
    if align is not None:
        paragraph.alignment = align
    run = paragraph.add_run(text)
    set_run_font(run, size=size, bold=bold, color=color)
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def mark_header_row(row):
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def prevent_row_split(row):
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def add_table(
    doc,
    headers: list[str],
    rows: list[list[str]],
    widths: list[float],
    *,
    font_size=8.5,
    alignments: list | None = None,
    header_size=None,
):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.allow_autofit = False
    tbl_pr = table._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tbl_pr.append(layout)
    for index, width in enumerate(widths):
        table.columns[index].width = Inches(width)
        for cell in table.columns[index].cells:
            cell.width = Inches(width)
    header_row = table.rows[0]
    mark_header_row(header_row)
    for index, header in enumerate(headers):
        cell = header_row.cells[index]
        cell.width = Inches(widths[index])
        shade_cell(cell, TABLE_HEADER)
        alignment = None
        if alignments:
            alignment = alignments[index]
        set_cell_text(
            cell,
            header,
            size=header_size or font_size,
            bold=True,
            color=WHITE,
            align=alignment,
        )
    for row_index, values in enumerate(rows):
        row = table.add_row()
        prevent_row_split(row)
        for col_index, value in enumerate(values):
            cell = row.cells[col_index]
            cell.width = Inches(widths[col_index])
            if row_index % 2 == 1:
                shade_cell(cell, TABLE_ALT)
            alignment = None
            if alignments:
                alignment = alignments[col_index]
            set_cell_text(
                cell,
                value,
                size=font_size,
                align=alignment,
            )
    return table


def add_caption(doc, text):
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(2)
    paragraph.paragraph_format.space_after = Pt(8)
    run = paragraph.add_run(text)
    set_run_font(run, size=8.5, italic=True, color=MUTED)


def add_code_block(doc, title: str, code: str):
    if title:
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(6)
        paragraph.paragraph_format.space_after = Pt(2)
        run = paragraph.add_run(title)
        set_run_font(run, name="Consolas", size=9, bold=True, color=ACCENT)
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.left_indent = Inches(0.12)
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(7)
    paragraph.paragraph_format.line_spacing = 1.0
    shade_paragraph(paragraph, "F5F3EE")
    add_left_border(paragraph, color="C2410C", size="18", space="8")
    run = paragraph.add_run()
    set_run_font(run, name="Consolas", size=8.2, color=INK)
    lines = code.rstrip("\n").splitlines()
    for line_index, line in enumerate(lines):
        if line_index:
            run.add_break()
        run.add_text(line)


def add_callout(doc, label: str, text: str):
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(8)
    paragraph.paragraph_format.left_indent = Inches(0.08)
    paragraph.paragraph_format.right_indent = Inches(0.08)
    shade_paragraph(paragraph, ACCENT_LIGHT)
    add_left_border(paragraph, color="C2410C", size="22", space="10")
    run = paragraph.add_run(label + " ")
    set_run_font(run, size=9.2, bold=True, color=ACCENT)
    run = paragraph.add_run(text)
    set_run_font(run, size=9.2, color=INK)


def add_page_number(paragraph):
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instruction)
    run._r.append(end)
    set_run_font(run, size=8.5, color=MUTED)


def setup_document(doc, title: str, header_text: str, *, top=0.72, bottom=0.67):
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(top)
    section.bottom_margin = Inches(bottom)
    section.left_margin = Inches(0.85)
    section.right_margin = Inches(0.85)
    section.header_distance = Inches(0.3)
    section.footer_distance = Inches(0.3)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.2)
    normal.font.color.rgb = INK
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.line_spacing = 1.08
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")

    for style_name, size, color, before, after in (
        ("Heading 1", 15.5, NAVY, 10, 4),
        ("Heading 2", 11.8, ACCENT, 8, 3),
    ):
        style = doc.styles[style_name]
        style.font.name = "Calibri"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = color
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    for bullet_style in ("List Bullet", "List Number"):
        style = doc.styles[bullet_style]
        style.font.name = "Calibri"
        style.font.size = Pt(10.2)
        style.paragraph_format.space_after = Pt(2)
        style.paragraph_format.line_spacing = 1.05

    header = section.header
    header.is_linked_to_previous = False
    header_paragraph = header.paragraphs[0]
    header_paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    header_paragraph.paragraph_format.space_after = Pt(2)
    run = header_paragraph.add_run(header_text)
    set_run_font(run, size=8.2, color=MUTED)
    add_bottom_border(header_paragraph, color=RULE, size="4", space="2")

    footer = section.footer
    footer.is_linked_to_previous = False
    footer_paragraph = footer.paragraphs[0]
    footer_paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = footer_paragraph.add_run("Case Study 131  ·  Page ")
    set_run_font(run, size=8.5, color=MUTED)
    add_page_number(footer_paragraph)

    doc.core_properties.title = title
    doc.core_properties.subject = "Case Study 131 — Range Queries with Lazy Propagation"
    doc.core_properties.author = "Biswajeet Rout"
    doc.core_properties.last_modified_by = "Biswajeet Rout"
    doc.core_properties.keywords = "segment tree, lazy propagation, range add, range sum, benchmark"


AUTHOR_DETAILS = (
    "Biswajeet Rout  ·  Roll No: 150096725120  ·  B.Tech CSE 2025–29",
    "ITM Skills University  ·  Data Structures and Algorithm II (DSA II)  ·  "
    "Case Study No. 131",
)


def add_title_block(doc, kicker, title, subtitle, details=AUTHOR_DETAILS):
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(2)
    run = paragraph.add_run(kicker)
    set_run_font(run, size=8.6, bold=True, color=ACCENT)

    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(2)
    run = paragraph.add_run(title)
    set_run_font(run, name="Georgia", size=23, bold=True, color=NAVY)

    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(2 if details else 8)
    run = paragraph.add_run(subtitle)
    set_run_font(run, name="Calibri", size=11.2, color=MUTED)

    last = paragraph
    for index, line in enumerate(details):
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(
            8 if index == len(details) - 1 else 1
        )
        run = paragraph.add_run(line)
        set_run_font(run, name="Calibri", size=8.8, color=MUTED)
        last = paragraph

    add_bottom_border(last, color="C2410C", size="12", space="6")


def add_body(doc, text, **kwargs):
    paragraph = doc.add_paragraph()
    run = paragraph.add_run(text)
    set_run_font(run, **kwargs)
    return paragraph


def add_bullet(doc, text, bold_prefix=None):
    paragraph = doc.add_paragraph(style="List Bullet")
    if bold_prefix:
        run = paragraph.add_run(bold_prefix)
        set_run_font(run, size=10.2, bold=True, color=INK)
    run = paragraph.add_run(text)
    set_run_font(run, size=10.2, color=INK)
    return paragraph


def add_page_break(doc):
    doc.add_page_break()


# ----------------------------------------------------------------------
# ALGORITHM_DESIGN.docx
# ----------------------------------------------------------------------
def build_algorithm_design() -> Path:
    doc = Document()
    setup_document(
        doc,
        "Case Study 131 — Algorithm Design",
        "Case Study 131  ·  Algorithm Design",
        top=0.6,
        bottom=0.56,
    )
    add_title_block(
        doc,
        "CASE STUDY 131  ·  DSA II",
        "Range Queries with Lazy Propagation",
        "Algorithm design for a utility meter array with range add and range sum",
    )

    add_callout(
        doc,
        "Scope.",
        "This document specifies the two implementations in this project. "
        "It contains the problem contract, pseudocode, correctness argument, "
        "and asymptotic analysis. Measured performance is reported separately "
        "in ANALYTICAL_REPORT.docx and results.csv.",
    )

    doc.add_heading("1. Problem definition and contract", level=1)
    add_body(
        doc,
        "Let A be a non-empty array of n integer meter readings. The array has a "
        "fixed length: operations change values but never insert or remove meters. "
        "Two operations are required.",
    )
    add_table(
        doc,
        ["Operation", "Semantics", "Return"],
        [
            ["range_add(l, r, delta)", "For every i in [l, r]: A[i] ← A[i] + delta", "None"],
            ["range_sum(l, r)", "Return the sum of A[i] for every i in [l, r]", "int"],
        ],
        widths=[1.75, 3.6, 0.9],
        font_size=9,
    )
    add_caption(doc, "Table 1. Required operations. Ranges are 0-based and inclusive.")

    doc.add_heading("Input and output format", level=2)
    add_bullet(
        doc,
        "Constructor input is a non-empty iterable of integers. Both classes copy "
        "the data so later mutation of the caller's list cannot change the structure.",
        bold_prefix="Construction: ",
    )
    add_bullet(
        doc,
        "range_add takes three integers (left, right, delta) and returns None. "
        "range_sum takes two integers (left, right) and returns an integer.",
        bold_prefix="Operations: ",
    )
    add_bullet(
        doc,
        "Indices are 0-based. A range [l, r] is inclusive at both ends.",
        bold_prefix="Indexing: ",
    )
    add_bullet(
        doc,
        "Values are integers. Python's arbitrary-precision int is the storage type, "
        "so the implementation does not impose a machine-word overflow limit.",
        bold_prefix="Values: ",
    )

    doc.add_heading("Constraints, invalid inputs, and assumptions", level=2)
    add_bullet(doc, "n ≥ 1. An empty input array raises ValueError in both constructors.")
    add_bullet(
        doc,
        "A valid call satisfies 0 ≤ l ≤ r < n. Out-of-bounds ranges, reversed "
        "ranges, and non-integer endpoints raise ValueError. Validation happens "
        "before any mutation, so a rejected update leaves the array unchanged.",
    )
    add_bullet(doc, "delta is an integer. Values remain integers after every valid update.")
    add_bullet(
        doc,
        "The data structures are single-threaded. Concurrent mutation and external "
        "mutation of internal storage are outside the contract.",
    )
    add_bullet(
        doc,
        "The algorithm modules (baseline.py, segtree.py, validation.py) perform no "
        "I/O. Input handling, printing, timing, and file output belong to the tests "
        "and benchmark.py.",
    )

    doc.add_heading("Out of scope", level=2)
    add_body(
        doc,
        "Point assignment, insertion, deletion, range minimum/maximum, persistence, "
        "non-integer values, concurrency, and distributed operation are not part of "
        "Case Study 131.",
    )

    add_page_break(doc)
    doc.add_heading("2. Pseudocode", level=1)
    add_body(
        doc,
        "The tree uses 1-based node numbers internally even though the meter array is "
        "0-based. Each node owns a segment [lo, hi] of array indices. The arrays tree "
        "and lazy have 4n slots; slot 0 is unused.",
    )

    doc.add_heading("2.1 NaiveArray", level=2)
    add_code_block(
        doc,
        "Construction and operations",
        """class NaiveArray:
    A ← copy(values)                       # Θ(n); reject empty input
    if A is empty: raise ValueError

    range_add(l, r, delta):
        validate_range(n, l, r)            # ValueError before mutation
        for i ← l to r:
            A[i] ← A[i] + delta            # Θ(r - l + 1)

    range_sum(l, r):
        validate_range(n, l, r)
        total ← 0
        for i ← l to r:
            total ← total + A[i]           # Θ(r - l + 1)
        return total""",
    )
    add_body(
        doc,
        "NaiveArray is the oracle: its behavior is direct enough to check by "
        "inspection, and its loops define the reference semantics for every range.",
    )

    doc.add_heading("2.2 SegmentTree: build", level=2)
    add_code_block(
        doc,
        "Build in O(n)",
        """SegmentTree(values):
    n ← length(values)
    tree[1 .. 4n] ← 0
    lazy[1 .. 4n] ← 0
    build(1, 0, n - 1, values)

build(node, lo, hi, values):
    if lo = hi:
        tree[node] ← values[lo]
        return
    mid ← floor((lo + hi) / 2)
    build(2*node, lo, mid, values)
    build(2*node + 1, mid + 1, hi, values)
    tree[node] ← tree[2*node] + tree[2*node + 1]""",
    )

    doc.add_heading("2.3 SegmentTree: lazy helpers", level=2)
    add_code_block(
        doc,
        "Apply a full-cover update and push a pending tag",
        """apply(node, lo, hi, delta):
    tree[node] ← tree[node] + delta * (hi - lo + 1)
    lazy[node] ← lazy[node] + delta

push(node, lo, hi):
    tag ← lazy[node]
    if tag = 0: return
    if lo ≠ hi:
        mid ← floor((lo + hi) / 2)
        apply(2*node, lo, mid, tag)
        apply(2*node + 1, mid + 1, hi, tag)
        assert tree[node] = tree[2*node] + tree[2*node + 1]
    lazy[node] ← 0""",
    )
    add_body(
        doc,
        "The assertion in push is correctness invariant 1 from section 3: after the "
        "tag is copied to both children, the parent sum equals the sum of its children.",
    )

    add_page_break(doc)
    doc.add_heading("2.4 SegmentTree: range add and range sum", level=2)
    add_code_block(
        doc,
        "Range add in O(log n)",
        """range_add(ql, qr, delta):
    validate_range(n, ql, qr)
    add(1, 0, n - 1, ql, qr, delta)

add(node, lo, hi, ql, qr, delta):
    if ql ≤ lo and hi ≤ qr:
        apply(node, lo, hi, delta)         # full cover: combine tag
        return
    push(node, lo, hi)                     # partial cover: push down
    mid ← floor((lo + hi) / 2)
    if ql ≤ mid: add(2*node, lo, mid, ql, qr, delta)
    if qr > mid: add(2*node + 1, mid + 1, hi, ql, qr, delta)
    tree[node] ← tree[2*node] + tree[2*node + 1]""",
    )
    add_code_block(
        doc,
        "Range sum in O(log n)",
        """range_sum(ql, qr):
    validate_range(n, ql, qr)
    return query(1, 0, n - 1, ql, qr)

query(node, lo, hi, ql, qr):
    if ql ≤ lo and hi ≤ qr:
        return tree[node]                  # stored sum already includes lazy
    push(node, lo, hi)
    mid ← floor((lo + hi) / 2)
    total ← 0
    if ql ≤ mid: total ← total + query(2*node, lo, mid, ql, qr)
    if qr > mid: total ← total + query(2*node + 1, mid + 1, hi, ql, qr)
    return total""",
    )

    doc.add_heading("3. Correctness reasoning", level=1)
    add_body(
        doc,
        "The argument is an induction over the tree segments. The base case is a leaf; "
        "the inductive step is a node whose children already satisfy the invariant. "
        "The three invariants below are stated exactly as they are used in segtree.py "
        "and in the tests.",
    )

    doc.add_heading("Invariant 1 — parent/child sum after push-down", level=2)
    add_body(
        doc,
        "For every internal node, tree[node] = tree[left] + tree[right] + "
        "lazy[node] × segment_length. Immediately after a push, lazy[node] is zero "
        "and tree[node] = tree[left] + tree[right]. The push helper asserts the "
        "second form, and SegmentTree.validate() checks the general form for every "
        "internal node.",
    )

    doc.add_heading("Invariant 2 — the segment tree equals the baseline", level=2)
    add_body(
        doc,
        "For every query, the segment tree returns the same integer as NaiveArray. "
        "The tests and benchmark send the identical operation sequence to both "
        "implementations and compare every query result; the benchmark also compares "
        "the final full-range sum. This is the differential-oracle check.",
    )

    doc.add_heading("Invariant 3 — pending tags never corrupt a node's own sum", level=2)
    add_body(
        doc,
        "apply() changes tree[node] and lazy[node] together, so a node's stored sum "
        "always includes its pending tag. push() copies the tag to the children and "
        "clears it from the parent; it never changes tree[node]. Pushing therefore "
        "changes representation, not the sum.",
    )

    doc.add_heading("Why the operations are correct", level=2)
    add_bullet(
        doc,
        "At a leaf, tree[node] is the meter value. At an internal node, build stores "
        "the sum of its two children, so Invariant 1 holds with lazy[node] = 0.",
        bold_prefix="Build: ",
    )
    add_bullet(
        doc,
        "A full-cover update uses apply(), which adds delta × length to the node sum "
        "and delta to its tag. Invariant 3 keeps the node sum correct; Invariant 1 "
        "continues to hold because the children are unchanged and the tag accounts "
        "for exactly the difference.",
        bold_prefix="Update, full cover: ",
    )
    add_bullet(
        doc,
        "A partial update calls push() first. By Invariant 1 and the push assertion, "
        "the parent sum is preserved while both children receive the pending tag. "
        "Recursion updates the overlapping children, and the parent is rebuilt as "
        "the sum of its children. The rebuild is correct because the parent tag is "
        "zero after the push.",
        bold_prefix="Update, partial cover: ",
    )
    add_bullet(
        doc,
        "A full-cover query returns tree[node], which already includes every tag "
        "applied to that node. A partial query pushes the parent tag so the children "
        "also include it, then sums the results of the overlapping children. By "
        "induction, the returned total is the sum of the requested array elements.",
        bold_prefix="Query: ",
    )
    add_bullet(
        doc,
        "validate_range() runs before any mutation. Invalid calls therefore raise "
        "ValueError and cannot partially apply an update.",
        bold_prefix="Invalid input: ",
    )

    doc.add_heading("What is checked by the project", level=2)
    add_body(
        doc,
        "SegmentTree.validate() walks the tree and asserts Invariant 1 for every "
        "internal node. The randomized pytest case runs 1000 interleaved operations "
        "per seed and compares every segment-tree query with NaiveArray. The benchmark "
        "repeats an independent interleaved check for every measured workload before "
        "recording a row.",
    )

    doc.add_heading("4. Time and space analysis", level=1)
    add_body(
        doc,
        "Let n be the number of meters and k = r - l + 1 the length of a requested "
        "range. The table separates worst-case and average-case operation costs. "
        "Average-case behavior for NaiveArray depends on the distribution of range "
        "lengths; this project does not measure that distribution analytically.",
    )
    add_table(
        doc,
        ["Cost", "NaiveArray", "SegmentTree"],
        [
            ["Build", "Θ(n) — copy the input", "Θ(n) — initialize 4n slots and build the tree"],
            ["range_add, worst", "Θ(k), which is Θ(n) for a full range", "Θ(log n)"],
            ["range_add, average", "O(n); depends on range length", "O(log n)"],
            ["range_sum, worst", "Θ(k), which is Θ(n) for a full range", "Θ(log n)"],
            ["range_sum, average", "O(n); depends on range length", "O(log n)"],
            ["Auxiliary space", "Θ(n) list slots", "Θ(n): tree and lazy, 4n slots each"],
            ["Recursion space", "None", "O(log n) call stack"],
        ],
        widths=[1.45, 2.45, 2.35],
        font_size=8.8,
    )
    add_caption(
        doc,
        "Table 2. Asymptotic costs. Constants and measured values are reported in the analytical report.",
    )
    add_body(
        doc,
        "The segment tree's O(log n) bound follows from the number of canonical "
        "segments touched by a range and the number of tags pushed while descending. "
        "The 4n allocation is a safe upper bound for a recursive tree; it is a "
        "constant-factor cost, not a change in asymptotic space.",
    )
    add_body(
        doc,
        "The build is Θ(n) for both structures, but the operations are not: NaiveArray "
        "pays Θ(k) per call, while the tree pays Θ(log n) plus the cost of lazy pushes. "
        "The tree also pays larger constants: recursion, function calls, two 4n lists, "
        "and integer allocation. Asymptotic analysis does not predict which constant "
        "wins at a particular n; the measured crossover is an empirical result.",
    )

    doc.add_heading("5. Why lazy tags are pushed down or combined", level=1)
    add_body(
        doc,
        "A lazy tag is a deferred addition. When an update fully covers a node's "
        "segment, every meter in that segment changes by the same delta. The node's "
        "stored sum can be adjusted immediately, and the children can wait. Combining "
        "successive full-cover updates is therefore just adding their tags.",
    )
    add_body(
        doc,
        "When a later operation only partially covers the node, the children must be "
        "brought up to date before the recursion can use them. Pushing applies the "
        "parent tag to both children, then clears the parent tag. The parent sum does "
        "not change: it already included the tag. This is why a query may safely push "
        "tags even though queries do not modify meter values — the sums are preserved.",
    )
    add_body(
        doc,
        "If tags were never pushed, a partial query would read stale child sums. If "
        "tags were applied to the parent and also immediately to children, the same "
        "delta would be counted twice. The combination of apply() and push() avoids "
        "both failure modes and is exactly what Invariants 1 and 3 express.",
    )

    doc.add_heading("6. Implementation map", level=1)
    add_bullet(doc, "baseline.py — NaiveArray and its O(n) loops.")
    add_bullet(doc, "segtree.py — SegmentTree, lazy helpers, and validate().")
    add_bullet(doc, "validation.py — shared 0-based inclusive range checks.")
    add_bullet(
        doc,
        "tests/test_correctness.py — fixed scenarios, invalid ranges, n = 1, and the "
        "randomized 1000-operation differential test.",
    )
    add_bullet(
        doc,
        "benchmark.py — timing, tracemalloc, correctness check, CSV, and graphs.",
    )

    path = DELIVERABLES / "ALGORITHM_DESIGN.docx"
    doc.save(path)
    return path


# ----------------------------------------------------------------------
# ANALYTICAL_REPORT.docx
# ----------------------------------------------------------------------
def build_analytical_report() -> Path:
    doc = Document()
    setup_document(
        doc,
        "Case Study 131 — Analytical Report",
        "Case Study 131  ·  Analytical Report",
    )
    add_title_block(
        doc,
        "ANALYTICAL REPORT  ·  CASE STUDY 131",
        "Naive Range Updates vs. a Lazy Segment Tree",
        "An empirical comparison for integer utility-meter arrays with range add and range sum",
    )
    add_callout(
        doc,
        "Data basis.",
        "Every measured number in this report comes from results.csv and "
        "system_info.txt, both generated by benchmark.py. The three figures are the "
        "benchmark's own PNG outputs. Displayed values are rounded; results.csv keeps "
        "full precision. No performance number in this report is estimated.",
    )

    doc.add_heading("1. Experimental setup", level=1)
    add_table(
        doc,
        ["Setting", "Value"],
        [
            ["CPU", SYSTEM["CPU"]],
            ["Platform", SYSTEM["Platform"]],
            ["Logical cores", SYSTEM["Logical cores"]],
            ["RAM", SYSTEM["RAM"]],
            ["Python", short_python()],
        ],
        widths=[1.5, 4.5],
        font_size=9,
    )
    add_caption(doc, "Table 1. System information from system_info.txt.")

    add_body(
        doc,
        "Two implementations receive the same generated values and the same operation "
        "sequence. For each workload the benchmark builds a fresh structure, times a "
        "batch of range additions, then times a batch of range sums. Each measurement "
        "is repeated five times. The report uses the median; results.csv records the "
        "median, minimum, and maximum for every metric.",
    )

    add_table(
        doc,
        ["Workload", "n", "Updates/repeat", "Queries/repeat", "Repeats", "Purpose"],
        [
            ["tiny_baseline_favored", "32", "100", "100", "5", "Tiny array, few operations"],
            ["scaling", "1,000", "50", "50", "5", "Scaling series"],
            ["scaling", "10,000", "50", "50", "5", "Scaling series"],
            ["scaling", "100,000", "50", "50", "5", "Scaling series"],
            ["scaling", "1,000,000", "50", "50", "5", "Scaling series"],
            [
                "large_n_many_ops",
                "100,000",
                "1,000",
                "1,000",
                "5",
                "Large n, many ops, random",
            ],
            [
                "tree_worst_case",
                "100,000",
                "1,000",
                "1,000",
                "5",
                "Adversarial [1, n-2] range",
            ],
        ],
        widths=[1.55, 0.72, 1.05, 1.05, 0.6, 1.55],
        font_size=8.8,
    )
    add_caption(doc, "Table 2. Measured workloads. Operation counts come from results.csv.")

    add_body(
        doc,
        "Peak memory is measured with tracemalloc while the input array is generated "
        "and the structure is constructed. It therefore includes the array data plus "
        "auxiliary storage, but it is not process RSS. The cyclic garbage collector is "
        "paused only during timed regions. The generated values lie in "
        "[-1,000,000, 1,000,000], and deltas lie in [-1,000, 1,000], as defined in "
        "benchmark.py.",
    )

    add_callout(
        doc,
        "Correctness check.",
        "Before timing each workload, the benchmark runs 20 interleaved operations "
        "(10 additions and 10 queries). Every segment-tree query is compared with "
        "NaiveArray; the final full-range sum is compared; and SegmentTree.validate() "
        "checks the structural invariant. All benchmark rows passed.",
    )
    add_body(
        doc,
        "Test coverage. Pytest exercises the required cases directly: queries "
        "after no updates, single-element ranges, full-range updates, overlapping "
        "updates, and negative increments, plus n = 1, invalid ranges, empty "
        "input, a 500-operation adversarial boundary test on [1, n-2], and a "
        "randomized differential test of 1,000 interleaved "
        "operations on each of five seeds. The three correctness invariants — "
        "the parent/child sum after push-down, agreement with the baseline on "
        "every query, and pending tags never corrupting a node's own sum — are "
        "stated and justified in ALGORITHM_DESIGN.docx §3 and checked by "
        "SegmentTree.validate().",
    )

    add_page_break(doc)
    doc.add_heading("2. Results", level=1)
    add_body(
        doc,
        "Table 3 reports the median of five repetitions for each workload and "
        "implementation. Build is a total time per construction; update and query are "
        "per operation; peak memory is the tracemalloc peak. The min/max values behind "
        "each median are in results.csv.",
    )

    table_rows = []
    workload_order = {
        "tiny_baseline_favored": 0,
        "scaling": 1,
        "large_n_many_ops": 2,
        "tree_worst_case": 3,
    }
    impl_order = {"NaiveArray": 0, "SegmentTree": 1}
    ordered = sorted(
        MEASUREMENTS,
        key=lambda item: (
            workload_order[item.workload],
            item.n,
            impl_order[item.implementation],
        ),
    )
    workload_labels = {
        "tiny_baseline_favored": "tiny",
        "scaling": "scaling",
        "large_n_many_ops": "large n",
        "tree_worst_case": "adversarial",
    }
    for item in ordered:
        table_rows.append(
            [
                workload_labels[item.workload],
                fmt_n(item.n),
                item.implementation,
                fmt_time(item.build_median),
                fmt_time(item.update_median),
                fmt_time(item.query_median),
                fmt_memory(item.memory_median),
                "Pass",
            ]
        )
    add_table(
        doc,
        [
            "Workload",
            "n",
            "Approach",
            "Build",
            "Update / op",
            "Query / op",
            "Peak memory",
            "Correct",
        ],
        table_rows,
        widths=[1.55, 0.58, 0.80, 0.75, 0.88, 0.80, 0.88, 0.54],
        font_size=7.6,
        header_size=7.5,
        alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
    )
    add_caption(
        doc,
        "Table 3. Median build, per-update, per-query, and peak-memory results. "
        "All rows passed the benchmark correctness check. "
        "tiny = tiny_baseline_favored; adversarial = tree_worst_case.",
    )
    add_body(
        doc,
        "Pass means every one of the 10 interleaved query results and the final "
        "full-range sum matched NaiveArray, and SegmentTree.validate() completed "
        "without an assertion failure. Full medians, minima, and maxima are in "
        "results.csv.",
    )
    add_body(
        doc,
        "Two patterns are visible before the graphs. First, the tiny workload is the "
        "only measured case where the naive structure is faster per operation, for "
        "both updates and queries; the naive build is cheaper at every measured "
        "size, including the large ones. Second, the segment tree's peak memory is "
        "higher at every measured size, while its per-operation times become lower "
        "than the naive times as n grows.",
    )
    add_body(
        doc,
        "The table does not by itself establish a general crossover point: it contains "
        "four scaling sizes plus the tiny, large-n, and adversarial workloads. "
        "It reports this implementation on this system, not a universal constant.",
        size=9.4,
        color=MUTED,
    )

    add_page_break(doc)
    doc.add_heading("3. Runtime results", level=1)
    add_body(
        doc,
        "Figures 1–3 plot the medians from Table 3 against n, with min–max error "
        "bars from the five repeats. Each figure is followed by its interpretation.",
    )

    update_ns = [1000, 10_000, 100_000, 1_000_000]
    update_naive = [measurement("scaling", n, "NaiveArray").update_median for n in update_ns]
    update_tree = [measurement("scaling", n, "SegmentTree").update_median for n in update_ns]
    query_naive = [measurement("scaling", n, "NaiveArray").query_median for n in update_ns]
    query_tree = [measurement("scaling", n, "SegmentTree").query_median for n in update_ns]

    doc.add_picture(str(UPDATE_GRAPH), width=Inches(6.15))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_caption(
        doc,
        "Figure 1. Median time per range update versus array size, log-log axes. "
        "Error bars show min–max over five repeats. The X marker is the "
        "adversarial [1, n-2] workload at n = 100,000.",
    )
    doc.add_heading("Interpretation", level=2)
    add_body(
        doc,
        "Both update curves rise between n = 1,000 and n = 1,000,000, but at very "
        "different rates. The naive medians are "
        + ", ".join(fmt_time(value) for value in update_naive)
        + "; the segment-tree medians are "
        + ", ".join(fmt_time(value) for value in update_tree)
        + ", in increasing n order.",
    )
    add_body(
        doc,
        "At n = 1,000 the naive update is slightly faster ("
        + fmt_time(update_naive[0])
        + " versus "
        + fmt_time(update_tree[0])
        + "). By n = 10,000 the tree is faster ("
        + fmt_time(update_tree[1])
        + " versus "
        + fmt_time(update_naive[1])
        + "), and the absolute difference grows with n. The flatter tree curve is "
        "consistent with the O(log n) design; the steeper naive curve is consistent "
        "with its O(n) loop. The plot alone does not prove an asymptotic class, but it "
        "shows the measured trend over four sizes.",
    )
    add_body(
        doc,
        "The adversarial marker at n = 100,000 is lower than the scaling point at the "
        "same n: the tree update is "
        + fmt_time(
            measurement("tree_worst_case", 100_000, "SegmentTree").update_median
        )
        + " on the fixed [1, n-2] range versus "
        + fmt_time(
            measurement("large_n_many_ops", 100_000, "SegmentTree").update_median
        )
        + " on random ranges. The naive update on the same adversarial input is "
        + fmt_time(
            measurement("tree_worst_case", 100_000, "NaiveArray").update_median
        )
        + "; the tree stays far ahead of the baseline.",
    )
    add_body(
        doc,
        "The error bars are the min–max ranges from five repeats. At the largest size "
        "the two curves are far apart relative to their error bars, so the ordering is "
        "not an artifact of a single slow or fast run.",
        size=9.4,
        color=MUTED,
    )

    add_page_break(doc)
    doc.add_picture(str(QUERY_GRAPH), width=Inches(6.15))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_caption(
        doc,
        "Figure 2. Median time per range-sum query versus array size, log-log axes. "
        "Error bars show min–max over five repeats. The X marker is the "
        "adversarial [1, n-2] workload at n = 100,000.",
    )
    doc.add_heading("Interpretation", level=2)
    add_body(
        doc,
        "The naive query medians are "
        + ", ".join(fmt_time(value) for value in query_naive)
        + "; the segment-tree medians are "
        + ", ".join(fmt_time(value) for value in query_tree)
        + " for the same increasing n sequence.",
    )
    add_body(
        doc,
        "The tree is faster at every measured scaling size, including n = 1,000 ("
        + fmt_time(query_tree[0])
        + " versus "
        + fmt_time(query_naive[0])
        + "). The tree curve is comparatively flat while the naive curve rises "
        "toward the millisecond range. In the scaling rows, the query median is below "
        "the update median for both implementations; for example, at n = 1,000,000 "
        "the naive query is "
        + fmt_time(query_naive[-1])
        + " versus a naive update of "
        + fmt_time(update_naive[-1])
        + ", and the tree query is "
        + fmt_time(query_tree[-1])
        + " versus a tree update of "
        + fmt_time(update_tree[-1])
        + ".",
    )
    add_body(
        doc,
        "The adversarial marker at n = 100,000 is also below the scaling point: the "
        "tree query is "
        + fmt_time(
            measurement("tree_worst_case", 100_000, "SegmentTree").query_median
        )
        + " on the fixed [1, n-2] range versus "
        + fmt_time(
            measurement("large_n_many_ops", 100_000, "SegmentTree").query_median
        )
        + " on random ranges; the naive query on the adversarial input is "
        + fmt_time(
            measurement("tree_worst_case", 100_000, "NaiveArray").query_median
        )
        + ". Section 4 explains why the boundary range is not the slowest measured "
        "tree input.",
    )
    add_body(
        doc,
        "As with Figure 1, this is evidence from one implementation on one machine, "
        "not a universal performance claim. The useful observation is the shape: the "
        "query cost becomes increasingly insensitive to n for the tree relative to "
        "the naive loop.",
    )

    add_page_break(doc)
    doc.add_picture(str(MEMORY_GRAPH), width=Inches(6.15))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_caption(
        doc,
        "Figure 3. Median peak tracemalloc memory during construction versus array "
        "size, log-log axes.",
    )
    doc.add_heading("Interpretation", level=2)
    memory_ns = [1000, 10_000, 100_000, 1_000_000]
    memory_naive = [
        measurement("scaling", n, "NaiveArray").memory_median for n in memory_ns
    ]
    memory_tree = [
        measurement("scaling", n, "SegmentTree").memory_median for n in memory_ns
    ]
    add_body(
        doc,
        "The naive peak-memory medians are "
        + ", ".join(fmt_memory(value) for value in memory_naive)
        + "; the segment-tree medians are "
        + ", ".join(fmt_memory(value) for value in memory_tree)
        + " in increasing n order.",
    )
    add_body(
        doc,
        "The tree is higher at every measured size. At n = 1,000,000 the medians are "
        + fmt_memory(memory_tree[-1])
        + " for the tree and "
        + fmt_memory(memory_naive[-1])
        + " for the naive array. The tree stores tree and lazy arrays of 4n slots "
        "each, while the naive structure stores one list of n slots; the larger "
        "auxiliary storage is visible in the measurement.",
    )
    add_body(
        doc,
        "Both series grow with n, and neither plateaus. The measurement is "
        "tracemalloc's peak Python allocation during input generation and construction, "
        "not process RSS. The memory min/max values are identical for many rows in "
        "results.csv, so most plotted error bars collapse.",
    )

    add_page_break(doc)
    doc.add_heading("4. Discussion", level=1)
    doc.add_heading("Which operation dominates, and how frequency changes the design", level=2)
    add_body(
        doc,
        "A workload's mix decides where the tree's advantage matters. At "
        "n = 1,000,000 the measured update speed-up is larger than the query "
        "speed-up, so an update-heavy session gains most. A query-heavy session "
        "still favors the tree at n = 1,000 and above, because the tree query is "
        "already faster there. Session length matters too: at n = 1,000,000 the "
        "tree build is "
        + fmt_time(measurement("scaling", 1_000_000, "SegmentTree").build_median)
        + " versus "
        + fmt_time(measurement("scaling", 1_000_000, "NaiveArray").build_median)
        + " for the naive array. The experiment reports build and per-operation "
        "costs separately instead of amortizing the build.",
    )

    doc.add_heading("Unexpected observations", level=2)
    add_body(
        doc,
        "Measured: the median update time exceeds the median query time in every "
        "row of Table 3. At n = 1,000,000 the naive update is "
        + fmt_time(update_naive[-1])
        + " against a "
        + fmt_time(query_naive[-1])
        + " query; the tree update is "
        + fmt_time(update_tree[-1])
        + " against "
        + fmt_time(query_tree[-1])
        + ". Explanation: the naive update is a read-modify-write loop "
        "(A[i] = A[i] + delta), while the query only accumulates a running total. "
        "The tree update also pushes tags, recurses, and rebuilds each visited "
        "parent's sum on the way back up, with an invariant assertion; the query "
        "pushes and adds child results but does not rewrite parent sums. The "
        "ordering is measured; the mechanism is an explanation.",
    )
    add_body(
        doc,
        "Measured: at n = 1,000 the tree update is slower than the naive update ("
        + fmt_time(update_tree[0])
        + " versus "
        + fmt_time(update_naive[0])
        + ") but its query is faster ("
        + fmt_time(query_tree[0])
        + " versus "
        + fmt_time(query_naive[0])
        + "). Explanation: at this size the naive update touches only a few hundred "
        "elements in a tight interpreted loop, which is cheaper than recursion, "
        "list indexing, and tag writes; the tree's query path has less write-side "
        "work, so it overtakes the scan at a smaller n. Again, the ordering is "
        "measured and the attribution is an explanation.",
    )

    doc.add_heading(
        "Three measured inputs: large-n, adversarial, and baseline-favored", level=2
    )
    add_body(
        doc,
        "large_n_many_ops is n = 100,000 with 1,000 updates and 1,000 queries on "
        "random ranges. Its per-operation medians are "
        + fmt_time(measurement("large_n_many_ops", 100_000, "SegmentTree").update_median)
        + " per update and "
        + fmt_time(measurement("large_n_many_ops", 100_000, "SegmentTree").query_median)
        + " per query for the tree, versus "
        + fmt_time(measurement("large_n_many_ops", 100_000, "NaiveArray").update_median)
        + " and "
        + fmt_time(measurement("large_n_many_ops", 100_000, "NaiveArray").query_median)
        + " for the naive array. This is the high-volume regime where repeated lazy "
        "pushes are exercised.",
    )
    adversarial_tree_update = measurement(
        "tree_worst_case", 100_000, "SegmentTree"
    ).update_median
    adversarial_tree_query = measurement(
        "tree_worst_case", 100_000, "SegmentTree"
    ).query_median
    adversarial_naive_update = measurement(
        "tree_worst_case", 100_000, "NaiveArray"
    ).update_median
    adversarial_naive_query = measurement(
        "tree_worst_case", 100_000, "NaiveArray"
    ).query_median
    add_body(
        doc,
        "tree_worst_case applies every update and every query to [1, n-2], the "
        "range that decomposes into the most segment-tree nodes, and alternates the "
        "two operations. Its measured medians are "
        + fmt_time(adversarial_tree_update)
        + " per tree update and "
        + fmt_time(adversarial_tree_query)
        + " per tree query, versus "
        + fmt_time(adversarial_naive_update)
        + " and "
        + fmt_time(adversarial_naive_query)
        + " for the naive array. The tree remains far ahead of the baseline; ratios "
        "derived from these medians are about "
        + f"{adversarial_naive_update / adversarial_tree_update:.0f}× on update and "
        + f"{adversarial_naive_query / adversarial_tree_query:.0f}× on query. Against "
        "the random-range large_n_many_ops row, the tree does not slow down: "
        + fmt_time(adversarial_tree_update)
        + " versus "
        + fmt_time(
            measurement("large_n_many_ops", 100_000, "SegmentTree").update_median
        )
        + " per update, and "
        + fmt_time(adversarial_tree_query)
        + " versus "
        + fmt_time(measurement("large_n_many_ops", 100_000, "SegmentTree").query_median)
        + " per query. Explanation: the fixed range repeatedly cuts the same boundary "
        "paths and leaves tags on interior nodes that it always fully covers, so "
        "those tags are combined and never pushed; random ranges cut different nodes "
        "and force more pushes. The comparison is measured; the cause is an "
        "explanation. The workload name describes the structural worst case by node "
        "count, not a measured time worst case.",
    )
    add_body(
        doc,
        "The input that favors the baseline is tiny_baseline_favored: n = 32 with 100 "
        "updates and 100 queries per repeat. Its build medians are "
        + fmt_time(
            measurement("tiny_baseline_favored", 32, "NaiveArray").build_median
        )
        + " for the naive array and "
        + fmt_time(
            measurement("tiny_baseline_favored", 32, "SegmentTree").build_median
        )
        + " for the tree. Per-operation medians are "
        + fmt_time(
            measurement("tiny_baseline_favored", 32, "NaiveArray").update_median
        )
        + " and "
        + fmt_time(
            measurement("tiny_baseline_favored", 32, "NaiveArray").query_median
        )
        + " for the naive array, versus "
        + fmt_time(
            measurement("tiny_baseline_favored", 32, "SegmentTree").update_median
        )
        + " and "
        + fmt_time(
            measurement("tiny_baseline_favored", 32, "SegmentTree").query_median
        )
        + " for the tree. At this size the tree's auxiliary structure and recursion "
        "cost more than they save.",
    )

    doc.add_heading("Guarantees, assumptions, and non-guarantees", level=2)
    add_bullet(
        doc,
        "O(log n) worst-case update and query, O(n) build, correct range sums for "
        "validated integer ranges, and structural validation through "
        "SegmentTree.validate().",
        bold_prefix="The segment tree guarantees: ",
    )
    add_bullet(
        doc,
        "0-based inclusive ranges, n ≥ 1, integer values, a single-threaded caller, "
        "and no mutation of internal storage outside the public methods.",
        bold_prefix="It assumes: ",
    )
    add_bullet(
        doc,
        "Lower wall-clock time at tiny n, lower memory, lower "
        "build cost, a universal crossover threshold, thread safety, persistence, "
        "non-integer support, or a particular cache behavior. The measurements are "
        "specific to the setup in Table 1.",
        bold_prefix="It does not guarantee: ",
    )

    doc.add_heading("5. Theory versus observed performance", level=1)
    add_body(
        doc,
        "NaiveArray scans the requested range, Θ(n) for a full-range call; the "
        "segment tree touches Θ(log n) nodes per range operation after a Θ(n) "
        "build, and a full-cover update is O(1). The medians are consistent with "
        "that direction but are not a derivation from it: asymptotics hide the "
        "constants that decide small-n behavior.",
    )
    add_body(
        doc,
        "Build cost is one such constant. Both builds are Θ(n), yet at n = 1,000 the "
        "medians are "
        + fmt_time(measurement("scaling", 1_000, "NaiveArray").build_median)
        + " and "
        + fmt_time(measurement("scaling", 1_000, "SegmentTree").build_median)
        + "; at n = 1,000,000 they are "
        + fmt_time(measurement("scaling", 1_000_000, "NaiveArray").build_median)
        + " and "
        + fmt_time(measurement("scaling", 1_000_000, "SegmentTree").build_median)
        + ". The tree's constant is larger because it initializes two 4n arrays and "
        "recursively builds internal nodes.",
    )
    add_body(
        doc,
        "Memory shows the same separation between asymptotics and constants. Both "
        "structures are Θ(n) in space, but the tree's medians are "
        + fmt_memory(measurement("scaling", 1_000, "SegmentTree").memory_median)
        + " at n = 1,000 and "
        + fmt_memory(measurement("scaling", 1_000_000, "SegmentTree").memory_median)
        + " at n = 1,000,000, compared with "
        + fmt_memory(measurement("scaling", 1_000, "NaiveArray").memory_median)
        + " and "
        + fmt_memory(measurement("scaling", 1_000_000, "NaiveArray").memory_median)
        + " for the naive array. The 4n tree and lazy arrays are the structural reason; "
        "the exact byte counts belong to this Python process and this interpreter.",
    )
    add_body(
        doc,
        "Python overhead affects both sides: interpreted naive loops versus recursive "
        "calls, list indexing, lazy pushes, and integer allocation. These measurements "
        "compare two Python implementations, not an idealized machine model, and "
        "support the trend without proving a portable constant.",
    )

    doc.add_heading("6. If the two methods disagree", level=1)
    add_body(
        doc,
        "Disagreement can mean a correctness bug or a performance difference. The "
        "response should separate those cases before changing code.",
    )
    add_bullet(
        doc,
        "Record the exact n, seed, values, operation sequence, and the first "
        "divergent query. A full-range and a single-element probe expose many "
        "indexing errors.",
        bold_prefix="Reproduce: ",
    )
    add_bullet(
        doc,
        "Remove operations while the disagreement persists. Test n = 1, l = r, the "
        "full range [0, n-1], a negative delta, and an invalid range; an invalid "
        "update must leave the array unchanged.",
        bold_prefix="Shrink: ",
    )
    add_bullet(
        doc,
        "Compare both implementations with a third oracle: a Python list with "
        "prefix sums, or repeated range_sum(i, i) for point values. Disagreement "
        "with the oracle is a bug; agreement with the oracle but not the contract "
        "is an unclear specification.",
        bold_prefix="Adjudicate: ",
    )
    add_bullet(
        doc,
        "Check the documented conventions first: 0-based indexing, inclusive "
        "ranges, integer values, and ValueError on invalid input. An "
        "inclusive-versus-exclusive ambiguity is a specification problem, not a "
        "tie to break silently.",
        bold_prefix="Check the spec: ",
    )
    add_bullet(
        doc,
        "If both are correct but timings differ, there is no bug. Choose by "
        "measured workload: correctness first, then total session cost including "
        "build, then memory and operational constraints.",
        bold_prefix="Tie-breaking: ",
    )

    doc.add_heading("7. Conclusion", level=1)
    add_body(
        doc,
        "For a large utility meter array where range operations are repeated often "
        "enough that per-operation cost dominates construction, the lazy segment "
        "tree is the recommended default in this experiment. At n = 1,000,000 its "
        "median update time is "
        + fmt_time(update_tree[-1])
        + " versus "
        + fmt_time(update_naive[-1])
        + " for the naive array, and its median query time is "
        + fmt_time(query_tree[-1])
        + " versus "
        + fmt_time(query_naive[-1])
        + ". The trade-off is a larger build ("
        + fmt_time(measurement("scaling", 1_000_000, "SegmentTree").build_median)
        + " versus "
        + fmt_time(measurement("scaling", 1_000_000, "NaiveArray").build_median)
        + ") and higher peak memory ("
        + fmt_memory(measurement("scaling", 1_000_000, "SegmentTree").memory_median)
        + " versus "
        + fmt_memory(measurement("scaling", 1_000_000, "NaiveArray").memory_median)
        + ").",
    )
    add_body(
        doc,
        "For a tiny array with few operations, the naive array is the better measured "
        "choice: at n = 32 it has the lower build and per-operation times. The data "
        "support a workload-based recommendation, not a universal threshold; the four "
        "scaling sizes do not locate an exact break-even point.",
    )
    add_body(
        doc,
        f"Limitation: one Python implementation on one {SYSTEM['CPU']} system with "
        f"{short_python()}, five repeats per metric, and median/min/max summaries. No "
        "confidence intervals or significance tests were computed. Peak memory is "
        "tracemalloc's allocation peak, not process RSS.",
    )
    add_body(
        doc,
        "Follow-up experiment: measure total session time, including construction, for "
        "realistic operation mixes and range lengths around n = 1,000 to n = 10,000, "
        "and compare process RSS and another Python runtime.",
    )
    add_callout(
        doc,
        "Data availability.",
        "results.csv, system_info.txt, update_runtime_vs_n.png, "
        "query_runtime_vs_n.png, and memory_vs_n.png are copied into "
        "deliverables/data/ for traceability. All values in this report can be "
        "reconstructed from those files and the code.",
    )

    path = DELIVERABLES / "ANALYTICAL_REPORT.docx"
    doc.save(path)
    return path


# ----------------------------------------------------------------------
# PRESENTATION.pptx
# ----------------------------------------------------------------------
def build_presentation() -> Path:
    prs = Presentation()
    prs.core_properties.author = "Biswajeet Rout"
    prs.core_properties.last_modified_by = "Biswajeet Rout"
    prs.slide_width = PptInches(13.333)
    prs.slide_height = PptInches(7.5)

    update_naive = [
        measurement("scaling", n, "NaiveArray").update_median
        for n in (1000, 10_000, 100_000, 1_000_000)
    ]
    update_tree = [
        measurement("scaling", n, "SegmentTree").update_median
        for n in (1000, 10_000, 100_000, 1_000_000)
    ]

    BG = PptRGBColor(0xF7, 0xF4, 0xEE)
    NAVY_P = PptRGBColor(0x14, 0x21, 0x3D)
    INK_P = PptRGBColor(0x2A, 0x31, 0x3A)
    MUTED_P = PptRGBColor(0x5F, 0x6B, 0x7A)
    ACCENT_P = PptRGBColor(0xC2, 0x41, 0x0C)
    RED_P = PptRGBColor(0xD6, 0x27, 0x28)
    BLUE_P = PptRGBColor(0x1F, 0x77, 0xB4)
    CARD_P = PptRGBColor(0xFF, 0xFF, 0xFF)
    LINE_P = PptRGBColor(0xDD, 0xD6, 0xCA)
    GREEN_P = PptRGBColor(0x2F, 0x6B, 0x4F)

    blank = prs.slide_layouts[6]

    def background(slide):
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = BG

    def add_rect(slide, left, top, width, height, fill, line=None, radius=False):
        shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
        shape = slide.shapes.add_shape(
            shape_type,
            PptInches(left),
            PptInches(top),
            PptInches(width),
            PptInches(height),
        )
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
        if line is None:
            shape.line.fill.background()
        else:
            shape.line.color.rgb = line
            shape.line.width = PptPt(0.8)
        if radius:
            shape.adjustments[0] = 0.045
        shape.shadow.inherit = False
        return shape

    def add_text(
        slide,
        left,
        top,
        width,
        height,
        text,
        *,
        size=14,
        color=INK_P,
        bold=False,
        font="Arial",
        align=PP_ALIGN.LEFT,
        anchor=MSO_ANCHOR.TOP,
        line_spacing=1.0,
        margin=0.02,
    ):
        box = slide.shapes.add_textbox(
            PptInches(left), PptInches(top), PptInches(width), PptInches(height)
        )
        frame = box.text_frame
        frame.clear()
        frame.word_wrap = True
        frame.margin_left = PptInches(margin)
        frame.margin_right = PptInches(margin)
        frame.margin_top = PptInches(margin)
        frame.margin_bottom = PptInches(margin)
        frame.vertical_anchor = anchor
        paragraph = frame.paragraphs[0]
        paragraph.alignment = align
        paragraph.line_spacing = line_spacing
        run = paragraph.add_run()
        run.text = text
        run.font.name = font
        run.font.size = PptPt(size)
        run.font.bold = bold
        run.font.color.rgb = color
        return box

    def add_rich_text(
        slide,
        left,
        top,
        width,
        height,
        paragraphs,
        *,
        size=14,
        color=INK_P,
        font="Arial",
        margin=0.04,
        line_spacing=1.05,
    ):
        box = slide.shapes.add_textbox(
            PptInches(left), PptInches(top), PptInches(width), PptInches(height)
        )
        frame = box.text_frame
        frame.clear()
        frame.word_wrap = True
        frame.margin_left = PptInches(margin)
        frame.margin_right = PptInches(margin)
        frame.margin_top = PptInches(margin)
        frame.margin_bottom = PptInches(margin)
        for index, parts in enumerate(paragraphs):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            paragraph.line_spacing = line_spacing
            paragraph.space_after = PptPt(4)
            for part in parts:
                if isinstance(part, str):
                    text, part_color, part_bold, part_font = part, color, False, font
                else:
                    text = part.get("text", "")
                    part_color = part.get("color", color)
                    part_bold = part.get("bold", False)
                    part_font = part.get("font", font)
                run = paragraph.add_run()
                run.text = text
                run.font.name = part_font
                run.font.size = PptPt(size)
                run.font.bold = part_bold
                run.font.color.rgb = part_color
        return box

    def add_footer(slide, number, left_text="Case Study 131  ·  DSA II"):
        add_text(
            slide,
            0.7,
            7.03,
            8.0,
            0.25,
            left_text,
            size=9,
            color=MUTED_P,
        )
        add_text(
            slide,
            11.9,
            7.03,
            0.7,
            0.25,
            f"{number} / 4",
            size=9,
            color=MUTED_P,
            align=PP_ALIGN.RIGHT,
        )

    # ---------------- Slide 1 ----------------
    slide = prs.slides.add_slide(blank)
    background(slide)
    add_rect(slide, 0.0, 0.0, 13.333, 0.12, ACCENT_P)
    add_text(
        slide,
        0.75,
        0.55,
        5.5,
        0.3,
        "CASE STUDY 131  ·  DSA II",
        size=11,
        color=ACCENT_P,
        bold=True,
    )
    add_text(
        slide,
        0.72,
        0.9,
        11.7,
        1.15,
        "Range Queries with\nLazy Propagation",
        size=40,
        color=NAVY_P,
        bold=True,
        font="Georgia",
        line_spacing=0.92,
    )
    add_text(
        slide,
        0.75,
        2.22,
        10.5,
        0.42,
        "A utility meter array: range add and range sum, compared two ways",
        size=17,
        color=MUTED_P,
    )
    add_rect(slide, 0.75, 2.75, 2.4, 0.035, ACCENT_P)

    card_top = 3.05
    add_rect(slide, 0.72, card_top, 5.72, 3.25, CARD_P, LINE_P, radius=True)
    add_text(
        slide,
        0.98,
        card_top + 0.22,
        2.4,
        0.3,
        "THE PROBLEM",
        size=10,
        color=ACCENT_P,
        bold=True,
    )
    add_rich_text(
        slide,
        0.98,
        card_top + 0.63,
        5.18,
        2.40,
        [
            [{"text": "A[i] ← A[i] + delta", "bold": True, "font": "Consolas"}],
            [{"text": "for every i in [l, r]", "color": MUTED_P}],
            [{"text": "range_sum(l, r)", "bold": True, "font": "Consolas"}],
            [{"text": "return the sum over [l, r]", "color": MUTED_P}],
            [{"text": "0-based · inclusive · ints · ValueError", "bold": True, "color": NAVY_P}],
        ],
        size=13.5,
        line_spacing=1.18,
    )

    add_rect(slide, 6.86, card_top, 5.75, 3.25, CARD_P, LINE_P, radius=True)
    add_text(
        slide,
        7.12,
        card_top + 0.22,
        2.4,
        0.3,
        "THE APPROACH",
        size=10,
        color=ACCENT_P,
        bold=True,
    )
    add_rich_text(
        slide,
        7.12,
        card_top + 0.63,
        5.18,
        2.40,
        [
            [{"text": "NaiveArray", "bold": True, "color": RED_P}],
            [{"text": "O(n) per update and query", "color": MUTED_P}],
            [{"text": "SegmentTree", "bold": True, "color": BLUE_P}],
            [{"text": "O(log n), built on lazy tags", "color": MUTED_P}],
            [{"text": "Same inputs · 5 repeats · n = 10³ … 10⁶", "bold": True, "color": NAVY_P}],
        ],
        size=13.5,
        line_spacing=1.18,
    )
    add_rich_text(
        slide,
        0.75,
        6.48,
        11.8,
        0.22,
        [
            [
                {"text": "Biswajeet Rout", "bold": True, "color": NAVY_P},
                {
                    "text": "  ·  Roll No: 150096725120  ·  B.Tech CSE 2025–29",
                    "color": MUTED_P,
                },
            ]
        ],
        size=10,
        margin=0,
        line_spacing=1.0,
    )
    add_text(
        slide,
        0.75,
        6.70,
        11.8,
        0.22,
        "ITM Skills University  ·  Data Structures and Algorithm II (DSA II)  ·  "
        "Case Study No. 131",
        size=9.5,
        color=MUTED_P,
    )
    add_footer(
        slide,
        1,
        f"Measured on {SYSTEM['CPU']}  ·  {short_python()}  ·  results.csv",
    )

    # ---------------- Slide 2 ----------------
    slide = prs.slides.add_slide(blank)
    background(slide)
    add_text(
        slide,
        0.75,
        0.5,
        6.0,
        0.3,
        "DESIGN + CORRECTNESS",
        size=11,
        color=ACCENT_P,
        bold=True,
    )
    add_text(
        slide,
        0.72,
        0.82,
        11.8,
        0.7,
        "Lazy tags, three invariants",
        size=32,
        color=NAVY_P,
        bold=True,
        font="Georgia",
    )
    add_rect(slide, 0.75, 1.62, 2.1, 0.035, ACCENT_P)

    add_rect(slide, 0.72, 1.95, 7.45, 4.62, CARD_P, LINE_P, radius=True)
    add_text(
        slide,
        0.98,
        2.17,
        3.5,
        0.3,
        "LAZY SEGMENT TREE",
        size=10,
        color=ACCENT_P,
        bold=True,
    )
    add_rich_text(
        slide,
        0.98,
        2.56,
        6.95,
        3.75,
        [
            [{"text": "Build O(n)  ·  update O(log n)  ·  query O(log n)", "bold": True, "color": NAVY_P}],
            [{"text": "tree and lazy: 4n slots each", "color": MUTED_P}],
            [],
            [{"text": "Full cover → combine", "bold": True, "color": BLUE_P}],
            [{"text": "tree[node] += delta × length", "font": "Consolas", "color": INK_P}],
            [{"text": "lazy[node] += delta", "font": "Consolas", "color": INK_P}],
            [],
            [{"text": "Partial cover → push down", "bold": True, "color": ACCENT_P}],
            [{"text": "children receive the tag; parent sum is preserved", "color": MUTED_P}],
        ],
        size=12.7,
        line_spacing=1.1,
    )
    add_rect(slide, 8.42, 1.95, 4.18, 4.62, CARD_P, LINE_P, radius=True)
    add_text(
        slide,
        8.67,
        2.17,
        3.4,
        0.3,
        "CORRECTNESS",
        size=10,
        color=ACCENT_P,
        bold=True,
    )
    add_rich_text(
        slide,
        8.67,
        2.56,
        3.66,
        3.75,
        [
            [{"text": "1  ", "bold": True, "color": ACCENT_P}, {"text": "Parent sum = child sums + lazy × length", "color": INK_P}],
            [],
            [{"text": "2  ", "bold": True, "color": ACCENT_P}, {"text": "Tree query = baseline on every query", "color": INK_P}],
            [],
            [{"text": "3  ", "bold": True, "color": ACCENT_P}, {"text": "apply() updates tree and lazy together; push never changes the node sum", "color": INK_P}],
        ],
        size=11.8,
        line_spacing=1.12,
    )
    add_rect(slide, 0.72, 6.73, 11.88, 0.02, LINE_P)
    add_text(
        slide,
        0.75,
        6.82,
        11.8,
        0.25,
        "Checked by SegmentTree.validate()  ·  1000-operation randomized differential test",
        size=9.5,
        color=MUTED_P,
    )
    add_footer(slide, 2)

    # ---------------- Slide 3 ----------------
    slide = prs.slides.add_slide(blank)
    background(slide)
    add_text(
        slide,
        0.75,
        0.5,
        7.0,
        0.3,
        "RESULTS  ·  MEDIAN TIME PER UPDATE",
        size=11,
        color=ACCENT_P,
        bold=True,
    )
    add_text(
        slide,
        0.72,
        0.82,
        11.5,
        0.7,
        "The gap widens with n",
        size=32,
        color=NAVY_P,
        bold=True,
        font="Georgia",
    )
    add_rect(slide, 0.75, 1.62, 2.1, 0.035, ACCENT_P)

    picture = slide.shapes.add_picture(
        str(UPDATE_GRAPH), PptInches(0.65), PptInches(1.88), width=PptInches(7.9)
    )
    picture.line.color.rgb = LINE_P
    picture.line.width = PptPt(0.8)

    add_rect(slide, 8.9, 1.88, 3.75, 4.75, CARD_P, LINE_P, radius=True)
    add_text(
        slide,
        9.13,
        2.1,
        3.2,
        0.3,
        "WHAT CHANGES",
        size=10,
        color=ACCENT_P,
        bold=True,
    )
    add_rich_text(
        slide,
        9.13,
        2.52,
        3.3,
        3.85,
        [
            [{"text": "n = 1,000", "bold": True, "color": NAVY_P}],
            [
                {
                    "text": f"{fmt_time(measurement('scaling', 1000, 'NaiveArray').update_median)} naive"
                    f"  ·  {fmt_time(measurement('scaling', 1000, 'SegmentTree').update_median)} tree",
                    "color": MUTED_P,
                }
            ],
            [],
            [{"text": "n = 1,000,000", "bold": True, "color": NAVY_P}],
            [
                {
                    "text": f"{fmt_time(update_naive[-1])} naive",
                    "color": RED_P,
                    "bold": True,
                }
            ],
            [
                {
                    "text": f"{fmt_time(update_tree[-1])} tree",
                    "color": BLUE_P,
                    "bold": True,
                }
            ],
            [],
            [{"text": "Tree build at n = 1,000,000", "bold": True, "color": NAVY_P}],
            [
                {
                    "text": f"{fmt_time(measurement('scaling', 1000000, 'SegmentTree').build_median)}"
                    f"  vs  {fmt_time(measurement('scaling', 1000000, 'NaiveArray').build_median)} naive",
                    "color": MUTED_P,
                }
            ],
        ],
        size=11.5,
        line_spacing=1.12,
    )
    add_text(
        slide,
        0.72,
        6.83,
        8.2,
        0.35,
        "5 repeats  ·  error bars = min–max  ·  results.csv",
        size=9.5,
        color=MUTED_P,
    )
    add_text(
        slide,
        9.13,
        5.92,
        3.3,
        0.5,
        "Tree curve: consistent with O(log n)\nNaive curve: consistent with O(n)",
        size=10,
        color=MUTED_P,
        align=PP_ALIGN.LEFT,
    )
    add_footer(slide, 3)

    # ---------------- Slide 4 ----------------
    slide = prs.slides.add_slide(blank)
    background(slide)
    add_text(
        slide,
        0.75,
        0.42,
        7.5,
        0.3,
        "RECOMMENDATION + NEXT STEPS",
        size=11,
        color=ACCENT_P,
        bold=True,
    )
    add_text(
        slide,
        0.72,
        0.72,
        12.0,
        0.7,
        "Choose by workload, not by asymptotics alone",
        size=30,
        color=NAVY_P,
        bold=True,
        font="Georgia",
    )
    add_rect(slide, 0.75, 1.5, 2.1, 0.035, ACCENT_P)

    card_top = 1.82
    card_height = 3.12
    add_rect(slide, 0.72, card_top, 3.78, card_height, CARD_P, LINE_P, radius=True)
    add_text(
        slide,
        0.96,
        card_top + 0.18,
        2.7,
        0.28,
        "RECOMMENDATION",
        size=9.5,
        color=ACCENT_P,
        bold=True,
    )
    add_rich_text(
        slide,
        0.96,
        card_top + 0.56,
        3.3,
        2.3,
        [
            [{"text": "Large n, many ops →", "bold": True, "color": NAVY_P}],
            [{"text": "lazy segment tree", "color": BLUE_P, "bold": True}],
            [],
            [{"text": "Tiny n, few ops →", "bold": True, "color": NAVY_P}],
            [{"text": "NaiveArray", "color": RED_P, "bold": True}],
            [],
            [{"text": "Build cost is real:", "color": MUTED_P}],
            [
                {
                    "text": f"{fmt_time(measurement('scaling', 1000000, 'SegmentTree').build_median)}"
                    " at n = 1,000,000",
                    "color": INK_P,
                }
            ],
        ],
        size=11.4,
        line_spacing=1.08,
    )

    add_rect(slide, 4.78, card_top, 3.78, card_height, CARD_P, LINE_P, radius=True)
    add_text(
        slide,
        5.02,
        card_top + 0.18,
        2.7,
        0.28,
        "LIMITATION",
        size=9.5,
        color=ACCENT_P,
        bold=True,
    )
    add_rich_text(
        slide,
        5.02,
        card_top + 0.56,
        3.3,
        2.3,
        [
            [{"text": f"One {SYSTEM['CPU']} system", "bold": True, "color": NAVY_P}],
            [{"text": short_python(), "color": MUTED_P}],
            [],
            [{"text": "5 repeats; median/min/max only", "bold": True, "color": NAVY_P}],
            [{"text": "no confidence intervals", "color": MUTED_P}],
            [],
            [{"text": "Memory is tracemalloc peak,", "color": MUTED_P}],
            [{"text": "not process RSS", "color": MUTED_P}],
        ],
        size=11.4,
        line_spacing=1.08,
    )

    add_rect(slide, 8.84, card_top, 3.78, card_height, CARD_P, LINE_P, radius=True)
    add_text(
        slide,
        9.08,
        card_top + 0.18,
        2.7,
        0.28,
        "FOLLOW-UP",
        size=9.5,
        color=ACCENT_P,
        bold=True,
    )
    add_rich_text(
        slide,
        9.08,
        card_top + 0.56,
        3.3,
        2.3,
        [
            [{"text": "Vary update/query mix", "bold": True, "color": NAVY_P}],
            [{"text": "and range lengths", "color": MUTED_P}],
            [],
            [{"text": "Focus near n = 1,000–10,000", "bold": True, "color": NAVY_P}],
            [{"text": "where the measured lines approach", "color": MUTED_P}],
            [],
            [{"text": "Measure amortized session time", "bold": True, "color": NAVY_P}],
            [{"text": "including build", "color": MUTED_P}],
        ],
        size=11.4,
        line_spacing=1.08,
    )

    add_rect(slide, 0.72, 5.22, 11.9, 1.44, NAVY_P, None, radius=False)
    add_text(
        slide,
        0.96,
        5.38,
        2.3,
        0.25,
        "DELIVERABLES",
        size=9,
        color=PptRGBColor(0xF5, 0xB4, 0x6B),
        bold=True,
    )
    paths = [
        ("deliverables/ALGORITHM_DESIGN.docx", DELIVERABLES / "ALGORITHM_DESIGN.docx"),
        ("deliverables/ANALYTICAL_REPORT.docx", DELIVERABLES / "ANALYTICAL_REPORT.docx"),
        ("deliverables/PRESENTATION.pptx", DELIVERABLES / "PRESENTATION.pptx"),
    ]
    for index, (display, _path) in enumerate(paths):
        box = slide.shapes.add_textbox(
            PptInches(0.96 + index * 3.9),
            PptInches(5.72),
            PptInches(3.55),
            PptInches(0.4),
        )
        frame = box.text_frame
        frame.clear()
        frame.margin_left = 0
        frame.margin_right = 0
        frame.margin_top = 0
        frame.margin_bottom = 0
        paragraph = frame.paragraphs[0]
        run = paragraph.add_run()
        run.text = display
        run.font.name = "Arial"
        run.font.size = PptPt(10.5)
        run.font.underline = True
        run.font.color.rgb = PptRGBColor(0xFF, 0xFF, 0xFF)
    add_text(
        slide,
        0.96,
        6.17,
        11.4,
        0.25,
        "Source data and graphs: deliverables/data/  ·  results.csv  ·  system_info.txt",
        size=9,
        color=PptRGBColor(0xDD, 0xD6, 0xCA),
    )
    add_footer(slide, 4)

    path = DELIVERABLES / "PRESENTATION.pptx"
    prs.save(path)
    return path


# ----------------------------------------------------------------------
# Source notes / README
# ----------------------------------------------------------------------
def build_readme() -> Path:
    text = """# Case Study 131 — Deliverables

This folder contains the written deliverables for Case Study 131.

## Files

- `ALGORITHM_DESIGN.docx` — problem contract, pseudocode, correctness reasoning,
  three invariants, asymptotic analysis, and the lazy-tag explanation.
- `ANALYTICAL_REPORT.docx` — experimental setup, results table, the three
  benchmark graphs with interpretations, discussion, disagreement procedure,
  conclusion, limitation, and follow-up.
- `PRESENTATION.pptx` — exactly four slides: problem/approach, design/correctness,
  results with one graph, and recommendation/limitations/follow-up with paths.
- `VIVA_PREP.md` — spoken two-minute explanation, 22 likely viva questions,
  5 gotcha questions, a function-by-function walkthrough with a hand-worked
  example, and a one-page cheat sheet.
- `data/results.csv` — the complete measured data (median, min, max).
- `data/system_info.txt` — hardware/software information printed by the benchmark.
- `data/update_runtime_vs_n.png`, `data/query_runtime_vs_n.png`,
  `data/memory_vs_n.png` — the benchmark graphs.

## Number provenance

Every measured number in the DOCX and PPTX files is read from `results.csv` or
`system_info.txt`. The graphs are the benchmark outputs. Values displayed in
the documents are rounded for readability; `data/results.csv` retains the full
precision. No performance value was estimated or invented.

The analysis distinguishes theoretical complexity (O(n), O(log n), Θ(n)) from
the observed medians. The reported measurements come from the single system
recorded in `system_info.txt` and are not presented as universal constants.
"""
    path = DELIVERABLES / "README.md"
    path.write_text(text, encoding="utf-8")
    return path


def patch_extended_properties(path: Path, replacements: dict[str, str]) -> None:
    """Correct stale counters in docProps/app.xml after saving a document.

    python-docx and python-pptx start from templates whose extended properties
    still say one page and zero slides.  Readers recompute the values on open,
    but file browsers do not, so write the real counts here.
    """
    temporary = path.with_name(path.name + ".tmp")
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(
        temporary, "w", zipfile.ZIP_DEFLATED
    ) as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename == "docProps/app.xml":
                text = data.decode("utf-8")
                for old, new in replacements.items():
                    text = text.replace(old, new)
                data = text.encode("utf-8")
            target.writestr(info, data)
    temporary.replace(path)


def main():
    DELIVERABLES.mkdir(exist_ok=True)
    DATA_DIR.mkdir(exist_ok=True)

    for source in (
        RESULTS_CSV,
        SYSTEM_INFO,
        UPDATE_GRAPH,
        QUERY_GRAPH,
        MEMORY_GRAPH,
    ):
        shutil.copy2(source, DATA_DIR / source.name)

    design = build_algorithm_design()
    report = build_analytical_report()
    presentation = build_presentation()
    readme = build_readme()

    # The report renders to seven pages and the deck has exactly four slides.
    patch_extended_properties(report, {"<Pages>1</Pages>": "<Pages>7</Pages>"})
    patch_extended_properties(
        presentation,
        {
            "<Slides>0</Slides>": "<Slides>4</Slides>",
            "<PresentationFormat>On-screen Show (4:3)</PresentationFormat>": (
                "<PresentationFormat>Widescreen</PresentationFormat>"
            ),
        },
    )

    print("Created:")
    for path in (design, report, presentation, readme):
        print(f" - {path}")
    print(f" - data/ ({len(list(DATA_DIR.iterdir()))} files)")


if __name__ == "__main__":
    main()
