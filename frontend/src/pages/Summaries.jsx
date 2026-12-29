import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { Head, Message } from '../components/ui.jsx'
import { useApp, useConfig, useLoad } from '../context.js'
import { dateTime, periodLabel } from '../logic.js'

const LEVELS = [['state', 'State'], ['division', 'Divisions'], ['district', 'Districts']]
const STATES = {
  waiting: ['', 'Not ready yet'], empty: ['y', 'To write'], wanted: ['b', 'Being drafted'], draft: ['y', 'Draft to check'],
  changed: ['r', 'Report changed: check again'], approved: ['g', 'Approved'],
}

/** Where a ZIC, GM or Super Admin checks, corrects and approves the summaries that the dashboard shows. */
export default function Summaries() {
  const { period } = useApp()
  const { data, error, reload } = useLoad(`/summaries?period=${period}`)
  if (!data) return <Message error={error} />
  const todo = data.items.filter((w) => ['empty', 'draft', 'changed'].includes(w.state)).length
  return <>
    <Head title="Summaries" note={periodLabel(period)}><b>{todo ? `${todo} to check or write` : 'Nothing to do now'}</b></Head>
    <div className="wrap">
      <small>The dashboard shows a summary only after you approve it here. Until then it shows an automatic text made from scores and headings.</small>
      {LEVELS.map(([level, label]) => {
        const list = data.items.filter((w) => w.level === level)
        return list.length > 0 && <section key={level}><h2>{label}</h2>
          <div className="sums">{list.map((w) => <Summary key={w.name + w.source + w.state + w.tries} w={w} drafting={data.drafting} reload={reload} />)}</div></section>
      })}
    </div>
  </>
}

function Summary({ w, drafting, reload }) {
  const { period, toast } = useApp()
  const { hi } = useConfig()
  const drafted = w.draft.map((s) => s.text).join(' ')
  const [text, setText] = useState(w.state === 'approved' || w.state === 'changed' ? w.text : drafted)
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [asked, setAsked] = useState([]) // what is not in the reports: approve only after a second yes
  const [tone, label] = STATES[w.state]
  const name = w.level === 'state' ? 'पूरा राज्य' : w.level === 'division' ? `${hi(w.name)} संभाग` : hi(w.name)
  const step = async (action) => {
    setBusy(true)
    try {
      const r = await api(`/summaries?period=${period}`, { method: 'POST', body: { level: w.level, name: w.name, source: w.source, action, text, sure: asked.length > 0 } })
      if (r.check) setAsked(r.check)
      else { toast(action === 'approve' ? `${name}: approved. It is on the dashboard now.` : `${name}: a new draft is on its way.`); reload() }
    } catch (e) {
      window.alert(e.message)
      if (e.status === 409) reload()
    }
    setBusy(false)
  }
  const head = <><b>{name}</b><span className={`pill ${tone}`}>{label}</span></>
  if (w.state === 'waiting') return <div className="sum"><div className="row">{head}</div>
    <p className="mut">{w.level === 'district' ? 'The ZIC has to approve every form of this district first.' : 'The summaries of its districts have to be approved first.'}</p></div>
  return <div className="sum">
    <div className="row">{head}{w.state === 'approved' && <small>{w.approved_by}, {dateTime(w.at)}</small>}</div>
    {w.state === 'approved' && !open ? <p className="para">{w.text}</p> : <>
      {w.problems.length > 0 && w.state === 'draft' && <p className="note">The draft may have mistakes: {w.problems.join(' ')}</p>}
      <label className="l" htmlFor={`t-${w.level}-${w.name}`}>सारांश <small>({text.length} of {w.limit} letters)</small></label>
      <textarea id={`t-${w.level}-${w.name}`} rows="4" maxLength={w.limit} value={text} disabled={w.state === 'wanted'}
        onChange={(e) => { setText(e.target.value); setAsked([]) }} />
      {asked.length > 0 && <p className="note" role="alert">{asked.join(' ')} Check it. If it is right, press Approve anyway.</p>}
    </>}
    <div className="row">
      {(w.state !== 'approved' || open) && <button className="btn p" disabled={busy || !text.trim() || w.state === 'wanted'} onClick={() => step('approve')}>{asked.length ? 'Approve anyway' : 'Approve'}</button>}
      {w.state === 'approved' && !open && <button className="btn" onClick={() => setOpen(true)}>Correct</button>}
      {drafting && w.state !== 'wanted' && w.state !== 'approved' && <button className="btn" disabled={busy} onClick={() => step('draft')}>{w.draft.length ? 'Draft again' : 'Ask for a draft'}</button>}
    </div>
    <details><summary>What it is written from ({w.sources.length})</summary>
      <ol>{w.sources.map((s, i) => <li key={i} className={w.draft.some((d) => d.sources.includes(i + 1)) ? 'used' : ''}>
        <b>{s.topic}{s.places && `, ${s.places}`}</b> {s.text}</li>)}</ol>
      {w.level === 'district' && <p>{w.forms.map((f) => <Link className="link" key={f} to={`/forms/${encodeURIComponent(f)}`}>{hi(f)}: open form</Link>)}</p>}</details>
  </div>
}
