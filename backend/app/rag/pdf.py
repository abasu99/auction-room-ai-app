"""Extract citable sections from AuctionForge's text-searchable handbook."""

from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pypdf import PdfReader


def handbook_pages(path: Path) -> list[dict[str, Any]]:
    documents: list[dict[str, Any]] = []
    reader = PdfReader(path)
    for page_number, page in enumerate(reader.pages, 1):
        if page_number == 1:  # The cover contains navigation and no answer passages.
            continue
        links: list[str] = []
        for ref in page.get("/Annots", []):
            action = ref.get_object().get("/A", {})
            if action.get("/S") == "/URI":
                url = str(action.get("/URI", ""))
                parsed = urlsplit(url)
                if parsed.scheme != "https" or not parsed.hostname:
                    raise ValueError(f"Invalid official publication URL on handbook page {page_number}")
                links.append(url)

        headings: list[str] = []
        body: list[str] = []
        sections: list[tuple[str, str, str]] = []

        def collect(text: str, _cm: Any, _tm: Any, _font: Any, size: float) -> None:
            line = " ".join(text.split())
            if not line:
                return
            if size == 24:
                headings.append(line)
            elif size == 13:
                body.append(line)
            elif line.startswith("Source date: "):
                published = date.fromisoformat(line.removeprefix("Source date: ")).isoformat()
                if not headings or not body:
                    raise ValueError(f"Incomplete section on handbook page {page_number}")
                sections.append((" ".join(headings), " ".join(body), published))
                headings.clear()
                body.clear()

        page.extract_text(visitor_text=collect)
        if headings or body or not sections or len(links) != len(sections):
            raise ValueError(f"Handbook sections and source links differ on page {page_number}")
        for number, ((title, body_text, published), source) in enumerate(zip(sections, links, strict=True), 1):
            documents.append({
                "id": f"handbook-p{page_number}-s{number}",
                "title": title, "source": source, "date": published,
                "page": page_number, "synthetic": False, "text": body_text,
            })
    if not documents:
        raise ValueError("The IPL handbook has no extractable sections")
    return documents
