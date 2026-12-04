import asyncio
import csv
import json
import logging
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from pydantic import BaseModel, Field

from backend.app.agents.auction import render_pdf
from backend.app.core.auth import Accounts, COOKIE, SESSION_SECONDS, LoginThrottled, Role, User, account_path
from backend.app.core.observability import configure_logging
from backend.app.core.models import Franchise, Player
from backend.app.data.store import ROOT, connect, ingest
from backend.app.graph.workflow import Workflow, checkpoints, default_evidence
from backend.app.tools.outreach import EmailTool, SMTPEmail, email_address
from backend.app.tools.scouting import PurseTool, StatsTool
from backend.app.rag.index import EvidenceIndex
from backend.app.history.build import BUNDLED_ARCHIVE, build_history
from backend.app.history.documents import venue_id
from backend.app.history.tools import History
from backend.app.rag.chat import HANDBOOK, Answer, ChatUnavailable, Question, answer_question, knowledge_index
from backend.app.rag.semantic import embed
from backend.app.rag.vector import QdrantStore

logger = logging.getLogger("auctionforge")


class IntegrationStatus(BaseModel):
    ready: bool = True
    pool_season: int | None = None
    vector_store: str = "local"
    setup_issues: list[str] = Field(default_factory=list)
    llm: str
    search: str
    email: str


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


class SessionView(BaseModel):
    user: User | None


class RunInput(BaseModel):
    brief: str = Field(min_length=8, max_length=3000)
    team: str = Field(default="CSK", pattern=r"^[A-Z]{2,4}$")


class Decision(BaseModel):
    gate: str = Field(min_length=1, max_length=200)
    action: Literal["approve", "edit", "reject"]
    player_ids: list[str] | None = Field(default=None, max_length=24)
    ceilings: dict[str, float | None] | None = Field(default=None, max_length=24)
    drafts: dict[str, str] | None = Field(default=None, max_length=24)
    recipients: dict[str, str] | None = Field(default=None, max_length=24)
    brief: str | None = Field(default=None, max_length=3000)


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


def create_app(data_dir: Path | None = None, *, require_live: bool = True,
               email: EmailTool | None = None, auth_enabled: bool | None = None) -> FastAPI:
    root = data_dir or Path(os.getenv("VAR_DIR", str(ROOT / "var")))
    auth_enabled = require_live if auth_enabled is None else auth_enabled
    historical = History(root / "handbook.sqlite")
    accounts = Accounts(account_path(root))
    secure_cookie = os.getenv("AUTH_SECURE_COOKIE", "").lower() == "true"
    live_dir = os.getenv("AUCTION_DATA_DIR")
    dataset = Path(live_dir) if live_dir and (require_live or data_dir is not None) else None
    if dataset:
        root = root / "live"
    registry = root / "runs.sqlite"
    stats = StatsTool(root / "stats.sqlite")
    active: set[str] = set()
    lock = Lock()
    failures: dict[str, str] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        if auth_enabled:
            accounts.setup()
        mail = email
        problems = []
        app.state.pool_season = None
        input_names = ("auction_pool.csv", "franchises.json", "ipl_json.zip")
        if dataset:
            missing = [name for name in input_names if not (dataset / name).is_file()]
            if missing:
                problems.append(f"Missing required auction inputs: {', '.join(missing)}")
            else:
                with (dataset / "auction_pool.csv").open(newline="", encoding="utf-8-sig") as pool_file:
                    first = next(csv.DictReader(pool_file), None)
                    if first is None and require_live:
                        problems.append("auction_pool.csv contains no player rows. Add the verified auction list.")
                    if first and (season := first.get("auction_season", "")).isdigit():
                        app.state.pool_season = int(season)
        if require_live:
            if dataset is None:
                problems.append("Set AUCTION_DATA_DIR to your verified auction inputs")
            provider = os.getenv("LLM_PROVIDER", "").lower()
            if provider not in {"openai", "anthropic"} or not os.getenv(f"{provider.upper()}_API_KEY"):
                problems.append("Configure LLM_PROVIDER and its OpenAI or Anthropic API key")
            try:
                mail = SMTPEmail(root / "mail.sqlite")
            except ValueError as exc:
                problems.append(str(exc))
        app.state.setup_issues = problems
        if problems:
            logger.warning({"message": "Live setup required", "issues": problems})
            yield
            return
        if dataset:
            pool, franchises, archive = (dataset / name for name in input_names)
            if json.loads(franchises.read_text()).get("synthetic") is not False:
                raise ValueError("Live franchise data must be explicitly marked synthetic: false")
            purse = PurseTool(franchises)
            await asyncio.to_thread(ingest, stats.path, archive, pool)
            corpus = dataset / "scouting.jsonl"
            evidence = EvidenceIndex.load(corpus) if corpus.is_file() else EvidenceIndex([])
            if require_live and any(chunk.get("synthetic") is not False or not chunk.get("source")
                                    for chunk in evidence.chunks):
                raise ValueError("Live scouting evidence requires a source and synthetic: false")
        else:
            purse = PurseTool()
            if not stats.path.exists():
                await asyncio.to_thread(ingest, stats.path, ROOT / "data/sample",
                                        ROOT / "data/sample/auction_pool.csv")
            evidence = default_evidence()
        with connect(registry) as db:
            db.execute("CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, team TEXT, "
                       "brief TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        if data_dir is None:
            archive_override = os.getenv("HANDBOOK_ARCHIVE")
            source = Path(archive_override) if archive_override else (
                dataset / "ipl_json.zip" if dataset else BUNDLED_ARCHIVE
            )
            await asyncio.to_thread(build_history, historical.path, source)
        database_url = os.getenv("DATABASE_URL", "")
        chat_index = knowledge_index()
        vector_url = os.getenv("QDRANT_URL", "").strip()
        vector_key = os.getenv("QDRANT_API_KEY", "")
        if vector_url:
            try:
                await asyncio.to_thread(evidence.persist_vectors, vector_url, "scouting_evidence", vector_key)
                await asyncio.to_thread(chat_index.persist_vectors, vector_url, "ipl_handbook_lexical", vector_key)
            except (httpx.HTTPError, KeyError, ValueError, TypeError):
                logger.warning("Qdrant lexical indexing unavailable; using local vectors")
        app.state.chat_index = chat_index
        app.state.chat_vectors = None
        app.state.chat_vector_store = None
        if require_live and os.getenv("OPENAI_API_KEY") and chat_index.chunks:
            try:
                vectors, usage = await asyncio.to_thread(
                    embed, [f"{chunk['title']}\n{chunk['text']}" for chunk in chat_index.chunks],
                )
                app.state.chat_vectors = vectors
                logger.info({"event": "ipl_corpus_embedded", "chunks": len(vectors), **usage.model_dump()})
                if vector_url:
                    try:
                        app.state.chat_vector_store = await asyncio.to_thread(
                            QdrantStore, vector_url, "ipl_handbook_semantic", chat_index.chunks, vectors,
                            api_key=vector_key,
                        )
                    except (httpx.HTTPError, KeyError, ValueError, TypeError):
                        logger.warning("Qdrant semantic indexing unavailable; using local vectors")
            except (httpx.HTTPError, KeyError, ValueError, TypeError):
                logger.warning("IPL Q&A embeddings unavailable; using local hybrid retrieval")
        with checkpoints(root / "checkpoints.sqlite", database_url) as saver:
            app.state.workflow = Workflow(stats, saver, evidence, purse=purse, email=mail, history=historical)
            yield

    app = FastAPI(title="AuctionForge", version="1.0.0", lifespan=lifespan)

    @app.middleware("http")
    async def request_id(request: Request, call_next: Any) -> Response:
        request.state.request_id = uuid4().hex
        try:
            path = request.url.path
            public = {"/health", "/auth/session", "/auth/login", "/auth/logout"}
            user: User | None = None
            if auth_enabled and path != "/health":
                user = await asyncio.to_thread(accounts.identify, request.cookies.get(COOKIE, ""))
            request.state.user = user
            origin = request.headers.get("origin")
            cross_origin = origin is not None and urlsplit(origin).netloc.lower() != request.headers.get("host", "").lower()
            if auth_enabled and request.method == "POST" and (
                cross_origin or request.headers.get("sec-fetch-site") == "cross-site"
            ):
                response: Response = error(request, 403, "forbidden", "Cross-origin actions are unavailable")
            elif auth_enabled and path not in public and user is None:
                response = error(request, 401, "sign_in_required", "Sign in to AuctionForge")
            elif (auth_enabled and request.method == "POST" and path.rstrip("/") in {"/runs", "/chat"}
                  and (user is None or not user.allows("analyst"))):
                response = error(request, 403, "forbidden", "Analyst or approver access is required")
            elif app.state.setup_issues and path.startswith(("/runs", "/players", "/franchises")):
                response = error(request, 503, "setup_required", " ".join(app.state.setup_issues))
            else:
                response = await call_next(request)
        except Exception:
            logger.exception("Unhandled request error", extra={
                "request_id": request.state.request_id,
                "run_id": request.path_params.get("run_id"),
            })
            response = error(request, 500, "internal", "Unexpected server error")
        if auth_enabled and request.url.path != "/health":
            response.headers["Cache-Control"] = "no-store"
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
        elif state.get("failure"):
            status = "failed"
        elif state.get("dossiers") or state.get("step") == "__end__":
            status = "completed"
        else:
            status = "failed"
        usage = {field: sum(item[field] for item in state.get("usage", []))
                 for field in ("input_tokens", "output_tokens", "cost_usd")}
        return RunView(id=run_id, status=status, gate=gate, state=state,
                       error=failures.get(run_id) or state.get("failure") or (
                           (state.get("errors") or ["Execution stopped before a durable approval checkpoint."])[-1]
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

    @app.get("/auth/session")
    def session(request: Request, response: Response) -> SessionView:
        response.headers["Cache-Control"] = "no-store"
        return SessionView(user=request.state.user if auth_enabled else User(username="offline-demo", role="approver"))

    @app.post("/auth/login")
    def login(payload: LoginInput, request: Request, response: Response) -> SessionView:
        if not auth_enabled:
            raise HTTPException(404, "Account sign-in is disabled")
        try:
            result = accounts.login(payload.username, payload.password)
        except LoginThrottled as exc:
            raise HTTPException(429, str(exc)) from None
        if not result:
            raise HTTPException(401, "Invalid username or password")
        user, token = result
        accounts.logout(request.cookies.get(COOKIE, ""))
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                            secure=secure_cookie, samesite="strict")
        response.headers["Cache-Control"] = "no-store"
        return SessionView(user=user)

    @app.post("/auth/logout", status_code=204)
    def logout(request: Request) -> Response:
        if auth_enabled:
            accounts.logout(request.cookies.get(COOKIE, ""))
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, httponly=True, secure=secure_cookie, samesite="strict")
        return response

    @app.get("/config")
    def integrations() -> IntegrationStatus:
        if app.state.setup_issues:
            return IntegrationStatus(ready=False, setup_issues=app.state.setup_issues,
                                     llm="pending setup", search="pending setup", email="pending setup")
        current = workflow()
        return IntegrationStatus(
            pool_season=app.state.pool_season,
            vector_store="Qdrant" if app.state.chat_vector_store or app.state.chat_index.vector_store else "local",
            llm=current.llm.provider,
            search=current.search.label if current.search else "disabled",
            email="SMTP" if current.email else "disabled",
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "setup_required" if app.state.setup_issues else "ok"}

    @app.get("/seasons")
    def list_seasons() -> dict[str, Any]:
        return {
            "seasons": historical.rows("SELECT season,COUNT(*) matches FROM matches GROUP BY season ORDER BY season DESC"),
            "teams": historical.rows("SELECT id,name,season FROM teams ORDER BY name"),
            "venues": [{**row, "id": venue_id(row["venue"])} for row in historical.rows(
                "SELECT DISTINCT venue,season FROM venue_stats WHERE venue IS NOT NULL ORDER BY venue"
            )],
        }

    @app.get("/seasons/{year}")
    def season_summary(year: int) -> dict[str, Any]:
        result = historical.get_season_summary(year)
        if not result["matches"]:
            raise HTTPException(404, "Season unavailable")
        return result

    @app.get("/teams/{team}/seasons/{year}")
    def team_season(team: str, year: int) -> dict[str, Any]:
        team = team.upper()
        rows = historical.rows("SELECT * FROM standings WHERE team=? AND season=?", team, year)
        if not rows:
            raise HTTPException(404, "Team season unavailable")
        squad = historical.rows("""SELECT p.*,count(DISTINCT s.match_id) appearances,max(s.overseas) overseas
            FROM squads s JOIN players p ON p.id=s.player_id AND p.season=s.season
            WHERE s.team=? AND s.season=? GROUP BY p.id ORDER BY appearances DESC,p.name""", team, year)
        return {"standings": rows[0], "squad": squad,
                "matchups": historical.rows("""SELECT * FROM head_to_head WHERE season=?
                    AND (team_a=? OR team_b=?) ORDER BY matches DESC""", year, team, team)}

    @app.get("/players/{player_id}/history")
    def player_history(player_id: str) -> dict[str, Any]:
        result = historical.get_player_history(player_id)
        if not result["seasons"]:
            raise HTTPException(404, "Player history unavailable")
        return {**result, "matchups": historical.get_matchups(player_id)}

    @app.get("/venues/{venue}")
    def venue_history(venue: str) -> list[dict[str, Any]]:
        rows = historical.get_venue_profile(venue)
        if not rows:
            raise HTTPException(404, "Venue unavailable")
        return rows

    @app.get("/matches/{match_id}/deliveries")
    def match_deliveries(match_id: str) -> list[dict[str, Any]]:
        return historical.rows("""SELECT * FROM deliveries WHERE match_id=?
                               ORDER BY innings,over_no,ball""", match_id)

    @app.get("/handbook/search")
    def handbook_search(q: str, season: int | None = None, team: str | None = None,
                        player_id: str | None = None, doc_type: str | None = None,
                        recent: bool = False) -> list[dict[str, Any]]:
        if app.state.setup_issues:
            raise HTTPException(503, "Complete setup before using the handbook")
        if not 1 <= len(q.strip()) <= 1000:
            raise HTTPException(422, "Enter a search query between 1 and 1000 characters")
        index: EvidenceIndex = app.state.chat_index
        return index.retrieve(q, player_id=player_id, season=season, team=team.upper() if team else None,
                              doc_type=doc_type, recent=recent, limit=8)

    @app.get("/knowledge/ipl-handbook.pdf", response_class=FileResponse)
    def ipl_handbook() -> FileResponse:
        return FileResponse(HANDBOOK, media_type="application/pdf", filename=HANDBOOK.name,
                            content_disposition_type="inline")

    @app.post("/chat", response_model=Answer)
    def ask_ipl(turn: Question, request: Request) -> Answer:
        if app.state.setup_issues:
            raise HTTPException(503, "Complete live setup before using IPL Q&A.")
        started = time.monotonic()
        try:
            answer = answer_question(turn.question, app.state.chat_index, workflow().llm,
                                     app.state.chat_vectors, app.state.chat_vector_store)
        except ChatUnavailable as exc:
            logger.warning({"event": "ipl_chat_failed", "request_id": request.state.request_id})
            raise HTTPException(502, str(exc)) from None
        logger.info({"event": "ipl_chat_answer", "request_id": request.state.request_id,
                     "supported": answer.supported, "sources": len(answer.sources),
                     "retrieval": answer.retrieval,
                     "duration_ms": round((time.monotonic() - started) * 1000, 1),
                     **answer.usage.model_dump()})
        return answer

    @app.get("/runs")
    def history() -> list[RunSummary]:
        with connect(registry) as db:
            rows = db.execute("SELECT * FROM runs ORDER BY rowid DESC LIMIT 100").fetchall()
        return [RunSummary.model_validate(dict(row)) for row in rows]

    @app.post("/runs", status_code=202)
    def create(payload: RunInput, background: BackgroundTasks, request: Request) -> RunView:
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
        background.add_task(execute, run_id, {"run_id": run_id, "live_data": bool(dataset),
                                             "pool_season": app.state.pool_season,
                                             "created_by": request.state.user.username if request.state.user else None,
                                             **payload.model_dump()})
        return RunView(id=run_id, status="running")

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> RunView:
        return view(run_id)

    @app.post("/runs/{run_id}/resume", status_code=202)
    def resume(run_id: str, payload: Decision, background: BackgroundTasks, request: Request) -> RunView:
        with lock:
            result = view(run_id)
            if result.status != "paused" or not result.gate or payload.gate != result.gate["id"]:
                raise HTTPException(409, "Approval gate has changed or is unavailable")
            user: User | None = request.state.user
            required_role: Role = "analyst" if result.gate["gate"] == "clarification" else "approver"
            if auth_enabled and (user is None or not user.allows(required_role)):
                raise HTTPException(403, f"{required_role.capitalize()} access is required for this decision")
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
            if result.gate["gate"] == "outreach" and payload.action != "reject":
                if not payload.recipients:
                    raise HTTPException(422, "Enter an email recipient or choose Skip email")
                drafts = {row["player_id"] for row in result.state["drafts"]}
                if set(payload.recipients) - drafts or set(payload.drafts or {}) - drafts:
                    raise HTTPException(422, "Unknown outreach draft")
                try:
                    payload.recipients = {key: email_address(value)
                                          for key, value in payload.recipients.items()}
                except ValueError as exc:
                    raise HTTPException(422, "Enter one valid email address per selected draft") from exc
            active.add(run_id)
        decision = payload.model_dump(exclude_none=True)
        if user:
            decision["actor"] = user.username
            logger.info({"event": "approval_submitted", "run_id": run_id, "actor": user.username,
                         "role": user.role, "gate": result.gate["gate"], "action": payload.action})
        background.add_task(execute, run_id, Command(resume=decision))
        return RunView(id=run_id, status="running")

    @app.get("/runs/{run_id}/events")
    async def events(run_id: str, request: Request) -> StreamingResponse:
        await asyncio.to_thread(view, run_id)

        async def stream() -> AsyncIterator[str]:
            previous = ""
            while not await request.is_disconnected():
                if auth_enabled and not await asyncio.to_thread(
                    accounts.identify, request.cookies.get(COOKIE, ""),
                ):
                    break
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


app = create_app(require_live=os.getenv("LLM_PROVIDER", "fake").lower() != "fake")
