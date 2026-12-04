from collections import Counter
from io import BytesIO
from typing import Any

from reportlab.lib.styles import getSampleStyleSheet  # type: ignore[import-untyped]
from reportlab.platypus import (  # type: ignore[import-untyped]
    PageBreak, Paragraph, SimpleDocTemplate,
)
from xml.sax.saxutils import escape


def budget_agent(team: dict[str, Any], shortlist: list[dict[str, Any]],
                 max_squad: int, max_overseas: int) -> list[dict[str, Any]]:
    roles = Counter(item.get("role") for item in team["squad"])
    result = []
    for player in shortlist:
        reasons = []
        if len(team["squad"]) >= max_squad:
            reasons.append("Squad full")
        if player["is_overseas"] and team["overseas_count"] >= max_overseas:
            reasons.append("Overseas slots full")
        if player["base_price_cr"] > team["purse_cr"]:
            reasons.append("Base price exceeds remaining purse")
        result.append({"player_id": player["player_id"], "eligible": not reasons,
                       "reasons": reasons, "historical_price": player.get("historical_price"), "same_role_count": roles[player["role"]] if roles[None] == 0 else None})
    return result


def bidding_agent(shortlist: list[dict[str, Any]], budget: list[dict[str, Any]],
                  purse: float, cap: float) -> list[dict[str, Any]]:
    eligible = {row["player_id"] for row in budget if row["eligible"]}
    return [
        {"player_id": player["player_id"], "name": player["name"], "rank": rank,
         "base_price_cr": player["base_price_cr"], "historical_price": player.get("historical_price"),
         "ceiling_cr": round(min(purse, cap, player["base_price_cr"] * 2), 2),
         "reason": "Capped at the lowest of purse, brief cap and twice the listed base price."}
        for rank, player in enumerate(
            (item for item in shortlist if item["player_id"] in eligible), 1
        )
    ]


def outreach_agent(bids: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"player_id": row["player_id"], "subject": f"Scouting outreach for {row['name']}",
             "body": f"Hello, our scouting team would like to discuss an IPL opportunity with {row['name']}. "
                     "Please let us know the best way to follow up."} for row in bids]


def report_agent(team: str, shortlist: list[dict[str, Any]],
                 bids: list[dict[str, Any]], *, live_data: bool = False,
                 pool_season: int | None = None) -> dict[str, str]:
    source = "Configured auction inputs." if live_data else "Synthetic auction inputs."
    if pool_season:
        source = f"Player pool and reserve prices are from the IPL {pool_season} auction."
    reports = {"board": f"# {team} auction board\n\n"
               f"{source} Historical statistics from Cricsheet.\n\n" +
               ("\n".join(f"- {bid['rank']}. {bid['name']}: up to Rs {bid['ceiling_cr']} Cr"
                          for bid in bids) or "No approved bid targets.")}
    ceilings = {bid["player_id"]: bid["ceiling_cr"] for bid in bids}
    for player in shortlist:
        claims = "\n".join(f"- {item['text']} [{item['citation']}]" for item in player["claims"])
        docs = "\n".join(f"- {chunk['text']} [{chunk['id']}]"
                         + (" (synthetic scouting note)" if chunk.get("synthetic") else "")
                         for chunk in player["evidence"])
        bid = ceilings.get(player["player_id"])
        recommendation = f"Approved ceiling: Rs {bid} Cr" if bid else "No approved ceiling."
        reports[player["player_id"]] = (
            f"# {player['name']}\n\n{recommendation}\n\n{claims}\n\n"
            f"{docs or player['evidence_note']}"
        )
    return reports


def render_pdf(reports: dict[str, str]) -> bytes:
    output = BytesIO()
    style = getSampleStyleSheet()
    sections: list[Any] = []
    for markdown in reports.values():
        if sections:
            sections.append(PageBreak())
        for line in markdown.splitlines():
            if line.strip():
                sections.append(Paragraph(escape(line.lstrip("# ")),
                                          style["Heading1"] if line.startswith("# ") else style["BodyText"]))
    SimpleDocTemplate(output).build(sections)
    return output.getvalue()
