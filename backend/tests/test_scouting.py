from pathlib import Path

from backend.app.agents.scouting import analyst_agent, brief_agent, discovery_agent
from backend.app.core.llm import LLM
from backend.app.data.store import ROOT, ingest
from backend.app.tools.scouting import MockSearch, PurseTool, StatsTool


def test_offline_scouting(tmp_path: Path) -> None:
    database = tmp_path / "stats.sqlite"
    ingest(database, ROOT / "data/sample", ROOT / "data/sample/auction_pool.csv")
    brief = "We lost our specialist. Find an Indian seamer under Rs 4 Cr strong at the death."
    profile, usage, fallback = brief_agent(brief, LLM())
    assert not profile.clarification and not fallback and usage.input_tokens
    stats = StatsTool(database)
    pool = discovery_agent(profile, stats)
    assert pool and all(not p.is_overseas and p.base_price_cr <= 4 for p in pool)
    ranked = analyst_agent(profile, pool, stats)
    assert ranked and ranked[0]["claims"][0]["citation"].startswith("stat:")
    assert PurseTool().get("CSK").purse_cr == 5
    assert MockSearch().search(brief) == []
    assert brief_agent("Find talent", LLM())[0].clarification
