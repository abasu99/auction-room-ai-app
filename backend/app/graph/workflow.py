import logging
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
from backend.app.history.tools import History
from backend.app.agents.scouting import (
    analyst_agent, brief_agent, discovery_agent, rerank_evidence,
)
from backend.app.core.llm import LLM, BriefProviderError
from backend.app.core.models import Player, PlayerProfile
from backend.app.data.store import ROOT
from backend.app.rag.index import EvidenceIndex
from backend.app.tools.outreach import EmailTool
from backend.app.tools.scouting import PurseTool, SearchTool, StatsTool, configured_search

logger = logging.getLogger("auctionforge")


class AuctionState(TypedDict, total=False):
    run_id: str
    created_by: str | None
    live_data: bool
    pool_season: int | None
    failure: str
    brief: str
    team: str
    profile: dict[str, Any]
    longlist: list[dict[str, Any]]
    shortlist: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    budget_analysis: list[dict[str, Any]]
    bid_plan: list[dict[str, Any]]
    drafts: list[dict[str, Any]]
    outreach: list[dict[str, str]]
    approvals: Annotated[list[dict[str, Any]], add]
    dossiers: dict[str, str]
    events: Annotated[list[dict[str, Any]], add]
    errors: Annotated[list[str], add]
    usage: Annotated[list[dict[str, Any]], add]
    step: str
    franchise: dict[str, Any]
    limits: dict[str, int]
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
                 email: EmailTool | None = None, search: SearchTool | None = None,
                 history: History | None = None) -> None:
        self.stats, self.evidence, self.history = stats, evidence, history
        self.llm = LLM()
        self.purse = purse or PurseTool()
        self.email = email
        self.search = search if search is not None else configured_search() if self.llm.provider != "fake" else None
        graph = StateGraph(AuctionState)
        graph.add_node("supervisor", self.supervisor)
        nodes = {
            "brief": (self.brief, "parse brief"),
            "clarify": (self.clarify, "request brief clarification"),
            "discovery": (self.discover, "query player pool"),
            "analyst": (self.analyze, "query phase stats and evidence"),
            "approve_shortlist": (self.approve_shortlist, "approval gate"),
            "budget": (self.budget, "check purse and squad"),
            "bidding": (self.bid, "calculate bid ceilings"),
            "approve_bids": (self.approve_bids, "approval gate"),
            "outreach": (self.draft, "draft outreach"),
            "approve_outreach": (self.approve_outreach, "approval gate"),
            "send_email": (self.send_email, "send approved email"),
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
                    event["issue_count"] = len(output["errors"])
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
        try:
            profile, usage, fallback = brief_agent(
                state["brief"], self.llm, strict=state.get("live_data", False),
                default_budget=self.purse.get(state["team"]).purse_cr,
            )
        except BriefProviderError as exc:
            return {"failure": str(exc), "step": END}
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
                                   self.stats, self.evidence, self.history, state["brief"])[:6]
        usage, fallback = rerank_evidence(state["brief"], shortlist, self.llm)
        errors = ["Provider rerank unavailable; used local hybrid ranking"] if fallback else []
        try:
            web_context = self.search.search("IPL auction regulations official IPL website") if self.search else []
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

    def budget(self, state: AuctionState) -> dict[str, Any]:
        franchise = state.get("franchise") or self.purse.get(state["team"]).model_dump()
        return {"franchise": franchise, "limits": {"squad": self.purse.max_squad,
                "overseas": self.purse.max_overseas}, "budget_analysis": budget_agent(
            franchise, state["shortlist"], self.purse.max_squad, self.purse.max_overseas,
        ), "step": "bidding"}

    def bid(self, state: AuctionState) -> dict[str, Any]:
        plan = bidding_agent(state["shortlist"], state["budget_analysis"],
                             state["franchise"]["purse_cr"], state["profile"]["budget_cap_cr"])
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
        drafts = outreach_agent(state["bid_plan"])
        return {"drafts": drafts, "step": "approve_outreach" if drafts else "report"}

    def approve_outreach(self, state: AuctionState) -> dict[str, Any]:
        decision = interrupt({"gate": "outreach", "items": state["drafts"]})
        edits = decision.get("drafts", {})
        recipients = decision.get("recipients", {})
        drafts = [row | {"body": edits.get(row["player_id"], row["body"])}
                  | ({"recipient": recipients[row["player_id"]]} if row["player_id"] in recipients else {})
                  for row in state["drafts"]]
        return {"drafts": drafts, "approvals": [decision],
                "step": "report" if decision["action"] == "reject" or not recipients else "send_email"}

    def send_email(self, state: AuctionState) -> dict[str, Any]:
        if self.email is None:
            raise RuntimeError("Email is not configured")
        outreach, errors = [], []
        for draft in state["drafts"]:
            if "recipient" not in draft:
                continue
            recipient = draft["recipient"]
            try:
                message_id = self.email.send(f"{state['run_id']}:{draft['player_id']}",
                                             recipient, draft["subject"], draft["body"])
                outreach.append({"recipient": recipient, "message_id": message_id,
                                 "subject": draft["subject"]})
            except (OSError, ValueError, RuntimeError):
                errors.append(f"SMTP acceptance could not be confirmed for {recipient}. "
                              "Check the provider logs before sending again.")
        return {"outreach": outreach, "errors": errors, "step": "report"}

    @staticmethod
    def report(state: AuctionState) -> dict[str, Any]:
        return {"dossiers": report_agent(state["team"], state["shortlist"], state["bid_plan"],
                                          live_data=state.get("live_data", False),
                                          pool_season=state.get("pool_season")),
                "step": END}


def default_evidence() -> EvidenceIndex:
    return EvidenceIndex.load(ROOT / "data/docs/scouting.jsonl")
