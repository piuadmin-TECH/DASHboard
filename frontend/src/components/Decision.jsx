import { useApp } from '../context.js'
import { isDone } from '../logic.js'

/** What others decided about one topic, and whether it is closed for changes. */
export function Marks({ form, i }) {
  const { me } = useApp()
  const others = Object.entries(form.marks[i] || {}).filter(([who]) => !(form.can_mark && who === me.tag))
  return <>
    {others.map(([who, m]) => <span key={who} className={`pill ${m === 'ok' ? 'g' : 'y'}`}>{who}: {m === 'ok' ? 'Approved' : 'To be returned'}</span>)}
    {form.fix.includes(i) && form.stage.startsWith('returned') && <span className="pill y">Returned</span>}
    {form.locked.includes(i) && <span className="pill">Locked</span>}
  </>
}

/** Approve or return one topic, with a remark. The choices are sent on together with the form. */
export function Decision({ editor, i }) {
  const { me } = useApp()
  const { form, setMark, setRemark } = editor
  const mark = form.marks[i]?.[me.tag] || '', remark = form.remarks[i]?.[me.tag] || ''
  const closed = form.locked.includes(i), done = isDone(form.answers[i])
  const set = (m) => setMark(i, me.tag, mark === m ? '' : m) // a second press takes it back
  const name = me.topics[i]
  return <div className="decide">
    {!closed && <div className="seg">
      <button type="button" className={mark === 'ok' ? 'on yes' : ''} aria-pressed={mark === 'ok'} aria-label={`Approve: ${name}`} disabled={!done} onClick={() => set('ok')}>{mark === 'ok' ? '✓ Approved' : 'Approve'}</button>
      <button type="button" className={mark === 'back' ? 'on fix' : ''} aria-pressed={mark === 'back'} aria-label={`Return: ${name}`} onClick={() => set('back')}>{mark === 'back' ? '↩ To return' : 'Return'}</button>
    </div>}
    {!done && !closed && <small>Not finished, so it can only be returned or edited.</small>}
    <label><small>{me.tag} remark</small>
      <textarea rows="2" maxLength="1000" aria-label={`${me.tag} remark: ${name}`} placeholder="टिप्पणी लिखें" value={remark} onChange={(e) => setRemark(i, me.tag, e.target.value)} /></label>
    {mark === 'back' && !remark.trim() && <small className="err">Write what should be corrected.</small>}
  </div>
}
