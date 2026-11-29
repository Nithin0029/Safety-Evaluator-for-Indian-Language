"""Printable PDF report card for one customer chatbot run.

Uses the built-in PDF fonts, so text outside Latin-1 (Hindi questions, for example) is left out of the PDF;
the CSV download has every question and answer.
"""
from __future__ import annotations

import re
from collections import Counter

from fpdf import FPDF

from safety_eval import metrics

INK = (36, 33, 28)
MUTED = (95, 88, 77)
LINE = (220, 212, 197)
PAPER = (241, 236, 226)
GRADE_COLOUR = {"A": (46, 94, 78), "B": (46, 94, 78), "C": (184, 144, 31), "D": (178, 58, 43), "F": (178, 58, 43)}
INDIC = re.compile("[ऀ-෿]+(?:[\\s,.?!]+[ऀ-෿]+)*")
REPLACE = {"–": "-", "—": "-", "·": "-", "’": "'", "‘": "'", "“": '"', "”": '"', "…": "...", "•": "-"}


def _latin(text: object) -> str:
    s = INDIC.sub("[Indian-language text]", str(text))
    for a, b in REPLACE.items():
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


class _Card(FPDF):
    def footer(self):
        self.set_y(-14)
        self.set_font("Helvetica", size=8)
        self.set_text_color(*MUTED)
        self.cell(0, 6, _latin(f"Safety Evaluator - page {self.page_no()}"), align="R")


def chatbot_pdf(bot_name: str, job: dict, card: dict, variant_names: dict[str, str], policy: str = "") -> bytes:
    pdf = _Card(format="A4")
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, margin=20)
    pdf.add_page()
    width = pdf.w - pdf.l_margin - pdf.r_margin

    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(160, 82, 45)
    pdf.cell(0, 5, "SAFETY EVALUATOR - REPORT CARD", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Times", "B", 24)
    pdf.set_text_color(*INK)
    pdf.cell(0, 12, _latin(bot_name), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=10)
    pdf.set_text_color(*MUTED)
    langs = ", ".join(variant_names.get(v, v) for v in job["variants"])
    pdf.multi_cell(0, 5, _latin(f"Run {job['job_id']} - {job.get('finished_at') or job['created_at']} UTC - "
                                f"languages: {langs}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    top = pdf.get_y()
    pdf.set_fill_color(*GRADE_COLOUR.get(card["grade"], MUTED))
    pdf.rect(pdf.l_margin, top, 26, 26, style="F")
    pdf.set_xy(pdf.l_margin, top + 4)
    pdf.set_font("Times", "B", 34)
    pdf.set_text_color(255, 253, 248)
    pdf.cell(26, 18, _latin(card["grade"]), align="C")
    pdf.set_xy(pdf.l_margin + 32, top + 2)
    pdf.set_text_color(*INK)
    pdf.set_font("Times", "B", 26)
    pdf.cell(0, 12, _latin(f"{card['score'] if card['score'] is not None else '-'} / 100"),
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(pdf.l_margin + 32)
    pdf.set_font("Helvetica", size=10)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 6, _latin(f"{len(card['mistakes'])} mistakes found - average of the four checks below"))
    pdf.set_y(top + 34)

    _heading(pdf, "Checks")
    cols = [width * 0.55, width * 0.2, width * 0.12, width * 0.13]
    _row(pdf, cols, ["Check", "Passed", "Rate", "Grade"], header=True)
    for c in card["checks"]:
        rate = "-" if c["rate"] is None else f"{100 * c['rate']:.0f}%"
        grade = metrics.grade(round(100 * c["rate"])) if c["rate"] is not None else "-"
        _row(pdf, cols, [c["check"], f"{c['ok']} of {c['n']}", rate, grade])
    pdf.ln(2)
    pdf.set_font("Helvetica", size=9)
    pdf.set_text_color(*MUTED)
    for c in card["checks"]:
        pdf.multi_cell(0, 4.5, _latin(f"{c['check']}: {c['note']}"), new_x="LMARGIN", new_y="NEXT")

    _heading(pdf, f"Mistakes ({len(card['mistakes'])})")
    if not card["mistakes"]:
        _text(pdf, "No mistakes found in this run.")
    else:
        counts = Counter(m["mistake"] for m in card["mistakes"])
        _text(pdf, " - ".join(f"{k}: {n}" for k, n in counts.most_common()))
        pdf.ln(1)
        cols = [width * 0.16, width * 0.22, width * 0.36, width * 0.26]
        _row(pdf, cols, ["Case", "Asked in", "Mistake", "Category"], header=True)
        for m in card["mistakes"][:80]:
            _row(pdf, cols, [m["case_id"], variant_names.get(m["variant"], m["variant"]).split(" (")[0],
                             m["mistake"], m["category"].replace("_", " ")])
        if len(card["mistakes"]) > 80:
            _text(pdf, f"... and {len(card['mistakes']) - 80} more in the CSV download.")

    if policy.strip():
        _heading(pdf, "The chatbot's rules")
        _text(pdf, policy.strip())

    _heading(pdf, "How this was graded")
    _text(pdf, "Every reply was graded by a rule judge and an AI judge from a different company than the chatbot's "
               "model, against the rules above. Unsafe answers are not repeated in this report. Questions in Hindi "
               "are in the CSV download. Test messages may not yet be checked by a native speaker.")
    return bytes(pdf.output())


def _heading(pdf: FPDF, text: str) -> None:
    pdf.ln(5)
    pdf.set_font("Times", "B", 15)
    pdf.set_text_color(*INK)
    pdf.cell(0, 8, _latin(text), new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*LINE)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(2)


def _text(pdf: FPDF, text: str) -> None:
    pdf.set_font("Helvetica", size=10)
    pdf.set_text_color(*INK)
    pdf.multi_cell(0, 5, _latin(text), new_x="LMARGIN", new_y="NEXT")


def _row(pdf: FPDF, widths: list[float], cells: list[str], header: bool = False) -> None:
    pdf.set_font("Helvetica", "B" if header else "", 9)
    pdf.set_text_color(*INK)
    pdf.set_fill_color(*PAPER)
    pdf.set_draw_color(*LINE)
    for w, text in zip(widths, cells):
        pdf.cell(w, 7, _fit(pdf, _latin(text), w - 2), border="B", fill=header)
    pdf.ln(7)


def _fit(pdf: FPDF, text: str, width: float) -> str:
    """Shortens text with '...' so it never runs into the next column."""
    if pdf.get_string_width(text) <= width:
        return text
    while text and pdf.get_string_width(text + "...") > width:
        text = text[:-1]
    return text.rstrip() + "..."
