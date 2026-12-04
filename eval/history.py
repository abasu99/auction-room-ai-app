"""Measure historical handbook retrieval and check cited scouting claims against SQLite."""

from pathlib import Path
from tempfile import TemporaryDirectory

from backend.app.agents.scouting import analyst_agent, brief_agent, discovery_agent
from backend.app.core.llm import LLM
from backend.app.data.store import ROOT, ingest
from backend.app.history.build import BUNDLED_ARCHIVE, build_history
from backend.app.history.tools import History
from backend.app.rag.chat import HANDBOOK, retrieve_question
from backend.app.rag.index import EvidenceIndex
from backend.app.rag.pdf import handbook_pages
from backend.app.tools.scouting import StatsTool
from eval.chat_retrieval import CASES as ORIGINAL

CASES = (
    ("IPL 2022 season standings with points and net run rate", "season-2022"),
    ("IPL 2023 season standings champion and wicket leader", "season-2023"),
    ("IPL 2024 season standings no result points and net run rate", "season-2024"),
    ("IPL 2025 season standings with league table points", "season-2025"),
    ("IPL 2026 season standings team points and NRR", "season-2026"),
    ("Gujarat Titans recorded match squads and NRR in 2022", "team-2022-GT"),
    ("Mumbai Indians recorded match squads and NRR in 2024", "team-2024-MI"),
    ("Rajasthan Royals recorded match squads and NRR in 2025", "team-2025-RR"),
    ("T Natarajan IPL economy and death overs across seasons", "player-ce794613"),
    ("Avesh Khan innings and death economy over IPL seasons", "player-eef2536f"),
    ("Sandeep Sharma wickets and death economy in multiple seasons", "player-ce820073"),
    ("Wankhede Stadium average first innings score and chasing win percentage across seasons", None),
)

BRIEFS = tuple(
    f"Find a consistent Indian {role} for the {phase} across the last {years} seasons under Rs 4 Cr."
    for role, phase in (("seamer", "death"), ("bowler", "powerplay"), ("spinner", "middle"),
                        ("batter", "powerplay"), ("batter", "middle"))
    for years in ("three", "five")
) + ("Find a consistent Indian seamer for the death against Mumbai Indians across the last three seasons under Rs 4 Cr.",)


def measure(documents: list[dict], cases: tuple, *, legacy: bool = False) -> tuple[float, float]:
    index = EvidenceIndex(documents)
    ranks = []
    for query, expected in cases:
        def matches(chunk: dict) -> bool:
            if legacy:
                return chunk["id"].split(":")[0] == expected
            if expected is None:
                return chunk["doc_type"] == "venue" and chunk["venue"].split(",", 1)[0] == "Wankhede Stadium"
            return chunk["document_id"] == expected

        found = retrieve_question(index, query, limit=5)
        ranks.append(next((rank for rank, chunk in enumerate(found, 1) if matches(chunk)), 0))
    return sum(0 < rank <= 3 for rank in ranks) / len(ranks), sum(1 / rank for rank in ranks if rank) / len(ranks)


def run() -> None:
    documents = handbook_pages(HANDBOOK)
    baseline = documents[:8]
    rows = []
    for label, index in (("Auction-era handbook", baseline), ("Expanded handbook", documents)):
        for group, cases in (("Original", ORIGINAL), ("Historical", CASES)):
            hit, mrr = measure(index, cases, legacy=group == "Original")
            rows.append(f"| {label} | {group} ({len(cases)}) | {hit:.3f} | {mrr:.3f} |")
            if label == "Expanded handbook":
                assert hit >= 0.75 and mrr >= 0.65, (group, hit, mrr)
    brief_rows = []
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        build_history(tmp / "history.sqlite", BUNDLED_ARCHIVE)
        history = History(tmp / "history.sqlite")
        stats = StatsTool(tmp / "stats.sqlite")
        ingest(stats.path, ROOT / "data/sample", ROOT / "data/sample/auction_pool.csv")
        for text in BRIEFS:
            profile, _, _ = brief_agent(text, LLM())
            assert not profile.clarification and profile.history_seasons
            shortlist = analyst_agent(profile, discovery_agent(profile, stats), stats, history=history, brief=text)
            assert shortlist, text
            for player in shortlist:
                phases = {row["id"]: row for row in history.get_player_history(player["player_id"])["phases"]}
                if "against Mumbai Indians" in text:
                    context = history.contextual_phases(player["player_id"], "bowling", "death", None, "MI")
                    assert any(row["split"] == "context" for row in player["stats"])
                    phases.update((row["id"], row) for row in context)
                assert len(player["claims"]) >= 2
                for claim in player["claims"]:
                    record = phases[claim["citation"]]
                    assert record["season"] in history.years[-profile.history_seasons:]
                    assert record["phase"] == profile.phase and record["meets_minimum"]
                    assert str(record["rate"]) in claim["text"] and str(record["balls"]) in claim["text"]
            brief_rows.append(f"| {text} | {len(shortlist)} | Pass |")
    report = "\n".join([
        "# Historical handbook evaluation", "",
        "| Corpus | Queries | Hit@3 | MRR@5 |", "| --- | --- | ---: | ---: |", *rows, "",
        "| Historical brief | Eligible cited players | Result |", "| --- | ---: | --- |", *brief_rows, "",
    ])
    (ROOT / "eval/HISTORY_REPORT.md").write_text(report)
    print(report)


if __name__ == "__main__":
    run()
