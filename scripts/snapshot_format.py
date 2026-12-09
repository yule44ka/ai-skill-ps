"""Convert captured source material into readable Markdown."""

from collections import Counter
from html import escape
from io import BytesIO
from itertools import groupby
import re
from xml.etree import ElementTree
from zipfile import ZipFile

import pdfplumber
from bs4 import BeautifulSoup
from markdownify import MarkdownConverter
from pdfminer.layout import LTChar, LTTextBox


WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# The training PDFs encode these punctuation marks in their embedded font.
TRAINING_PUNCTUATION = str.maketrans({"\ue081": "(", "\ue088": "-", "\ue092": ":"})
BULLET = re.compile(r"^[●•▪◦]\s*")
MARKDOWN = MarkdownConverter(heading_style="ATX", bullets="-", escape_misc=False, newline_style="backslash")


def markdown(content):
    result = MARKDOWN.convert_soup(content)
    result = "\n".join(line.rstrip() for line in result.splitlines())
    result = re.sub(r"(\]\([^\n]*?\))(?=\[)", r"\1 ", result)
    # Keep emphasis delimiters off the middle of words split by the landing-page editor.
    result = re.sub(r"\*\*([^*\n]+?)(\s+)([A-Za-z]+)\*\*(?=[a-z])", r"**\1**\2\3", result)
    return re.sub(r"\n{3,}", "\n\n", result).strip()


def normalize_headings(content):
    previous = 1
    for heading in content.select("h1, h2, h3, h4, h5, h6"):
        level = max(2, min(int(heading.name[1]), previous + 1))
        heading.name = f"h{level}"
        previous = level


def markdown_table(rows, training=False):
    def format_row(row):
        cells = [normalize_pdf_text(cell or "", training).replace("|", r"\|") for cell in row]
        return "| " + " | ".join(cells) + " |"

    if not any(rows[0]):
        rows[0] = [f"Column {i}" for i in range(1, len(rows[0]) + 1)]
    return "\n".join([format_row(rows[0]), format_row(["---"] * len(rows[0])),
                      *(format_row(row) for row in rows[1:])])


def normalize_pdf_text(text, training):
    if training:
        text = text.translate(TRAINING_PUNCTUATION)
    return " ".join(text.split())


def pdf_page(page, training, words):
    tables = []
    for table in page.find_tables():
        if len(table.columns) < 2:
            continue
        rows = [row for row in table.extract(x_tolerance=1.5) if any(row)]
        if len(rows) >= 2:
            tables.append((table.bbox, rows))
    # Read each table once, then remove its glyphs from the regular text flow.
    def outside_tables(obj):
        if obj["object_type"] != "char":
            return True
        x = (obj["x0"] + obj["x1"]) / 2
        y = (obj["top"] + obj["bottom"]) / 2
        return not any(x0 <= x <= x1 and y0 <= y <= y1 for (x0, y0, x1, y1), _ in tables)

    lines = page.filter(outside_tables).extract_text_lines(x_tolerance=1.5)
    sizes = Counter(round(char["size"]) for line in lines for char in line["chars"])
    body_size = sizes.most_common(1)[0][0] if sizes else 10
    elements = [(line["top"], line, None) for line in lines]
    for bbox, rows in tables:
        if training and rows and rows[0][0] == "Service Code":
            rows.insert(0, ["Field", "Value"])
        elements.append((bbox[1], None, markdown_table(rows, training)))

    blocks = []
    previous_top = None
    for top, line, table in sorted(elements, key=lambda item: item[0]):
        if line is None:
            if table:
                blocks.append(("table", table))
            previous_top = None
            continue
        text = normalize_pdf_text(line["text"], training)
        if not text or (text.isdecimal() and top > page.height * 0.9):
            continue
        size = max(char["size"] for char in line["chars"])
        if (size >= body_size * 1.25 and len(text) < 110) or re.fullmatch(r"\d+\. [A-Z][A-Z ,&-]+", text):
            blocks.append(("heading", f"### {text}"))
        elif BULLET.match(text):
            blocks.append(("bullet", "- " + BULLET.sub("", text)))
        elif (previous_top is not None and top - previous_top <= body_size * 1.65
              and blocks[-1][0] in {"paragraph", "bullet"} and not re.match(r"^\d+\.\d+\.", text)):
            kind, prior = blocks.pop()
            if prior.endswith("-") and (match := re.search(r"([a-z]+)-$", prior, re.I)):
                next_word = re.match(r"[a-z]+", text, re.I)
                combined = (match[1] + next_word[0]).lower() if next_word else ""
                if combined in words:
                    prior = prior[:-1]
                separator = "" if next_word else " "
            else:
                separator = " "
            blocks.append((kind, prior + separator + text))
        else:
            blocks.append(("paragraph", re.sub(r"^(\d+)\. ", r"\1\\. ", text)))
        previous_top = top

    result = []
    prior_kind = None
    for kind, text in blocks:
        if prior_kind is not None:
            result.append("\n" if kind == prior_kind == "bullet" else "\n\n")
        result.append(text)
        prior_kind = kind
    return "".join(result)


def publication_page(page):
    # Keep sidebars and columns in separate text boxes instead of joining
    # unrelated fragments that happen to sit on the same baseline.
    boxes = []
    sizes = Counter()
    for box in page.layout:
        if not isinstance(box, LTTextBox):
            continue
        text = normalize_pdf_text(box.get_text(), training=False)
        if not text:
            continue
        fonts = Counter(round(char.size) for line in box for char in line if isinstance(char, LTChar))
        sizes.update(fonts)
        size = fonts.most_common(1)[0][0] if fonts else 0
        boxes.append((text, size))
    body_size = sizes.most_common(1)[0][0] if sizes else 0
    blocks = []
    bullet_only = False
    for text, size in boxes:
        if BULLET.fullmatch(text):
            bullet_only = True
            continue
        if bullet_only or BULLET.match(text):
            blocks.append("- " + BULLET.sub("", text))
        elif size > body_size * 1.25 and len(text) < 110 and not text.endswith((".", ",")):
            blocks.append(f"### {text}")
        else:
            blocks.append(text)
        bullet_only = False
    return "\n\n".join(blocks) or (page.extract_text(x_tolerance=1.5) or "")


def pdf_markdown(payload, training, publication=False):
    layout = {"char_margin": 1.4, "line_margin": 0.35, "word_margin": 0.12} if publication else None
    with pdfplumber.open(BytesIO(payload), unicode_norm="NFC", laparams=layout) as pdf:
        if publication:
            pages = [publication_page(page) for page in pdf.pages]
        else:
            words = {
                word.lower()
                for page in pdf.pages
                for word in re.findall(r"[a-z]{3,}", page.extract_text(x_tolerance=1.5) or "", re.I)
            }
            pages = [pdf_page(page, training, words) for page in pdf.pages]
    return "\n\n".join(f"## Page {i}\n\n{text}" for i, text in enumerate(pages, 1) if text)


def word_paragraph(paragraph):
    runs = []
    for run in paragraph.iter(WORD_NS + "r"):
        parts = []
        for element in run:
            if element.tag == WORD_NS + "t":
                parts.append(escape(element.text or ""))
            elif element.tag in {WORD_NS + "br", WORD_NS + "cr"}:
                parts.append("<br>")
            elif element.tag == WORD_NS + "tab":
                parts.append(" ")
        tags = []
        for tag, name in (("b", "strong"), ("i", "em")):
            style = run.find(f"{WORD_NS}rPr/{WORD_NS}{tag}")
            if style is not None and style.get(WORD_NS + "val") not in {"0", "false", "off"}:
                tags.append(name)
        if parts:
            runs.append((tuple(tags), "".join(parts)))

    spans = []
    for tags, group in groupby(runs, key=lambda run: run[0]):
        text = "".join(text for _, text in group)
        for name in tags:
            text = f"<{name}>{text}</{name}>"
        spans.append(text)
    style = paragraph.find(f"{WORD_NS}pPr/{WORD_NS}pStyle")
    heading = re.fullmatch(r"Heading([1-6])", style.get(WORD_NS + "val", "") if style is not None else "")
    tag = f"h{heading[1]}" if heading else "p"
    return f"<{tag}>{''.join(spans)}</{tag}>"


def word_markdown(payload):
    with ZipFile(BytesIO(payload)) as docx:
        body = ElementTree.fromstring(docx.read("word/document.xml")).find(WORD_NS + "body")
    blocks = []
    for element in body:
        if element.tag == WORD_NS + "p":
            blocks.append(word_paragraph(element))
        elif element.tag == WORD_NS + "tbl":
            rows = []
            for row in element.findall(WORD_NS + "tr"):
                cells = ["".join(word_paragraph(p) for p in cell.findall(WORD_NS + "p"))
                         for cell in row.findall(WORD_NS + "tc")]
                rows.append("<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>")
            blocks.append("<table>" + "".join(rows) + "</table>")
    content = BeautifulSoup("".join(blocks), "html.parser")
    normalize_headings(content)
    return markdown(content)
