import logging
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, TypedDict
from operator import add

import httpx

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from backend.app.agents.auction import bidding_agent, budget_agent, outreach_agent, report_agent
from backend.app.agents.scouting import (
    analyst_agent, brief_agent, discovery_agent, rerank_evidence,
)
from backend.app.core.llm import LLM
from backend.app.core.models import Player, PlayerProfile
from backend.app.data.store import ROOT
from backend.app.rag.index import EvidenceIndex
from backend.app.tools.replay import diff
from backend.app.tools.outreach import CalendarTool, GoogleCalendar, MockCalendar
from backend.app.tools.scouting import BraveSearch, MockSearch, PurseTool, SearchTool, StatsTool

logger = logging.getLogger("auctionforge")


class AuctionState(TypedDict, total=False):
    run_id: str
    brief: str
    team: str
    profile: dict[str, Any]
    longlist: list[dict[str, Any]]
    shortlist: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    budget_analysis: list[dict[str, Any]]
    bid_plan: list[dict[str, Any]]
    drafts: list[dict[str, Any]]
    outreach: list[str]
    approvals: Annotated[list[dict[str, Any]], add]
    dossiers: dict[str, str]
    events: Annotated[list[dict[str, Any]], add]
    errors: Annotated[list[str], add]
    usage: Annotated[list[dict[str, Any]], add]
    step: str
    franchise: dict[str, Any]
    limits: dict[str, int]
    market: dict[str, Any]
    sales: Annotated[list[dict[str, Any]], add]
    replay_diff: list[dict[str, Any]]
    replaying: bool
    web_context: list[dict[str, str]]


@contextmanager
def checkpoints(path: Path, database_url: str = "") -> Iterator[BaseCheckpointSaver]:
    if database_url:
        with PostgresSaver.from_conn_string(database_url) as saver:
            saver.setup()
            yield saver
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        with SqliteSaver.from_conn_string(str(path)) as local:
            yield local


class Workflow:
    def __init__(self, stats: StatsTool, saver: BaseCheckpointSaver,
                 evidence: EvidenceIndex, purse: PurseTool | None = None,
                 calendar: CalendarTool | None = None, search: SearchTool | None = None) -> None:
        self.stats, self.evidence = stats, evidence
        self.llm = LLM()
        self.purse = purse or PurseTool()
        access_token = os.getenv("GOOGLE_CALENDAR_ACCESS_TOKEN")
        self.calendar = calendar or (
            GoogleCalendar(os.getenv("GOOGLE_CALENDAR_ID", "primary"), access_token)
            if access_token else MockCalendar(stats.path.with_name("outreach.sqlite"))
        )
        self.search = search or (BraveSearch() if os.getenv("BRAVE_API_KEY") else MockSearch())
        graph = StateGraph(AuctionState)
        graph.add_node("supervisor", self.supervisor)
        nodes = {
            "brief": (self.brief, "parse brief"),
            "clarify": (self.clarify, "request brief clarification"),
            "discovery": (self.discover, "query player pool"),
            "analyst": (self.analyze, "query phase stats and evidence"),
            "approve_shortlist": (self.approve_shortlist, "approval gate"),
            "sale": (self.sale, "apply auction sale"),
            "budget": (self.budget, "check purse and squad"),
            "bidding": (self.bid, "calculate bid ceilings"),
            "approve_bids": (self.approve_bids, "approval gate"),
            "outreach": (self.draft, "draft outreach"),
            "approve_outreach": (self.approve_outreach, "approval gate"),
            "schedule": (self.schedule, "schedule approved outreach"),
            "report": (self.report, "assemble dossier"),
        }
        for name, (node, tool) in nodes.items():
            def run(state: AuctionState, action: Any = node, label: str = name,
                    tool_name: str = tool) -> dict[str, Any]:
                started = time.monotonic()
                output = action(state)
                event = {"agent": label, "tool": tool_name, "status": "complete",
                         "duration_ms": round((time.monotonic() - started) * 1000, 1),
                         "tokens": sum(u["input_tokens"] + u["output_tokens"]
                                       for u in output.get("usage", [])),
                         "run_id": state["run_id"]}
                if output.get("errors"):
                    event["fallbacks"] = output["errors"]
                logger.info(event)
                return {**output, "events": [event, *output.get("events", [])]}
            graph.add_node(name, run)
            graph.add_edge(name, "supervisor")
        graph.add_edge(START, "supervisor")
        graph.add_conditional_edges("supervisor", self.route, [*nodes, END])
        self.graph: CompiledStateGraph = graph.compile(checkpointer=saver)

    @staticmethod
    def supervisor(state: AuctionState) -> dict[str, Any]:
        return {}

    @staticmethod
    def route(state: AuctionState) -> str:
        return state.get("step", "brief")

    def brief(self, state: AuctionState) -> dict[str, Any]:
        profile, usage, fallback = brief_agent(state["brief"], self.llm)
        return {"profile": profile.model_dump(), "step": "clarify" if profile.clarification
                else "discovery", "usage": [{"agent": "brief", **usage.model_dump()}],
                "errors": ["LLM unavailable, used offline brief parser"] if fallback else []}

    def clarify(self, state: AuctionState) -> dict[str, Any]:
        decision = interrupt({"gate": "clarification", "question": state["profile"]["clarification"]})
        return {"brief": f"{state['brief']}\n{decision.get('brief', '')}",
                "step": END if decision["action"] == "reject" else "brief"}

    def discover(self, state: AuctionState) -> dict[str, Any]:
        players = discovery_agent(PlayerProfile.model_validate(state["profile"]), self.stats)
        return {"longlist": [player.model_dump() for player in players], "step": "analyst"}

    def analyze(self, state: AuctionState) -> dict[str, Any]:
        shortlist = analyst_agent(PlayerProfile.model_validate(state["profile"]),
                                   [Player.model_validate(p) for p in state["longlist"]],
                                   self.stats, self.evidence)[:6]
        usage, fallback = rerank_evidence(state["brief"], shortlist, self.llm)
        errors = ["Provider rerank unavailable; used local hybrid ranking"] if fallback else []
        try:
            web_context = self.search.search("IPL auction regulations official IPL website")
        except (httpx.HTTPError, ValueError, KeyError):
            web_context = []
            errors.append("Web search unavailable. Historical evidence is still available.")
        return {"shortlist": shortlist, "evidence": [c for p in shortlist for c in p["evidence"]],
                "web_context": web_context, "errors": errors, "step": "approve_shortlist",
                "usage": [{"agent": "analyst", **usage.model_dump()}] if self.llm.provider != "fake" else []}

    def approve_shortlist(self, state: AuctionState) -> dict[str, Any]:
        decision = interrupt({"gate": "shortlist", "items": state["shortlist"]})
        players = {player["player_id"]: player for player in state["shortlist"]}
        selected = decision.get("player_ids", list(players))
        shortlist = [players[pid] for pid in dict.fromkeys(selected) if pid in players]
        return {"shortlist": [] if decision["action"] == "reject" else shortlist,
                "approvals": [decision], "step": "budget"}

    @staticmethod
    def sale(state: AuctionState) -> dict[str, Any]:
        event = state["sales"][-1]
        shortlist = [row for row in state["shortlist"] if row["player_id"] != event["player_id"]]
        return {"shortlist": shortlist, "dossiers": {}, "step": "budget",
                "events": [{"agent": "auction sale", "tool": event["message"], "status": "sold",
                            "duration_ms": 0, "tokens": 0, "run_id": state["run_id"]}]}

    def budget(self, state: AuctionState) -> dict[str, Any]:
        franchise = state.get("franchise") or self.purse.get(state["team"]).model_dump()
        return {"franchise": franchise, "limits": {"squad": self.purse.max_squad,
                "overseas": self.purse.max_overseas}, "budget_analysis": budget_agent(
            franchise, state["shortlist"], self.purse.max_squad, self.purse.max_overseas,
        ), "step": "bidding"}

    def bid(self, state: AuctionState) -> dict[str, Any]:
        plan = bidding_agent(state["shortlist"], state["budget_analysis"],
                             state["franchise"]["purse_cr"], state["profile"]["budget_cap_cr"])
        if state.get("replaying"):
            return {"bid_plan": plan, "replay_diff": diff(state["bid_plan"], plan),
                    "replaying": False, "step": "approve_bids"}
        return {"bid_plan": plan, "step": "approve_bids"}

    def approve_bids(self, state: AuctionState) -> dict[str, Any]:
        decision = interrupt({"gate": "bids", "items": state["bid_plan"]})
        ceilings = decision.get("ceilings", {})
        plan: list[dict[str, Any]] = []
        if decision["action"] != "reject":
            for row in state["bid_plan"]:
                ceiling = ceilings.get(row["player_id"], row["ceiling_cr"])
                if ceiling is not None and row["base_price_cr"] <= ceiling <= row["ceiling_cr"]:
                    plan.append({**row, "ceiling_cr": ceiling, "rank": len(plan) + 1})
        return {"bid_plan": plan, "approvals": [decision], "step": "outreach"}

    def draft(self, state: AuctionState) -> dict[str, Any]:
        return {"drafts": outreach_agent(state["bid_plan"]), "step": "approve_outreach"}

    def approve_outreach(self, state: AuctionState) -> dict[str, Any]:
        decision = interrupt({"gate": "outreach", "items": state["drafts"]})
        edits = decision.get("drafts", {})
        drafts = [row | {"body": edits.get(row["player_id"], row["body"])}
                  for row in state["drafts"]]
        return {"drafts": drafts, "approvals": [decision],
                "step": "report" if decision["action"] == "reject" else "schedule"}

    def schedule(self, state: AuctionState) -> dict[str, Any]:
        outreach = [self.calendar.schedule(f"{state['run_id']}:{draft['player_id']}", draft)
                    for draft in state["drafts"]]
        return {"outreach": outreach, "step": "report"}

    @staticmethod
    def report(state: AuctionState) -> dict[str, Any]:
        return {"dossiers": report_agent(state["team"], state["shortlist"], state["bid_plan"]),
                "step": END}


def default_evidence() -> EvidenceIndex:
    return EvidenceIndex.load(ROOT / "data/docs/scouting.jsonl")
