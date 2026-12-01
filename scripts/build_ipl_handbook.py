"""Build the text-searchable IPL handbook from the attributed editorial summaries."""

import json
from xml.sax.saxutils import escape

from reportlab.lib import colors  # type: ignore[import-untyped]
from reportlab.lib.pagesizes import A4  # type: ignore[import-untyped]
from reportlab.lib.styles import ParagraphStyle  # type: ignore[import-untyped]
from reportlab.pdfgen import canvas  # type: ignore[import-untyped]
from reportlab.platypus import Paragraph  # type: ignore[import-untyped]

from backend.app.data.store import ROOT

KNOWLEDGE = ROOT / "data/knowledge"
NAVY = colors.HexColor("#152747")
INK = colors.HexColor("#1C2D47")
MUTED = colors.HexColor("#4B5B70")
GREEN = colors.HexColor("#11624F")
LINE = colors.HexColor("#C7DCD7")
PAPER = colors.HexColor("#FBFAF6")
WIDTH, HEIGHT = A4

TITLE = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=24, leading=29, textColor=NAVY)
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=13, leading=20, textColor=INK)


def build() -> None:
    records = [json.loads(line) for line in (KNOWLEDGE / "ipl.jsonl").read_text().splitlines() if line.strip()]
    document = canvas.Canvas(str(KNOWLEDGE / "ipl-handbook.pdf"), pagesize=A4, invariant=1)
    document.setTitle("IPL Handbook")
    document.setAuthor("AuctionForge")
    page_count = 1 + (len(records) + 1) // 2

    def page_frame(page: int) -> None:
        document.setFillColor(PAPER)
        document.rect(0, 0, WIDTH, HEIGHT, fill=1, stroke=0)
        document.setFillColor(GREEN)
        document.rect(0, HEIGHT - 9, WIDTH, 9, fill=1, stroke=0)
        document.setFont("Helvetica-Bold", 10)
        document.drawString(48, HEIGHT - 46, "AUCTIONFORGE / IPL HANDBOOK")
        document.setStrokeColor(LINE)
        document.line(48, 58, WIDTH - 48, 58)
        document.setFillColor(MUTED)
        document.setFont("Helvetica", 9)
        document.drawString(48, 38, "AUCTIONFORGE")
        document.drawRightString(WIDTH - 48, 38, f"{page} / {page_count}")

    def paragraph(text: str, style: ParagraphStyle, top: float) -> float:
        item = Paragraph(escape(text), style)
        _, height = item.wrap(WIDTH - 96, HEIGHT)
        bottom = top - height
        item.drawOn(document, 48, bottom)
        return bottom

    page_frame(1)
    document.bookmarkPage("contents")
    document.addOutlineEntry("Contents", "contents")
    document.setFillColor(NAVY)
    document.setFont("Helvetica-Bold", 52)
    document.drawString(48, 709, "IPL Handbook")
    paragraph("Auction announcements, league regulations and the 2026 final", BODY, 683)
    paragraph(
        "An AuctionForge reference assembled from official IPL publications. Each section links to its source.",
        BODY, 630,
    )
    document.setFillColor(GREEN)
    document.setFont("Helvetica-Bold", 14)
    document.drawString(48, 537, "Contents")
    for number, item in enumerate(records):
        y = 503 - number * 40
        document.setStrokeColor(LINE)
        document.line(48, y - 11, WIDTH - 48, y - 11)
        document.setFont("Helvetica", 11)
        document.setFillColor(INK)
        document.drawString(48, y, item["title"])
        document.setFont("Helvetica-Bold", 11)
        document.drawRightString(WIDTH - 48, y, str(number // 2 + 2))
        document.linkRect("", f"topic-page-{number // 2 + 2}", (48, y - 9, WIDTH - 48, y + 13),
                          relative=0, thickness=0)
    document.showPage()

    for offset in range(0, len(records), 2):
        page = offset // 2 + 2
        page_frame(page)
        document.bookmarkPage(f"topic-page-{page}")
        items = records[offset:offset + 2]
        document.addOutlineEntry(items[0]["title"], f"topic-page-{page}")
        top = HEIGHT - 92
        for item in items:
            top = paragraph(item["title"], TITLE, top)
            top = paragraph(item["text"], BODY, top - 21)
            row = top - 24
            if row < 88:
                raise ValueError(f"Handbook section exceeds its page: {item['title']}")
            document.setFont("Helvetica", 10)
            document.setFillColor(MUTED)
            document.drawString(48, row, f"Source date: {item['date']}")
            document.setFillColor(GREEN)
            document.setFont("Helvetica-Bold", 10)
            document.drawString(48, row - 18, "Official publication")
            document.linkURL(item["source"], (48, row - 23, 159, row - 6), relative=0, thickness=0)
            top = row - 71
        document.showPage()
    document.save()


if __name__ == "__main__":
    build()
