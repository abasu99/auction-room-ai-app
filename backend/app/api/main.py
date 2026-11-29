import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Any, Literal
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from pydantic import BaseModel, Field

from backend.app.agents.auction import render_pdf
from backend.app.core.observability import configure_logging
from backend.app.core.models import Franchise, Player
from backend.app.data.store import ROOT, connect, ingest
from backend.app.graph.workflow import Workflow, checkpoints, default_evidence
from backend.app.tools.replay import Sale, apply_sale
from backend.app.tools.scouting import StatsTool

logger = logging.getLogger("auctionforge")


class RunInput(BaseModel):
    brief: str = Field(min_length=8, max_length=3000)
    team: str = Field(default="CSK", pattern=r"^[A-Z]{2,4}$")


class Decision(BaseModel):
    gate: str = Field(min_length=1, max_length=200)
    action: Literal["approve", "edit", "reject"]
    player_ids: list[str] | None = Field(default=None, max_length=24)
    ceilings: dict[str, float | None] | None = Field(default=None, max_length=24)
    drafts: dict[str, str] | None = Field(default=None, max_length=24)
    brief: str | None = Field(default=None, max_length=3000)


class SimulationInput(BaseModel):
    run_id: str
    sale: Sale


class RunSummary(BaseModel):
    id: str
    team: str
    brief: str
    created_at: str


class RunView(BaseModel):
    id: str
    status: Literal["running", "paused", "completed", "failed"]
    gate: dict[str, Any] | None = None
    state: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    usage: dict[str, float] = Field(default_factory=dict)


class PlayerView(BaseModel):
    player: Player
    stats: list[dict[str, Any]]


def config(run_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": run_id}}


def create_app(data_dir: Path | None = None) -> FastAPI:
    root = data_dir or Path(os.getenv("VAR_DIR", str(ROOT / "var")))
    registry = root / "runs.sqlite"
    stats = StatsTool(root / "stats.sqlite")
    active: set[str] = set()
    lock = Lock()
    failures: dict[str, str] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        if not stats.path.exists():
            await asyncio.to_thread(ingest, stats.path, ROOT / "data/sample")
        with connect(registry) as db:
            db.execute("CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, team TEXT, "
                       "brief TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        database_url = os.getenv("DATABASE_URL", "")
        evidence = default_evidence()
        if database_url:
            await asyncio.to_thread(evidence.persist_vectors, database_url)
        with checkpoints(root / "checkpoints.sqlite", database_url) as saver:
            app.state.workflow = Workflow(stats, saver, evidence)
            yield

    app = FastAPI(title="AuctionForge", version="1.0.0", lifespan=lifespan)

    @app.middleware("http")
    async def request_id(request: Request, call_next: Any) -> Response:
        request.state.request_id = uuid4().hex
        try:
            response: Response = await call_next(request)
        except Exception:
            logger.exception("Unhandled request error", extra={
                "request_id": request.state.request_id,
                "run_id": request.path_params.get("run_id"),
            })
            response = error(request, 500, "internal", "Unexpected server error")
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    def error(request: Request, status: int, code: str, message: Any) -> JSONResponse:
        return JSONResponse({"error": {"code": code, "message": message,
                                       "request_id": request.state.request_id}}, status)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return error(request, exc.status_code, f"http_{exc.status_code}", exc.detail)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error(request, 422, "validation", [
            {"field": ".".join(map(str, item["loc"])), "message": item["msg"]}
            for item in exc.errors()
        ])

    def workflow() -> Workflow:
        return app.state.workflow

    def view(run_id: str) -> RunView:
        with connect(registry) as db:
            if not db.execute("SELECT id FROM runs WHERE id=?", (run_id,)).fetchone():
                raise HTTPException(404, "Unknown run")
        snapshot = workflow().graph.get_state(config(run_id))
        state = snapshot.values or {}
        interrupts = [item for task in snapshot.tasks for item in task.interrupts]
        gate = ({**interrupts[0].value, "id": interrupts[0].id} if interrupts else None)
        status: Literal["running", "paused", "completed", "failed"]
        if run_id in active:
            status = "running"
        elif gate:
            status = "paused"
        elif state.get("dossiers") or state.get("step") == "__end__":
            status = "completed"
        else:
            status = "failed"
        usage = {field: sum(item[field] for item in state.get("usage", []))
                 for field in ("input_tokens", "output_tokens", "cost_usd")}
        return RunView(id=run_id, status=status, gate=gate, state=state,
                       error=failures.get(run_id) or (
                           "Execution stopped before a durable approval checkpoint."
                           if status == "failed" else None
                       ), usage=usage)

    def execute(run_id: str, value: Any) -> None:
        try:
            workflow().graph.invoke(value, config(run_id) | {"metadata": {"run_id": run_id}})
        except Exception:
            failures[run_id] = "Run execution failed. Check server logs for the run ID."
            logger.exception("Run execution failed", extra={"run_id": run_id})
        finally:
            with lock:
                active.discard(run_id)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/runs")
    def history() -> list[RunSummary]:
        with connect(registry) as db:
            rows = db.execute("SELECT * FROM runs ORDER BY rowid DESC LIMIT 100").fetchall()
        return [RunSummary.model_validate(dict(row)) for row in rows]

    @app.post("/runs", status_code=202)
    def create(payload: RunInput, background: BackgroundTasks) -> RunView:
        if payload.team not in workflow().purse.franchises:
            raise HTTPException(422, "Unknown franchise")
        if len(payload.brief.strip()) < 8:
            raise HTTPException(422, "Enter a scouting brief")
        run_id = uuid4().hex
        with connect(registry) as db:
            db.execute("INSERT INTO runs(id,team,brief) VALUES (?,?,?)",
                       (run_id, payload.team, payload.brief))
        with lock:
            active.add(run_id)
        background.add_task(execute, run_id, {"run_id": run_id, **payload.model_dump()})
        return RunView(id=run_id, status="running")

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> RunView:
        return view(run_id)

    @app.post("/runs/{run_id}/resume", status_code=202)
    def resume(run_id: str, payload: Decision, background: BackgroundTasks) -> RunView:
        with lock:
            result = view(run_id)
            if result.status != "paused" or not result.gate or payload.gate != result.gate["id"]:
                raise HTTPException(409, "Approval gate has changed or is unavailable")
            if result.gate["gate"] == "clarification" and payload.action != "reject":
                if not payload.brief or not payload.brief.strip():
                    raise HTTPException(422, "Enter the missing brief details")
            if payload.ceilings and result.gate["gate"] == "bids":
                proposed = {row["player_id"]: row for row in result.state["bid_plan"]}
                for player_id, ceiling in payload.ceilings.items():
                    if player_id not in proposed:
                        raise HTTPException(422, "Edit refers to a player outside the current bid plan")
                    row = proposed[player_id]
                    if ceiling is not None and not row["base_price_cr"] <= ceiling <= row["ceiling_cr"]:
                        raise HTTPException(422, "Bid must be between the base price and proposed ceiling")
            if payload.drafts and any(len(body) > 3000 or not body.strip()
                                      for body in payload.drafts.values()):
                raise HTTPException(422, "Draft edits must have between 1 and 3000 characters")
            active.add(run_id)
        background.add_task(execute, run_id, Command(resume=payload.model_dump(exclude_none=True)))
        return RunView(id=run_id, status="running")

    @app.get("/runs/{run_id}/events")
    async def events(run_id: str, request: Request) -> StreamingResponse:
        await asyncio.to_thread(view, run_id)

        async def stream() -> AsyncIterator[str]:
            previous = ""
            while not await request.is_disconnected():
                result = await asyncio.to_thread(view, run_id)
                message = result.model_dump_json()
                if message != previous:
                    yield f"data: {message}\n\n"
                    previous = message
                if result.status != "running":
                    break
                await asyncio.sleep(0.2)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/runs/{run_id}/report/{format}")
    def report(run_id: str, format: Literal["md", "pdf"]) -> Response:
        reports = view(run_id).state.get("dossiers")
        if not reports:
            raise HTTPException(409, "The dossier is still pending")
        if format == "pdf":
            return Response(render_pdf(reports), media_type="application/pdf")
        return Response("\n\n---\n\n".join(reports.values()), media_type="text/markdown",
                        headers={"Content-Disposition": "attachment; filename=auction-board.md"})

    @app.post("/simulate/auction", status_code=202)
    def simulate(payload: SimulationInput, background: BackgroundTasks) -> RunView:
        run_id, sale = payload.run_id, payload.sale
        with lock:
            result = view(run_id)
            state = result.state
            if result.status not in {"paused", "completed"} or not state.get("bid_plan"):
                raise HTTPException(409, "Prepare an initial bid plan before replaying a sale")
            if result.gate and result.gate["gate"] not in {"bids", "outreach"}:
                raise HTTPException(409, "Complete shortlist approval before replaying a sale")
            player = stats.player(sale.player_id)
            if not player or sale.team not in workflow().purse.franchises:
                raise HTTPException(422, "Unknown player or buyer")
            if any(row["player_id"] == sale.player_id for row in state.get("sales", [])):
                raise HTTPException(409, "Player was already sold in this run")
            market = state.get("market", {}).copy()
            buyer = (Franchise.model_validate(market[sale.team]) if sale.team in market
                     else workflow().purse.get(sale.team))
            try:
                sold = apply_sale(buyer, player, sale, workflow().purse.max_squad,
                                  workflow().purse.max_overseas)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            market[sale.team] = sold.model_dump()
            event = {**sale.model_dump(), "name": player.name, "purse_before": buyer.purse_cr,
                     "purse_after": sold.purse_cr,
                     "message": f"{player.name} sold to {sale.team} for Rs {sale.price_cr} Cr"}
            values = {"step": "sale", "market": market, "sales": [event], "replaying": True,
                      "franchise": market.get(state["team"], state["franchise"])}
            if result.gate:
                workflow().graph.update_state(config(run_id), values, as_node="supervisor")
            active.add(run_id)
        background.add_task(execute, run_id, None if result.gate else values)
        return RunView(id=run_id, status="running")

    @app.get("/players/{player_id}")
    def player(player_id: str) -> PlayerView:
        found = stats.player(player_id)
        if not found:
            raise HTTPException(404, "Unknown player")
        return PlayerView(player=found, stats=stats.stats(player_id))

    @app.get("/franchises/{team}")
    def franchise(team: str) -> Franchise:
        try:
            return workflow().purse.get(team)
        except KeyError as exc:
            raise HTTPException(404, "Unknown franchise") from exc

    return app


app = create_app()
