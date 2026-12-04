import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  ArrowRight,
  Bolt,
  ClipboardList,
  Download,
  History,
  MessageSquare,
  Radio,
  ShieldCheck,
  Target,
  Users,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import "./style.css";

type Scalar = string | number | boolean | null;
type Stat = {
  id: string;
  phase: string;
  discipline: string;
  matchup: string;
  economy?: number;
  strike_rate?: number;
  balls: number;
} & Record<string, Scalar | undefined>;
type Integrations = { ready: boolean; vector_store?: string; pool_season?: number; setup_issues: string[]; llm: string; search: string; email: string };

type Chunk = { id: string; source: string; text: string; synthetic: boolean };
type Player = {
  player_id: string;
  name: string;
  role: string;
  country: string;
  base_price_cr: number;
  stats: Stat[];
  claims: { text: string; citation: string }[];
  evidence: Chunk[];
  evidence_note: string;
};
type Bid = {
  player_id: string;
  name: string;
  rank: number;
  base_price_cr: number;
  ceiling_cr: number;
  reason: string;
  historical_price?: {
    sale: { season: number; price_cr: number; source_url: string };
    performance_since: { season: number; runs: number; wickets: number }[];
  } | null;
};
type Draft = { player_id: string; subject: string; body: string };
type Team = {
  id: string;
  purse_cr: number;
  overseas_count: number;
  squad: { player_id: string; name: string; role: string }[];
};
type AgentEvent = {
  agent: string;
  tool: string;
  status: string;
  duration_ms: number;
  tokens: number;
};
type Gate = { id: string; gate: string; question?: string };
type Run = {
  id: string;
  status: string;
  gate?: Gate;
  error?: string;
  usage: Record<string, number>;
  state: {
    brief?: string;
    profile?: {
      role: string;
      phase: string;
      budget_cap_cr: number;
      bowling_style?: string;
    };
    shortlist?: Player[];
    franchise?: Team;
    events?: AgentEvent[];
    bid_plan?: Bid[];
    drafts?: Draft[];
    outreach?: { recipient: string; message_id: string; subject: string }[];
    web_context?: { title: string; url: string }[];
    dossiers?: Record<string, string>;
    errors?: string[];
    limits?: { squad: number; overseas: number };
  };
};
type HistoryItem = {
  id: string;
  team: string;
  brief: string;
  created_at: string;
};
type Approval = {
  gate: string;
  action: "approve" | "edit" | "reject";
  player_ids?: string[];
  ceilings?: Record<string, number | null>;
  drafts?: Record<string, string>;
  recipients?: Record<string, string>;
  brief?: string;
};

const teams = [
  "CSK",
  "DC",
  "GT",
  "KKR",
  "LSG",
  "MI",
  "PBKS",
  "RR",
  "RCB",
  "SRH",
];
const briefs = [
  [
    "Death bowling",
    "We lost our death-overs specialist. Find an Indian seamer under Rs 4 Cr who is strong at the death, and tell me who we can realistically afford.",
  ],
  [
    "Powerplay batting",
    "Find a left-handed batter for the powerplay under Rs 3 Cr.",
  ],
  [
    "Middle-over spin",
    "Find an Indian spinner for the middle overs under Rs 3 Cr.",
  ],
];
const gateNames: Record<string, string> = {
  shortlist: "Approve shortlist",
  bids: "Approve bid ceilings",
  outreach: "Approve outreach",
  clarification: "Clarify brief",
};
const money = (value: number) =>
  "₹" + value.toLocaleString("en-IN", { maximumFractionDigits: 2 }) + " Cr";
const format = (text: string) => text.replaceAll("_", " ");

async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(
    "/api" + path,
    body === undefined
      ? undefined
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
  );
  const result = await response.json();
  if (response.status === 401 && !path.startsWith("/auth/")) {
    window.dispatchEvent(new Event("auctionforge:session-expired"));
  }
  if (!response.ok)
    throw new Error(
      typeof result.error?.message === "string"
        ? result.error.message
        : "Request failed"
    );
  return result;
}

type ChatSource = { id: string; title: string; url: string; date: string; excerpt: string; page: number };
const handbookUrl = "/api/knowledge/ipl-handbook.pdf";
type ChatAnswer = {
  answer: string;
  supported: boolean;
  claims: { text: string; citations: string[] }[];
  sources: ChatSource[];
};

const examples = [
  "When and where is the IPL 2027 auction?",
  "Which franchise has the biggest remaining auction budget?",
  "Who won the IPL 2026 final?",
];

function IplChat() {
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState("");
  const [chatError, setChatError] = useState("");
  const [turns, setTurns] = useState<{ question: string; answer: ChatAnswer }[]>([]);

  async function ask(value: string) {
    const prompt = value.trim();
    if (pending || prompt.length < 3) return;
    setPending(prompt);
    setQuestion("");
    setChatError("");
    try {
      const answer = await request<ChatAnswer>("/chat", { question: prompt });
      setTurns(previous => [...previous, { question: prompt, answer }]);
    } catch (error) {
      setQuestion(prompt);
      setChatError((error as Error).message);
    } finally {
      setPending("");
    }
  }

  return (
    <section className="panel ipl-chat">
      <h1>IPL Q&A</h1>
      <p>Ask about auction announcements, league rules or the 2026 final. Each citation links to the relevant handbook page.</p>
      <a className="citation" href={handbookUrl} target="_blank" rel="noreferrer">Open IPL Handbook (PDF)</a>
      <div className="samples my-4">
        {examples.map(example => <button className="secondary" key={example}
          disabled={!!pending} onClick={() => void ask(example)}>{example}</button>)}
      </div>
      <div className="chat-transcript" aria-live="polite">
        {turns.map(({ question: prompt, answer }, index) => (
          <article className="chat-turn" key={index}>
            <p className="chat-question">{prompt}</p>
            {answer.supported ? answer.claims.map((claim, position) => (
              <p key={position}>{claim.text} {claim.citations.map(id => (
                <a className="citation" key={id} href={`#chat-${index}-${id}`} onClick={() => {
                  const detail = document.getElementById(`chat-${index}-${id}`);
                  if (detail instanceof HTMLDetailsElement) detail.open = true;
                }}>
                  [{answer.sources.findIndex(source => source.id === id) + 1}]
                </a>
              ))}</p>
            )) : <p>{answer.answer}</p>}
            {answer.sources.map((source, position) => (
              <details key={source.id} id={`chat-${index}-${source.id}`} className="chat-source">
                <summary>[{position + 1}] {source.title} · Handbook p. {source.page}</summary>
                <p>{source.excerpt}</p>
                <a className="citation" href={`${handbookUrl}#page=${source.page}`} target="_blank" rel="noreferrer">
                  Open handbook page {source.page}
                </a>{" · "}
                <a className="citation" href={source.url} target="_blank" rel="noreferrer">
                  Open official source · {source.date}
                </a>
              </details>
            ))}
          </article>
        ))}
        {pending && <article className="chat-turn"><p className="chat-question">{pending}</p>
          <p>Searching the IPL Handbook…</p></article>}
      </div>
      {chatError && <p className="error" role="alert">{chatError}</p>}
      <form onSubmit={event => { event.preventDefault(); void ask(question); }}>
        <label htmlFor="ipl-question">Your IPL question</label>
        <textarea id="ipl-question" rows={2} maxLength={1000} value={question}
          onChange={event => setQuestion(event.target.value)} />
        <button className="primary" type="submit" disabled={!!pending || question.trim().length < 3}>
          Ask <ArrowRight size={16} />
        </button>
      </form>
    </section>
  );
}

type HandbookRow = Record<string, Scalar>;
type HandbookCatalog = {
  seasons: {season: number; matches: number}[];
  teams: {id: string; name: string; season: number}[];
  venues: {id: string; venue: string; season: number}[];
};
type HandbookHit = {id: string; title: string; text: string; page: number};

function HandbookTable({rows, columns}: {rows: HandbookRow[]; columns: string[]}) {
  if (!rows.length) return <p>No records available.</p>;
  return <div className="overflow-x-auto"><table className="w-full text-left">
    <thead><tr>{columns.map(column => <th className="p-2" key={column}>{column.replaceAll("_", " ")}</th>)}</tr></thead>
    <tbody>{rows.map((row, index) => <tr key={index}>{columns.map(column =>
      <td className="p-2" key={column}>{row[column] == null ? "Unavailable" : column === "overseas" ? (row[column] ? "Yes" : "No") : String(row[column])}</td>
    )}</tr>)}</tbody>
  </table></div>;
}

function HandbookExplorer() {
  const [catalog, setCatalog] = useState<HandbookCatalog>();
  const [year, setYear] = useState<number>();
  const [team, setTeam] = useState("");
  const [venue, setVenue] = useState("");
  const [player, setPlayer] = useState("");
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<HandbookHit[]>([]);
  const [standings, setStandings] = useState<HandbookRow[]>([]);
  const [squad, setSquad] = useState<HandbookRow[]>([]);
  const [venueStats, setVenueStats] = useState<HandbookRow[]>([]);
  const [performance, setPerformance] = useState<HandbookRow[]>([]);
  const [error, setError] = useState("");
  const fail = (e: Error) => setError(e.message);

  useEffect(() => { request<HandbookCatalog>("/seasons").then(data => {
    setCatalog(data);
    setYear(data.seasons[0]?.season);
  }).catch(fail); }, []);
  useEffect(() => {
    let active = true;
    setStandings([]);
    setSquad([]);
    if (year) {
      request<{standings: HandbookRow[]}>(`/seasons/${year}`).then(data => {
        if (active) setStandings(data.standings);
      }).catch(e => { if (active) fail(e); });
      if (team) request<{squad: HandbookRow[]}>(`/teams/${team}/seasons/${year}`).then(data => {
        if (active) setSquad(data.squad);
      }).catch(e => { if (active) fail(e); });
    }
    return () => { active = false; };
  }, [year, team]);
  useEffect(() => {
    let active = true;
    setVenueStats([]);
    if (venue) request<HandbookRow[]>(`/venues/${venue}`).then(data => {
      if (active) setVenueStats(data);
    }).catch(e => { if (active) fail(e); });
    return () => { active = false; };
  }, [venue]);
  useEffect(() => {
    let active = true;
    setPerformance([]);
    if (player) request<{seasons: HandbookRow[]}>(`/players/${player}/history`).then(data => {
      if (active) setPerformance(data.seasons);
    }).catch(e => { if (active) fail(e); });
    return () => { active = false; };
  }, [player]);

  return <section className="panel">
    <h1>IPL Handbook</h1>
    <p><a href="/api/knowledge/ipl-handbook.pdf" target="_blank" rel="noreferrer">Open handbook PDF</a></p>
    {error && <p role="alert" className="error">{error}</p>}
    <div className="flex flex-wrap gap-4 my-4">
      <label>Season <select value={year ?? ""} onChange={e => {
        setYear(Number(e.target.value)); setTeam(""); setVenue(""); setPlayer(""); setHits([]);
      }}>{catalog?.seasons.map(row => <option key={row.season}>{row.season}</option>)}</select></label>
      <label>Team <select value={team} onChange={e => { setTeam(e.target.value); setPlayer(""); }}>
        <option value="">Select team</option>
        {catalog?.teams.filter(row => row.season === year).map(row =>
          <option key={row.id} value={row.id}>{row.name}</option>)}
      </select></label>
      <label>Venue <select value={venue} onChange={e => setVenue(e.target.value)}>
        <option value="">Select venue</option>
        {catalog?.venues.filter(row => row.season === year).map(row =>
          <option key={row.id} value={row.id}>{row.venue}</option>)}
      </select></label>
      {!!squad.length && <label>Player <select value={player} onChange={e => setPlayer(e.target.value)}>
        <option value="">Select squad member</option>
        {squad.map(row => <option key={String(row.id)} value={String(row.id)}>{row.name}</option>)}
      </select></label>}
    </div>
    <form className="flex gap-2 my-4" onSubmit={e => {
      e.preventDefault(); setError("");
      const params = new URLSearchParams({q: query, recent: "true"});
      if (year) params.set("season", String(year));
      request<HandbookHit[]>(`/handbook/search?${params}`).then(setHits).catch(fail);
    }}>
      <input aria-label="Search handbook" value={query} onChange={e => setQuery(e.target.value)} required />
      <button className="secondary" type="submit">Search handbook</button>
    </form>
    {hits.map(hit => <article key={hit.id} className="my-4">
      <a href={`/api/knowledge/ipl-handbook.pdf#page=${hit.page}`} target="_blank" rel="noreferrer">{hit.title} · Page {hit.page}</a>
      <p>{hit.text}</p>
    </article>)}
    <h2>Standings</h2>
    <HandbookTable rows={standings} columns={["team", "played", "won", "lost", "no_result", "points", "net_run_rate"]} />
    {!!squad.length && <><h2>Match squads</h2><HandbookTable rows={squad} columns={["name", "appearances", "role", "country", "overseas"]} /></>}
    {!!performance.length && <><h2>Player history</h2>
      <ResponsiveContainer width="100%" height={230}>
        <BarChart data={performance}><CartesianGrid /><XAxis dataKey="season" /><YAxis /><Tooltip />
          <Bar dataKey="runs" fill="#118064" />
        </BarChart>
      </ResponsiveContainer>
      <HandbookTable rows={performance} columns={["season", "matches", "runs", "batting_strike_rate", "wickets", "economy"]} />
    </>}
    {!!venueStats.length && <><h2>Venue across seasons</h2><HandbookTable rows={venueStats}
      columns={["season", "delivery_matches", "first_innings_avg", "second_innings_avg", "chasing_win_pct", "boundary_pct", "pace_economy", "spin_economy"]} /></>}
  </section>;
}

function PlayerCard({
  player,
  rank,
  bowling,
  source,
}: {
  player: Player;
  rank: number;
  bowling: boolean;
  source: (data: Stat | Chunk) => void;
}) {
  const historical = player.stats.some(row => typeof row.season === "number");
  const metric = historical ? "rate" : bowling ? "economy" : "strike_rate";
  const stats = historical ? player.stats.filter(row => row.split !== "context") : ["powerplay", "middle", "death"].flatMap((phase) =>
    player.stats.filter(
      (row) =>
        row.phase === phase &&
        row.matchup === "all" &&
        row.discipline === (bowling ? "bowling" : "batting")
    )
  );
  return (
    <article className="player">
      <div className="flex items-start gap-3">
        <b className="rank">{String(rank).padStart(2, "0")}</b>
        <div className="flex-1">
          <h3>{player.name}</h3>
          <small>
            {player.country} · {player.role}
          </small>
        </div>
        <strong className="accent">{money(player.base_price_cr)}</strong>
      </div>
      <div
        className="chart"
        role="img"
        aria-label={bowling ? "Economy by phase" : "Strike rate by phase"}
      >
        <ResponsiveContainer width="100%" height={125}>
          <BarChart data={stats} margin={{ left: -27, right: 8, top: 10 }}>
            <CartesianGrid vertical={false} stroke="#263044" />
            <XAxis
              dataKey={historical ? "season" : "phase"}
              tick={{ fill: "#a6b1c6", fontSize: 10 }}
              axisLine={false}
              tickLine={false}
            />
            <YAxis
              tick={{ fill: "#a6b1c6", fontSize: 10 }}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip
              cursor={{ fill: "#253049" }}
              contentStyle={{
                background: "#131b2c",
                border: "1px solid #33425c",
              }}
            />
            <Bar
              dataKey={metric}
              name={bowling ? "Economy" : "Strike rate"}
              fill="#56dfb2"
              radius={[4, 4, 0, 0]}
              maxBarSize={45}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
      {player.claims.map((claim) => (
        <p className="claim" key={claim.citation}>
          {claim.text}{" "}
          <button
            className="citation"
            onClick={() => {
              const row = player.stats.find(
                (stat) => stat.id === claim.citation
              );
              if (row) source(row);
            }}
          >
            [stats]
          </button>
        </p>
      ))}
      {player.evidence.length ? (
        player.evidence.map((chunk) => (
          <button
            className="citation"
            key={chunk.id}
            onClick={() => source(chunk)}
          >
            View {chunk.synthetic ? "synthetic " : ""}scouting source ↗
          </button>
        ))
      ) : (
        <small>{player.evidence_note}</small>
      )}
    </article>
  );
}

function ApprovalPanel({
  run,
  submit,
  busy,
}: {
  run: Run;
  submit: (approval: Approval) => void;
  busy: boolean;
}) {
  const gate = run.gate!;
  const [editing, setEditing] = useState(false);
  const [selected, setSelected] = useState(
    (run.state.shortlist || []).map((player) => player.player_id)
  );
  const [ceilings, setCeilings] = useState<Record<string, number | null>>({});
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [recipients, setRecipients] = useState<Record<string, string>>({});
  const [brief, setBrief] = useState("");
  const clarification = gate.gate === "clarification";
  const outreach = gate.gate === "outreach";
  const selectedRecipients = Object.fromEntries(Object.entries(recipients)
    .filter(([, address]) => address.trim()));
  const validRecipients = Object.values(selectedRecipients)
    .every(address => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(address.trim()));
  return (
    <section className="panel approval">
      <h2>
        <ShieldCheck size={18} />
        {gateNames[gate.gate]}
      </h2>
      <p>
        {gate.question || (outreach
          ? "Enter a verified recipient for each email you want to send. Leave the address blank to skip a draft."
          : "Review the agent output before continuing this run.")}
      </p>
      {clarification && (
        <textarea
          aria-label="Clarifying details"
          value={brief}
          onChange={(e) => setBrief(e.target.value)}
        />
      )}
      {editing &&
        gate.gate === "shortlist" &&
        run.state.shortlist?.map((player) => (
          <label className="edit-row" key={player.player_id}>
            <input
              type="checkbox"
              checked={selected.includes(player.player_id)}
              onChange={(e) =>
                setSelected(
                  e.target.checked
                    ? [...selected, player.player_id]
                    : selected.filter((id) => id !== player.player_id)
                )
              }
            />
            {player.name}
          </label>
        ))}
      {gate.gate === "bids" &&
        run.state.bid_plan?.map((bid) => (
          <label className="edit-row" key={bid.player_id}>
            <span>
              {bid.rank}. {bid.name}
              {bid.historical_price && <small className="block">
                {bid.historical_price.sale.season} sale {money(bid.historical_price.sale.price_cr)}
                {bid.historical_price.performance_since.map(row =>
                  <span className="block" key={row.season}>{row.season}: {row.runs} runs, {row.wickets} wickets</span>)}
              </small>}
            </span>
            {editing ? (
              <input
                aria-label={bid.name + " ceiling"}
                type="number"
                step="0.01"
                min={bid.base_price_cr}
                max={bid.ceiling_cr}
                defaultValue={bid.ceiling_cr}
                onChange={(e) =>
                  setCeilings({
                    ...ceilings,
                    [bid.player_id]:
                      e.target.value === "" ? null : Number(e.target.value),
                  })
                }
              />
            ) : (
              <b>{money(bid.ceiling_cr)}</b>
            )}
          </label>
        ))}
      {gate.gate === "outreach" &&
        run.state.drafts?.map((draft) => (
          <div className="draft" key={draft.player_id}>
            <strong>{draft.subject}</strong>
            <label className="edit-row">
              Recipient
              <input type="email" maxLength={254} autoComplete="off"
                value={recipients[draft.player_id] || ""}
                onChange={e => setRecipients({...recipients, [draft.player_id]: e.target.value})}
              />
            </label>
            {editing ? (
              <textarea
                aria-label={draft.subject}
                defaultValue={draft.body}
                onChange={(e) =>
                  setDrafts({ ...drafts, [draft.player_id]: e.target.value })
                }
              />
            ) : (
              <p>{draft.body}</p>
            )}
          </div>
        ))}
      <div className="flex gap-2 flex-wrap mt-4">
        <button
          className="primary"
          disabled={busy || (clarification && !brief.trim()) ||
            (outreach && (!Object.keys(selectedRecipients).length || !validRecipients))}
          onClick={() =>
            submit({
              gate: gate.id,
              action: editing || clarification ? "edit" : "approve",
              ...(clarification
                ? { brief }
                : editing && gate.gate === "shortlist"
                ? { player_ids: selected }
                : editing && gate.gate === "bids"
                ? { ceilings }
                : outreach
                ? { drafts: editing ? drafts : {}, recipients: selectedRecipients }
                : {}),
            })
          }
        >
          {outreach ? "Approve and send email" : clarification
            ? "Continue"
            : editing
            ? "Save and continue"
            : "Approve"}{" "}
          <ArrowRight size={16} />
        </button>
        {!clarification && (
          <button
            className="secondary"
            disabled={busy}
            onClick={() => setEditing(!editing)}
          >
            {editing ? "Cancel edit" : "Edit"}
          </button>
        )}
        <button
          className="secondary"
          disabled={busy}
          onClick={() => submit({ gate: gate.id, action: "reject" })}
        >
          {outreach ? "Skip email" : "Reject"}
        </button>
      </div>
    </section>
  );
}

type WorkspaceUser = { username: string; role: "viewer" | "analyst" | "approver" };

function App() {
  const [user, setUser] = useState<WorkspaceUser | null>();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [sessionError, setSessionError] = useState("");
  useEffect(() => {
    request<{ user: WorkspaceUser | null }>("/auth/session")
      .then(result => setUser(result.user))
      .catch(() => { setSessionError("Could not check your session."); setUser(null); });
    const expired = () => { setSessionError("Your session ended. Sign in again."); setUser(null); };
    window.addEventListener("auctionforge:session-expired", expired);
    return () => window.removeEventListener("auctionforge:session-expired", expired);
  }, []);

  async function signIn() {
    setPending(true);
    setSessionError("");
    try {
      const result = await request<{ user: WorkspaceUser }>("/auth/login", { username, password });
      setPassword("");
      setUser(result.user);
    } catch (error) {
      setSessionError((error as Error).message);
    } finally {
      setPending(false);
    }
  }

  async function signOut() {
    try {
      const response = await fetch("/api/auth/logout", { method: "POST" });
      if (!response.ok) throw new Error("Sign-out failed. Try again.");
      setUser(null);
      setSessionError("");
    } catch (error) {
      setSessionError((error as Error).message);
    }
  }

  if (user) return <Workspace user={user} signOut={signOut} sessionError={sessionError} />;
  return <main>
    <section className="panel ipl-chat auth-panel">
      <h1>AuctionForge</h1>
      {user === undefined ? <p>Checking your session…</p> : <>
        <form onSubmit={event => { event.preventDefault(); void signIn(); }}>
          <h2>Sign in</h2>
          <label htmlFor="auth-username">Username</label>
          <input id="auth-username" required autoComplete="username" maxLength={80}
            value={username} onChange={event => setUsername(event.target.value)} />
          <label htmlFor="auth-password">Password</label>
          <input id="auth-password" required autoComplete="current-password" maxLength={256} type="password"
            value={password} onChange={event => setPassword(event.target.value)} />
          {sessionError && <p className="error" role="alert">{sessionError}</p>}
          <button className="primary" type="submit" disabled={pending}>{pending ? "Signing in…" : "Sign in"}</button>
        </form>
      </>}
    </section>
  </main>;
}

function Workspace({user, signOut, sessionError}: {
  user: WorkspaceUser; signOut: () => Promise<void>; sessionError: string;
}) {
  const canRun = user.role !== "viewer";
  const [integrations, setIntegrations] = useState<Integrations>();
  const [page, setPage] = useState<"workspace" | "history" | "chat" | "handbook">("workspace");
  const [brief, setBrief] = useState(briefs[0][1]);
  const [team, setTeam] = useState("CSK");
  const [teamData, setTeamData] = useState<Team>();
  const [run, setRun] = useState<Run>();
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [source, setSource] = useState<Stat | Chunk>();
  const [showSquad, setShowSquad] = useState(false);
  const [selectedPlayer, setSelectedPlayer] = useState("");
  const [id, setId] = useState(
    () => new URLSearchParams(window.location.search).get("run") || ""
  );
  const teamView = run?.state.franchise || teamData;

  useEffect(() => {
    request<Integrations>("/config")
      .then(setIntegrations)
      .catch(() => setError("Could not load integration settings."));
  }, []);

  useEffect(() => {
    if (!integrations?.ready) return;
    let current = true;
    request<Team>("/franchises/" + team)
      .then((value) => {
        if (current) setTeamData(value);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [team, integrations?.ready]);

  useEffect(() => {
    if (!id || !integrations?.ready) return;
    const stream = new EventSource("/api/runs/" + id + "/events");
    stream.onmessage = (event) => {
      const data: Run = JSON.parse(event.data);
      setRun(data);
      if (data.status !== "running") stream.close();
    };
    stream.onerror = () => {
      stream.close();
      request<Run>("/runs/" + id)
        .then(setRun)
        .catch((e) => setError(e.message));
    };
    return () => stream.close();
  }, [id, busy, integrations?.ready]);

  const selectRun = (runId: string) => {
    setId(runId);
    setPage("workspace");
    window.history.replaceState({}, "", "?run=" + runId);
  };

  const start = async () => {
    setBusy(true);
    setError("");
    try {
      const data = await request<Run>("/runs", { brief, team });
      setRun(data);
      setSelectedPlayer("");
      selectRun(data.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const submit = async (approval: Approval) => {
    setBusy(true);
    setError("");
    try {
      await request("/runs/" + id + "/resume", approval);
      setRun(
        (current) =>
          current && { ...current, status: "running", gate: undefined }
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const openHistory = async () => {
    setPage("history");
    setError("");
    try {
      setHistory(await request<HistoryItem[]>("/runs"));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const shortlist = run?.state.shortlist || [];
  const player =
    shortlist.find((item) => item.player_id === selectedPlayer) || shortlist[0];
  const maxSquad = run?.state.limits?.squad || 25;
  const maxOverseas = run?.state.limits?.overseas || 8;
  const events = run?.state.events || [];

  return (
    <div className="shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="AuctionForge home">
          <span>
            <Bolt size={20} fill="currentColor" />
          </span>
          AuctionForge
        </a>
        <nav>
          <button
            className={page === "workspace" ? "active" : ""}
            onClick={() => setPage("workspace")}
          >
            <Target size={16} /> War room
          </button>
          <button
            className={page === "chat" ? "active" : ""}
            onClick={() => { setError(""); setPage("chat"); }}
            disabled={!canRun}
          >
            <MessageSquare size={16} /> IPL Q&A
          </button>
          <button
            className={page === "history" ? "active" : ""}
            onClick={openHistory}
          >
            <History size={16} /> Run history
          </button>
          <button className={page === "handbook" ? "active" : ""} onClick={() => setPage("handbook")}>
            <ClipboardList size={16} /> Handbook
          </button>
        </nav>
        <div className="workspace-account">
          <span>{user.username} · {user.role}</span>
          <button className="secondary" onClick={() => void signOut()}>Sign out</button>
        </div>
      </header>
      <main>
        {(error || sessionError) && (
          <p className="error" role="alert">
            {error || sessionError}
          </p>
        )}
        {integrations?.ready === false ? (
          <section className="panel">
            <h1>Live setup required</h1>
            <ul className="list-disc pl-5 my-4">
              {integrations.setup_issues.map(issue => <li key={issue}>{issue}</li>)}
            </ul>
            <p>After updating the listed inputs, recreate the API container and refresh this page.</p>
          </section>
        ) : page === "chat" ? (
          <IplChat />
        ) : page === "handbook" ? (
          <HandbookExplorer />
        ) : page === "history" ? (
          <section className="panel history">
            <h1>Run history</h1>
            {history.length ? (
              history.map((item) => (
                <button
                  className="history-row"
                  key={item.id}
                  onClick={() => {
                    setRun(undefined);
                    selectRun(item.id);
                  }}
                >
                  <b>{item.team}</b>
                  <span>{item.brief}</span>
                  <small>{item.created_at}</small>
                  <ArrowRight size={16} />
                </button>
              ))
            ) : (
              <p>No saved runs yet.</p>
            )}
          </section>
        ) : (
          <>
            <div className="heading">
              <div>
                <div className="eyebrow">
                  <Radio size={14} /> IPL AUCTION WORKSPACE
                </div>
                <h1>Auction war room</h1>
                <p>
                  Scout targets, set bid ceilings and adapt your auction board.
                </p>
              </div>
              <label className="team-control">
                Franchise
                <select value={team} onChange={(e) => setTeam(e.target.value)}>
                  {teams.map((item) => (
                    <option key={item}>{item}</option>
                  ))}
                </select>
              </label>
            </div>
            <div className="layout">
              <div className="stack">
                <section className="panel">
                  <h2>
                    <ClipboardList size={18} /> Scouting brief
                  </h2>
                  <textarea
                    aria-label="Scouting brief"
                    value={brief}
                    onChange={(e) => setBrief(e.target.value)}
                    maxLength={3000}
                  />
                  <div className="brief-footer">
                    <div className="samples">
                      {briefs.map(([label, sample]) => (
                        <button
                          className="secondary"
                          key={label}
                          onClick={() => setBrief(sample)}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                    <button
                      className="primary"
                      onClick={start}
                      disabled={
                        !canRun ||
                        !integrations?.ready ||
                        busy ||
                        run?.status === "running" ||
                        brief.trim().length < 8
                      }
                    >
                      Run scouting <ArrowRight size={16} />
                    </button>
                  </div>
                </section>
                {run?.error && (
                  <p className="error" role="alert">
                    {run.error}
                  </p>
                )}
                {run?.state.errors?.map((message) => (
                  <p className="error" key={message}>
                    {message}
                  </p>
                ))}
                {run?.gate && run.status === "paused" && (
                  (user.role === "approver" || (canRun && run.gate.gate === "clarification")) ? (
                    <ApprovalPanel key={run.gate.id} run={run} submit={submit} busy={busy} />
                  ) : (
                    <section className="panel">
                      <h2>{gateNames[run.gate.gate]}</h2>
                      <p>{run.gate.gate === "clarification" ? "An analyst or approver" : "An approver"} must complete this step.</p>
                    </section>
                  )
                )}
                <section className="panel">
                  <div className="section-head">
                    <h2>
                      <Target size={18} /> Shortlist board
                    </h2>
                    {run && <span className="status">{run.status}</span>}
                  </div>
                  {shortlist.length ? (
                    <>
                      <div className="tabs" aria-label="Shortlisted players">
                        {shortlist.map((item) => (
                          <button
                            className={player === item ? "active" : ""}
                            key={item.player_id}
                            onClick={() => setSelectedPlayer(item.player_id)}
                          >
                            {item.name}
                          </button>
                        ))}
                      </div>
                      <PlayerCard
                        player={player}
                        rank={shortlist.indexOf(player) + 1}
                        bowling={
                          run?.state.profile?.role === "bowler" ||
                          !!run?.state.profile?.bowling_style
                        }
                        source={setSource}
                      />
                    </>
                  ) : (
                    <div className="empty">
                      <Target size={34} />
                      <h3>
                        {run?.status === "running"
                          ? "Scouting in progress"
                          : run
                          ? "No shortlisted players"
                          : "Your shortlist will appear here"}
                      </h3>
                      <p>
                        {run
                          ? "Candidates need to match the brief and meet the historical sample threshold."
                          : "Run a scouting brief to compare phase statistics and evidence."}
                      </p>
                    </div>
                  )}
                </section>
                {!!run?.state.web_context?.length && (
                  <section className="panel">
                    <h2>Auction search results</h2>
                    <ul>
                      {run.state.web_context.filter(result => /^https?:\/\//i.test(result.url)).map((result, index) => (
                        <li key={result.url + index}>
                          <a className="citation" href={result.url} target="_blank" rel="noreferrer">{result.title || result.url}</a>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
                {!!run?.state.outreach?.length && (
                  <section className="panel">
                    <h2>Emails accepted by the mail server</h2>
                    <ul>
                      {run.state.outreach.map(receipt => (
                        <li key={receipt.message_id}>{receipt.subject} · {receipt.recipient}</li>
                      ))}
                    </ul>
                  </section>
                )}
                {run?.state.dossiers?.board && (
                  <section className="panel">
                    <h2>
                      <Download size={18} /> Board dossier
                    </h2>
                    <pre>{run.state.dossiers.board}</pre>
                    <div className="flex flex-wrap gap-2">
                      <a
                        className="secondary"
                        href={"/api/runs/" + id + "/report/pdf"}
                      >
                        Export PDF
                      </a>
                      <a
                        className="secondary"
                        href={"/api/runs/" + id + "/report/md"}
                      >
                        Export Markdown
                      </a>
                    </div>
                  </section>
                )}
              </div>
              <aside className="stack">
                {integrations && (
                  <section className="panel">
                    <h2>Integrations</h2>
                    {integrations.pool_season && <p>Player pool · IPL {integrations.pool_season} auction</p>}
                    <p>Brief model · {integrations.llm}</p>
                    <p>Search · {integrations.search}</p>
                    <p>Vector store · {integrations.vector_store || "local"}</p>
                    <p>Email · {integrations.email}</p>
                  </section>
                )}
                <section className="panel">
                  <div className="section-head">
                    <h2>
                      <Users size={18} /> Purse & squad
                    </h2>
                    <span className="status">{teamView?.id || team}</span>
                  </div>
                  <div className="purse">
                    {teamView ? money(teamView.purse_cr) : "—"}
                  </div>
                  <small>Remaining purse</small>
                  <div className="meter">
                    <span>Squad slots</span>
                    <b>
                      {teamView?.squad.length ?? "—"} / {maxSquad}
                    </b>
                    <progress
                      value={teamView?.squad.length || 0}
                      max={maxSquad}
                    />
                  </div>
                  <div className="meter">
                    <span>Overseas slots</span>
                    <b>
                      {teamView?.overseas_count ?? "—"} / {maxOverseas}
                    </b>
                    <progress
                      value={teamView?.overseas_count || 0}
                      max={maxOverseas}
                    />
                  </div>
                  <button
                    className="citation"
                    onClick={() => setShowSquad(!showSquad)}
                  >
                    {showSquad ? "Hide squad" : "View squad"}
                  </button>
                  {showSquad && (
                    <ul className="squad">
                      {teamView?.squad.map((member) => (
                        <li key={member.player_id}>
                          {member.name} <small>{member.role}</small>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
                <section className="panel">
                  <div className="section-head">
                    <h2>
                      <Activity size={18} /> Agent activity
                    </h2>
                    <span className="status">{events.length} events</span>
                  </div>
                  <div className="event-list" aria-live="polite">
                    {events.length ? (
                      [...events].reverse().map((event, index) => (
                        <div className="event" key={index}>
                          <i />
                          <div>
                            <strong>{format(event.agent)}</strong>
                            <small>
                              {event.tool} · {event.status}
                            </small>
                          </div>
                          <small>
                            {event.duration_ms} ms
                            <br />
                            {event.tokens} tokens
                          </small>
                        </div>
                      ))
                    ) : (
                      <p>
                        Agent and tool events will appear here during a run.
                      </p>
                    )}
                  </div>
                  {run?.usage && (
                    <small>
                      {(run.usage.input_tokens || 0) +
                        (run.usage.output_tokens || 0)}{" "}
                      tokens · ${(run.usage.cost_usd || 0).toFixed(4)}
                    </small>
                  )}
                </section>
              </aside>
            </div>
          </>
        )}
      </main>
      {source && (
        <dialog open className="source" aria-label="Citation source">
          <div className="section-head">
            <h2>Citation source</h2>
            <button className="secondary" onClick={() => setSource(undefined)}>
              Close
            </button>
          </div>
          <code>{source.id}</code>
          {"text" in source ? (
            <>
              <p>{source.text}</p>
              <small>{source.synthetic ? "Synthetic scouting note" : "Scouting source"} · {source.source}</small>
            </>
          ) : (
            <dl>
              {Object.entries(source)
                .filter(([key, value]) => key !== "id" && value !== null)
                .map(([key, value]) => (
                  <div key={key}>
                    <dt>{format(key)}</dt>
                    <dd>{String(value)}</dd>
                  </div>
                ))}
            </dl>
          )}
        </dialog>
      )}
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
