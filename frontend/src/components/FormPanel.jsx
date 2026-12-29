import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useApp, useConfig } from '../context.js'
import { dateTime, decided, DID, isDone, TOTAL, track } from '../logic.js'
import { TakeButton } from '../pages/FormPage.jsx'
import { canTake } from './ui.jsx'

// Which of these appear is decided by the server, for this person and this stage.
const BUTTONS = [['submit', 'Approve and send to ZIC', 'ok'], ['accept', 'Approve and send to GM', 'ok'], ['approve', 'Approve as final', 'ok'],
  ['return_zic', 'Return to ZIC', ''], ['return_aic', 'Return to AIC', ''], ['reject', 'Reject', 'no'], ['remove', 'Remove form', 'no'],
  ['reopen', 'Reopen form', 'p'], ['restore', 'Restore form', 'p']]
const NEEDS_NOTE = ['return_zic', 'return_aic', 'reject', 'remove', 'reopen']

/** What this person can do with the whole form: approve it, return it, take it over and so on. */
export function FormPanel({ editor, onTaken }) {
  const { me, toast } = useApp()
  const { hi } = useConfig()
  const { form, status, error, approveRest, act, retry } = editor
  const { district } = form
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const go = useNavigate()
  const open = form.can_edit
  const buttons = BUTTONS.filter(([k]) => form.actions.includes(k))
  const left = form.answers.filter((a) => !isDone(a)).length
  const decide = async (action) => {
    if (action === 'reopen' && form.stage === 'approved' && note.trim() && !window.confirm('This form will leave the approved records and go back to the GM. The old final copy is kept in the database. Continue?')) return
    setBusy(true)
    const done = await act(action, note)
    setBusy(false)
    if (done) { toast(`${hi(district)}: ${me.stages[done.stage]}.`); go('/forms') }
  }
  const marking = form.can_mark
  const { ok, back, left: undecided } = decided(form, me.tag)
  const waiting = form.answers.filter((a, i) => isDone(a) && !form.marks[i]?.[me.tag] && !form.locked.includes(i)).length
  const blocked = (action) => ['accept', 'approve'].includes(action) && (back > 0 || (me.role !== 'Super Admin' && undecided > 0))
  const label = (action, text) => (!marking || !action.startsWith('return_') ? text
    : `Return ${back ? `${back} ${back === 1 ? 'point' : 'points'}` : 'whole form'} to ${action === 'return_zic' ? 'ZIC' : 'AIC'}`)
  return <>
      {buttons.length > 0 && <div className="c">
        <h2>{marking ? 'Whole form' : 'Your decision'}</h2>
        {open && left > 0 && <p className="note" style={{ marginTop: 10 }}>{left} {left === 1 ? 'topic is' : 'topics are'} not finished. Fill {left === 1 ? 'it' : 'them'} in, or return the form, before approving.</p>}
        {marking && <>
          <p style={{ marginTop: 10 }}><b>{ok} of {TOTAL} points approved</b>{back > 0 && `, ${back} to return`}{undecided > 0 && `, ${undecided} to decide`}</p>
          {waiting > 0 && <button className="btn full" disabled={busy} onClick={approveRest}>{ok || back ? `Approve the other ${waiting}` : `Approve all ${waiting} points`}</button>}
          {back > 0 && <p className="note" style={{ marginTop: 10 }}>Only the points marked “To return” open for changes. The rest stay as they are.</p>}</>}
        {buttons.some(([k]) => NEEDS_NOTE.includes(k)) && <>
          <label className="l" htmlFor="note" style={{ display: 'block' }}>Remark on the whole form</label>
          <textarea id="note" rows="3" maxLength="2000" value={note} onChange={(e) => setNote(e.target.value)} />
          <small>{form.actions.includes('reopen') ? 'Needed to reopen.' : back ? 'Needed to reject or remove. The points to return have their own remarks.' : 'Needed to return the whole form, reject or remove.'}</small></>}
        {error && <p className="err" role="alert">{error}</p>}
        {status === 'Not saved' && <button className="btn full" onClick={retry}>Try to save now</button>}
        {buttons.map(([k, t, c]) => <button key={k} className={`btn full ${c}`} disabled={busy || blocked(k)} onClick={() => decide(k)}>{label(k, t)}</button>)}
      </div>}
      {!open && canTake(form) && <div className="c take"><h2>This form is not with you now</h2>
        <p>You can take it over to edit, remark and approve it yourself.</p>
        {error && <p className="err" role="alert">{error}</p>}
        <TakeButton editor={editor} onTaken={onTaken} /></div>}
      {error && !buttons.length && !canTake(form) && <p className="err" role="alert">{error}</p>}
  </>
}

export function Track({ form }) {
  const { aic, zic, gm } = track(form)
  return <div className="c"><h2>Tracking</h2>
    <ol className="steps">{[['Submitted', aic], ['ZIC approved', zic], [gm?.action === 'reject' ? 'Rejected' : 'Final approval', gm]].map(([name, h], k) =>
      <li key={name}><span className={`d ${h ? 'k' : ''}`}>{h ? '✓' : k + 1}</span>
        <div><b>{name}</b><br /><small>{h ? `${dateTime(h.at)}, ${h.user_id}` : 'अभी नहीं'}</small></div></li>)}</ol>
    {form.history.length > 0 && <><h3 style={{ margin: '18px 0 0', fontSize: 16 }}>History</h3>
      {[...form.history].reverse().map((h, k) => <p key={k} style={{ marginTop: 10 }}><b>{h.user_id}</b> {DID[h.action]}
        {h.note && <><br />“{h.note}”</>}<br /><small>{dateTime(h.at)}</small></p>)}</>}
  </div>
}
