import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Activity, ArrowRight, Bolt, ClipboardList, Download, History, Radio, ShieldCheck, Target, Users } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import './style.css'

type Scalar = string | number | boolean | null
type Stat = { id: string; phase: string; discipline: string; matchup: string; economy?: number; strike_rate?: number; balls: number } & Record<string, Scalar | undefined>
type Chunk = { id: string; source: string; text: string; synthetic: boolean }
type Player = { player_id: string; name: string; role: string; country: string; base_price_cr: number; stats: Stat[]; claims: {text: string; citation: string}[]; evidence: Chunk[]; evidence_note: string }
type Bid = {player_id: string; name: string; rank: number; base_price_cr: number; ceiling_cr: number; reason: string}
type Draft = {player_id: string; subject: string; body: string}
type Team = {id: string; purse_cr: number; overseas_count: number; squad: {player_id: string; name: string; role: string}[]}
type AgentEvent = {agent: string; tool: string; status: string; duration_ms: number; tokens: number}
type Gate = { id: string; gate: string; question?: string }
type Run = {
  id: string; status: string; gate?: Gate; error?: string; usage: Record<string, number>;
  state: {brief?: string; profile?: {role: string; phase: string; budget_cap_cr: number; bowling_style?: string};
    shortlist?: Player[]; franchise?: Team; events?: AgentEvent[]; bid_plan?: Bid[];
    drafts?: Draft[]; dossiers?: Record<string,string>; errors?: string[];
    sales?: {message: string; purse_before: number; purse_after: number}[];
    replay_diff?: {name: string; old_rank: number | null; new_rank: number | null; old_ceiling: number | null; new_ceiling: number | null}[];
    limits?: {squad: number; overseas: number};
  }
}
type HistoryItem = {id: string; team: string; brief: string; created_at: string}
type Approval = {gate: string; action: 'approve' | 'edit' | 'reject'; player_ids?: string[]; ceilings?: Record<string, number | null>; drafts?: Record<string, string>; brief?: string}

const teams = ['CSK', 'DC', 'GT', 'KKR', 'LSG', 'MI', 'PBKS', 'RR', 'RCB', 'SRH']
const briefs = [
  ['Death bowling', 'We lost our death-overs specialist. Find an Indian seamer under Rs 4 Cr who is strong at the death, and tell me who we can realistically afford.'],
  ['Powerplay batting', 'Find a left-handed batter for the powerplay under Rs 3 Cr.'],
  ['Middle-over spin', 'Find an Indian spinner for the middle overs under Rs 3 Cr.'],
]
const gateNames: Record<string, string> = {shortlist: 'Approve shortlist', bids: 'Approve bid ceilings', outreach: 'Approve outreach', clarification: 'Clarify brief'}
const money = (value: number) => '₹' + value.toLocaleString('en-IN', {maximumFractionDigits: 2}) + ' Cr'
const format = (text: string) => text.replaceAll('_', ' ')

async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch('/api' + path, body === undefined ? undefined : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
  })
  const result = await response.json()
  if (!response.ok) throw new Error(typeof result.error?.message === 'string' ? result.error.message : 'Request failed')
  return result
}

function PlayerCard({player, rank, bowling, source}: {player: Player; rank: number; bowling: boolean; source: (data: Stat | Chunk) => void}) {
  const metric = bowling ? 'economy' : 'strike_rate'
  const stats = ['powerplay', 'middle', 'death'].flatMap(phase =>
    player.stats.filter(row => row.phase === phase && row.matchup === 'all' && row.discipline === (bowling ? 'bowling' : 'batting')))
  return <article className="player">
    <div className="flex items-start gap-3"><b className="rank">{String(rank).padStart(2, '0')}</b>
      <div className="flex-1"><h3>{player.name}</h3><small>{player.country} · {player.role}</small></div>
      <strong className="accent">{money(player.base_price_cr)}</strong></div>
    <div className="chart" role="img" aria-label={bowling ? 'Economy by phase' : 'Strike rate by phase'}>
      <ResponsiveContainer width="100%" height={125}>
        <BarChart data={stats} margin={{left:-27,right:8,top:10}}>
          <CartesianGrid vertical={false} stroke="#263044"/><XAxis dataKey="phase" tick={{fill:'#a6b1c6',fontSize:10}} axisLine={false} tickLine={false}/>
          <YAxis tick={{fill:'#a6b1c6',fontSize:10}} axisLine={false} tickLine={false}/>
          <Tooltip cursor={{fill:'#253049'}} contentStyle={{background:'#131b2c',border:'1px solid #33425c'}}/>
          <Bar dataKey={metric} name={bowling ? 'Economy' : 'Strike rate'} fill="#56dfb2" radius={[4,4,0,0]} maxBarSize={45}/>
        </BarChart>
      </ResponsiveContainer>
    </div>
    {player.claims.map(claim => <p className="claim" key={claim.citation}>{claim.text} <button className="citation" onClick={() => {
      const row = player.stats.find(stat => stat.id === claim.citation)
      if (row) source(row)
    }}>[stats]</button></p>)}
    {player.evidence.length ? player.evidence.map(chunk => <button className="citation" key={chunk.id} onClick={() => source(chunk)}>View synthetic scouting source ↗</button>) : <small>{player.evidence_note}</small>}
  </article>
}

function ApprovalPanel({run, submit, busy}: {run: Run; submit: (approval: Approval) => void; busy: boolean}) {
  const gate = run.gate!
  const [editing, setEditing] = useState(false)
  const [selected, setSelected] = useState((run.state.shortlist || []).map(player => player.player_id))
  const [ceilings, setCeilings] = useState<Record<string, number | null>>({})
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [brief, setBrief] = useState('')
  const clarification = gate.gate === 'clarification'
  return <section className="panel approval">
    <h2><ShieldCheck size={18}/>{gateNames[gate.gate]}</h2>
    <p>{gate.question || 'Review the agent output before continuing this run.'}</p>
    {clarification && <textarea aria-label="Clarifying details" value={brief} onChange={e => setBrief(e.target.value)} />}
    {editing && gate.gate === 'shortlist' && run.state.shortlist?.map(player => <label className="edit-row" key={player.player_id}>
      <input type="checkbox" checked={selected.includes(player.player_id)} onChange={e => setSelected(e.target.checked ? [...selected, player.player_id] : selected.filter(id => id !== player.player_id))}/>{player.name}
    </label>)}
    {gate.gate === 'bids' && run.state.bid_plan?.map(bid => <label className="edit-row" key={bid.player_id}>
      <span>{bid.rank}. {bid.name}</span>{editing ? <input aria-label={bid.name + ' ceiling'} type="number" step="0.01" min={bid.base_price_cr} max={bid.ceiling_cr} defaultValue={bid.ceiling_cr}
        onChange={e => setCeilings({...ceilings,[bid.player_id]: e.target.value === '' ? null : Number(e.target.value)})}/> : <b>{money(bid.ceiling_cr)}</b>}
    </label>)}
    {gate.gate === 'outreach' && run.state.drafts?.map(draft => <div className="draft" key={draft.player_id}>
      <strong>{draft.subject}</strong>{editing ? <textarea aria-label={draft.subject} defaultValue={draft.body} onChange={e => setDrafts({...drafts,[draft.player_id]:e.target.value})}/> : <p>{draft.body}</p>}
    </div>)}
    <div className="flex gap-2 flex-wrap mt-4">
      <button className="primary" disabled={busy || (clarification && !brief.trim())} onClick={() => submit({
        gate:gate.id, action:editing || clarification ? 'edit' : 'approve', ...(clarification ? {brief} :
          editing && gate.gate === 'shortlist' ? {player_ids:selected} : editing && gate.gate === 'bids' ? {ceilings} : editing ? {drafts} : {}),
      })}>{clarification ? 'Continue' : editing ? 'Save and continue' : 'Approve'} <ArrowRight size={16}/></button>
      {!clarification && <button className="secondary" disabled={busy} onClick={() => setEditing(!editing)}>{editing ? 'Cancel edit' : 'Edit'}</button>}
      <button className="secondary" disabled={busy} onClick={() => submit({gate:gate.id,action:'reject'})}>Reject</button>
    </div>
  </section>
}

function App() {
  const [page, setPage] = useState<'workspace'|'history'>('workspace')
  const [brief, setBrief] = useState(briefs[0][1])
  const [team, setTeam] = useState('CSK')
  const [teamData, setTeamData] = useState<Team>()
  const [run, setRun] = useState<Run>()
  const [history, setHistory] = useState<HistoryItem[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [source, setSource] = useState<Stat | Chunk>()
  const [showSquad, setShowSquad] = useState(false)
  const [selectedPlayer, setSelectedPlayer] = useState('')
  const [id, setId] = useState(() => new URLSearchParams(window.location.search).get('run') || '')
  const teamView = run?.state.franchise || teamData

  useEffect(() => {
    let current = true
    request<Team>('/franchises/' + team).then(value => {if (current) setTeamData(value)}).catch(() => {})
    return () => { current = false }
  }, [team])

  useEffect(() => {
    if (!id) return
    const stream = new EventSource('/api/runs/' + id + '/events')
    stream.onmessage = event => {
      const data: Run = JSON.parse(event.data)
      setRun(data)
      if (data.status !== 'running') stream.close()
    }
    stream.onerror = () => {
      stream.close()
      request<Run>('/runs/' + id).then(setRun).catch(e => setError(e.message))
    }
    return () => stream.close()
  }, [id, busy])

  const selectRun = (runId: string) => {
    setId(runId)
    setPage('workspace')
    window.history.replaceState({}, '', '?run=' + runId)
  }

  const start = async () => {
    setBusy(true); setError('')
    try {
      const data = await request<Run>('/runs', {brief,team})
      setRun(data); setSelectedPlayer(''); selectRun(data.id)
    } catch (e) {setError((e as Error).message)}
    finally {setBusy(false)}
  }

  const submit = async (approval: Approval) => {
    setBusy(true); setError('')
    try {
      await request('/runs/' + id + '/resume', approval)
      setRun(current => current && {...current, status:'running', gate:undefined})
    } catch (e) {setError((e as Error).message)}
    finally {setBusy(false)}
  }

  const replay = async () => {
    const bid = run?.state.bid_plan?.[0]
    if (!bid || !teamView) return
    setBusy(true); setError('')
    try {
      await request('/simulate/auction', {run_id:id, sale:{
        player_id:bid.player_id, team:teamView.id, price_cr:bid.base_price_cr,
      }})
      setRun(current => current && {...current, status:'running', gate:undefined})
    } catch (e) {setError((e as Error).message)}
    finally {setBusy(false)}
  }

  const openHistory = async () => {
    setPage('history'); setError('')
    try {setHistory(await request<HistoryItem[]>('/runs'))}
    catch (e) {setError((e as Error).message)}
  }

  const shortlist = run?.state.shortlist || []
  const player = shortlist.find(item => item.player_id === selectedPlayer) || shortlist[0]
  const maxSquad = run?.state.limits?.squad || 25
  const maxOverseas = run?.state.limits?.overseas || 8
  const events = run?.state.events || []

  return <div className="shell">
    <header className="topbar">
      <a className="brand" href="/" aria-label="AuctionForge home"><span><Bolt size={20} fill="currentColor"/></span>AuctionForge</a>
      <nav><button className={page === 'workspace' ? 'active' : ''} onClick={() => setPage('workspace')}><Target size={16}/> War room</button>
        <button className={page === 'history' ? 'active' : ''} onClick={openHistory}><History size={16}/> Run history</button></nav>
      <div className="scenario"><i/> Offline demo scenario</div>
    </header>
    <main>
      {error && <p className="error" role="alert">{error}</p>}
      {page === 'history' ? <section className="panel history"><h1>Run history</h1>
        {history.length ? history.map(item => <button className="history-row" key={item.id} onClick={() => {setRun(undefined); selectRun(item.id)}}>
          <b>{item.team}</b><span>{item.brief}</span><small>{item.created_at}</small><ArrowRight size={16}/></button>) : <p>No saved runs yet.</p>}
      </section> : <>
        <div className="heading"><div><div className="eyebrow"><Radio size={14}/> IPL AUCTION WORKSPACE</div>
          <h1>Auction war room</h1><p>Scout targets, set bid ceilings and adapt your auction board.</p></div>
          <label className="team-control">Franchise<select value={team} onChange={e => setTeam(e.target.value)}>{teams.map(item => <option key={item}>{item}</option>)}</select></label>
        </div>
        <div className="layout">
          <div className="stack">
            <section className="panel"><h2><ClipboardList size={18}/> Scouting brief</h2>
              <textarea aria-label="Scouting brief" value={brief} onChange={e => setBrief(e.target.value)} maxLength={3000}/>
              <div className="brief-footer"><div className="samples">{briefs.map(([label, sample]) => <button className="secondary" key={label} onClick={() => setBrief(sample)}>{label}</button>)}</div>
                <button className="primary" onClick={start} disabled={busy || run?.status === 'running' || brief.trim().length < 8}>Run scouting <ArrowRight size={16}/></button></div>
            </section>
            {run?.error && <p className="error" role="alert">{run.error}</p>}
            {run?.state.errors?.map(message => <p className="error" key={message}>{message}</p>)}
            {run?.gate && run.status === 'paused' && <ApprovalPanel key={run.gate.id} run={run} submit={submit} busy={busy}/>}
            <section className="panel"><div className="section-head"><h2><Target size={18}/> Shortlist board</h2>{run && <span className="status">{run.status}</span>}</div>
              {shortlist.length ? <>
                <div className="tabs" aria-label="Shortlisted players">{shortlist.map(item => <button className={player === item ? 'active' : ''} key={item.player_id} onClick={() => setSelectedPlayer(item.player_id)}>{item.name}</button>)}</div>
                <PlayerCard player={player} rank={shortlist.indexOf(player) + 1} bowling={run?.state.profile?.role === 'bowler' || !!run?.state.profile?.bowling_style} source={setSource}/>
              </> : <div className="empty"><Target size={34}/><h3>{run?.status === 'running' ? 'Scouting in progress' : run ? 'No shortlisted players' : 'Your shortlist will appear here'}</h3><p>{run ? 'Candidates need to match the brief and meet the historical sample threshold.' : 'Run a scouting brief to compare phase statistics and evidence.'}</p></div>}
            </section>
            {!!(run?.state.bid_plan?.length || run?.state.sales?.length) && <section className="panel replay">
              <div className="section-head"><h2><Radio size={18}/> Auction replay</h2>
                {!!run.state.bid_plan?.length && <button className="secondary" onClick={replay} disabled={busy || run.status === 'running'}>
                  Simulate top target sale</button>}</div>
              {run.state.bid_plan?.[0] && teamView && <p>Sell {run.state.bid_plan[0].name} to {teamView.id} at the sample base price.</p>}
              {run.state.sales?.slice(-1).map(sale => <div className="sale" key={sale.message}>
                <strong>{sale.message}</strong><small>Buyer purse {money(sale.purse_before)} → {money(sale.purse_after)}</small>
              </div>)}
              {run.state.replay_diff?.map(change => <div className="edit-row" key={change.name}>
                <span>{change.name}</span><small>Rank {change.old_rank ?? '—'} → {change.new_rank ?? 'Sold / unavailable'} · {change.old_ceiling === null ? '—' : money(change.old_ceiling)} → {change.new_ceiling === null ? '—' : money(change.new_ceiling)}</small>
              </div>)}
            </section>}
            {run?.state.dossiers?.board && <section className="panel"><h2><Download size={18}/> Board dossier</h2>
              <pre>{run.state.dossiers.board}</pre><div className="flex flex-wrap gap-2">
                <a className="secondary" href={'/api/runs/' + id + '/report/pdf'}>Export PDF</a><a className="secondary" href={'/api/runs/' + id + '/report/md'}>Export Markdown</a>
              </div></section>}
          </div>
          <aside className="stack">
            <section className="panel"><div className="section-head"><h2><Users size={18}/> Purse & squad</h2><span className="status">{teamView?.id || team}</span></div>
              <div className="purse">{teamView ? money(teamView.purse_cr) : '—'}</div><small>Remaining purse · synthetic scenario</small>
              <div className="meter"><span>Squad slots</span><b>{teamView?.squad.length ?? '—'} / {maxSquad}</b><progress value={teamView?.squad.length || 0} max={maxSquad}/></div>
              <div className="meter"><span>Overseas slots</span><b>{teamView?.overseas_count ?? '—'} / {maxOverseas}</b><progress value={teamView?.overseas_count || 0} max={maxOverseas}/></div>
              <button className="citation" onClick={() => setShowSquad(!showSquad)}>{showSquad ? 'Hide squad' : 'View squad'}</button>
              {showSquad && <ul className="squad">{teamView?.squad.map(member => <li key={member.player_id}>{member.name} <small>{member.role}</small></li>)}</ul>}
            </section>
            <section className="panel"><div className="section-head"><h2><Activity size={18}/> Agent activity</h2><span className="status">{events.length} events</span></div>
              <div className="event-list" aria-live="polite">{events.length ? [...events].reverse().map((event, index) => <div className="event" key={index}>
                <i/><div><strong>{format(event.agent)}</strong><small>{event.tool} · {event.status}</small></div>
                <small>{event.duration_ms} ms<br/>{event.tokens} tokens</small>
              </div>) : <p>Agent and tool events will appear here during a run.</p>}</div>
              {run?.usage && <small>{(run.usage.input_tokens || 0) + (run.usage.output_tokens || 0)} tokens · ${(run.usage.cost_usd || 0).toFixed(4)}</small>}
            </section>
          </aside>
        </div>
      </>}
    </main>
    {source && <dialog open className="source" aria-label="Citation source"><div className="section-head"><h2>Citation source</h2><button className="secondary" onClick={() => setSource(undefined)}>Close</button></div>
      <code>{source.id}</code>{'text' in source && source.synthetic === true ? <><p>{source.text}</p><small>Synthetic scouting note · {source.source}</small></> :
        <dl>{Object.entries(source).filter(([key, value]) => key !== 'id' && value !== null).map(([key,value]) => <div key={key}><dt>{format(key)}</dt><dd>{String(value)}</dd></div>)}</dl>}</dialog>}
  </div>
}

createRoot(document.getElementById('root')!).render(<App/>)
