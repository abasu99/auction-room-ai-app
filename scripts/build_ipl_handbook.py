"""Build the text-searchable IPL handbook from the attributed editorial summaries."""

import argparse
import json
from xml.sax.saxutils import escape

from reportlab.lib import colors  # type: ignore[import-untyped]
from reportlab.lib.pagesizes import A4  # type: ignore[import-untyped]
from reportlab.lib.styles import ParagraphStyle  # type: ignore[import-untyped]
from reportlab.pdfgen import canvas  # type: ignore[import-untyped]
from reportlab.platypus import Paragraph  # type: ignore[import-untyped]

from backend.app.data.store import ROOT
from backend.app.history.documents import build_documents
from backend.app.history.store import HISTORY, seasons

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


def build(expanded: bool = False) -> None:
    records = [json.loads(line) for line in (KNOWLEDGE / "ipl.jsonl").read_text().splitlines() if line.strip()]
    for item in records:
        item.update(source_url=item["source"], source="IPL", retrieved_at="2026-12-01",
                    season=2026 if "2026" in item["id"] or item["id"] == "overseas-eleven" else 2027,
                    doc_type="auction" if item["id"].startswith("auction") else "reference",
                    team=None, player_id=None, venue=None, derived_from_stats=False)
    if expanded:
        historical = build_documents(HISTORY, seasons())
        (KNOWLEDGE / "historical.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in historical),
        )
        records.extend(historical)

    pages: list[list[dict]] = []
    total = 0.0
    for row in records:
        height = sum(Paragraph(escape(row[key]), style).wrap(WIDTH - 96, HEIGHT)[1]
                     for key, style in (("title", TITLE), ("text", BODY))) + 116
        if not pages or len(pages[-1]) >= 2 or total + height > HEIGHT - 180:
            pages.append([])
            total = 0
        pages[-1].append(row)
        total += height
    locations = {row["id"]: index for index, page in enumerate(pages, 2) for row in page}
    document = canvas.Canvas(str(KNOWLEDGE / "ipl-handbook.pdf"), pagesize=A4, invariant=1)
    document.setTitle("IPL Handbook")
    document.setAuthor("AuctionForge")
    document.setSubject(json.dumps([{
        key: value for key, value in row.items() if key not in {"text", "title", "date"}
    } for row in records], ensure_ascii=True))
    page_count = 1 + len(pages)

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
    paragraph("Auction announcements, league regulations and historical performance", BODY, 683)
    paragraph(
        "An AuctionForge reference assembled from Cricsheet and official IPL publications. Each section links to its source.",
        BODY, 630,
    )
    document.setFillColor(GREEN)
    document.setFont("Helvetica-Bold", 14)
    document.drawString(48, 537, "Contents")
    entries = records[:8]
    if expanded:
        entries += [next(row for row in records if row["doc_type"] == category)
                    for category in ("season", "team-season", "player", "venue")
                    if any(row["doc_type"] == category for row in records)]
    for number, item in enumerate(entries):
        y = 503 - number * 32
        document.setStrokeColor(LINE)
        document.line(48, y - 11, WIDTH - 48, y - 11)
        document.setFont("Helvetica", 11)
        document.setFillColor(INK)
        label = item["title"]
        if item["doc_type"] in {"season", "team-season", "player", "venue"}:
            label = {"season": "Season summaries", "team-season": "Team seasons",
                     "player": "Player histories", "venue": "Venue profiles"}[item["doc_type"]]
        document.drawString(48, y, label)
        document.setFont("Helvetica-Bold", 11)
        document.drawRightString(WIDTH - 48, y, str(locations[item["id"]]))
        document.linkRect("", f"topic-page-{locations[item['id']]}", (48, y - 9, WIDTH - 48, y + 13),
                          relative=0, thickness=0)
    document.showPage()

    for page, items in enumerate(pages, 2):
        page_frame(page)
        document.bookmarkPage(f"topic-page-{page}")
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
            document.drawString(48, row - 18, "View source")
            document.linkURL(item["source_url"], (48, row - 23, 159, row - 6), relative=0, thickness=0)
            for index, ref in enumerate(item.get("related", [])):
                if ref in locations:
                    link_x = 172 + index * 104
                    label = "Season chapter" if ref.startswith("season-") else "Player chapter"
                    document.drawString(link_x, row - 18, label)
                    document.linkRect("", f"topic-page-{locations[ref]}", (link_x, row - 23, link_x + 95, row - 6),
                                      relative=0, thickness=0)
            top = row - 71
        document.showPage()
    document.save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expanded", action="store_true")
    build(parser.parse_args().expanded)
