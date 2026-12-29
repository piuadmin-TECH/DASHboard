import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useApp, useConfig } from '../context.js'
import { since, TOTAL } from '../logic.js'
import { FormButtons, Stage, withAic } from './ui.jsx'

// The columns of the board: name, the stages in it, and whose column it is.
const COLUMNS = [['With AIC', ['draft', 'returned_aic']], ['With ZIC', ['zic', 'returned_zic'], 'ZIC'], ['With GM', ['gm'], 'GM'], ['Approved', ['approved']]]
const LIMIT = 8 // a longer column ends with "Show more"

const formUrl = (district) => `/forms/${encodeURIComponent(district)}`
const moved = (form) => form.history.at(-1)?.at || ''

/** Every form of the month in the column of whoever has it now. */
export default function Board({ forms, reload }) {
  const { me } = useApp()
  const { hi } = useConfig()
  const [open, setOpen] = useState([]) // columns shown in full
  const out = forms.filter((f) => ['rejected', 'removed'].includes(f.stage))
  return <>
    <div className="board">{COLUMNS.map(([name, stages, role]) => {
      const mine = role === me.role
      // The longest wait first; in Approved, the latest first. Forms never sent have no time and go last.
      const list = forms.filter((f) => stages.includes(f.stage))
        .sort((a, b) => (name === 'Approved' ? moved(b).localeCompare(moved(a)) : !moved(a) - !moved(b) || moved(a).localeCompare(moved(b))))
      const cut = !open.includes(name) && list.length > LIMIT
      return <div className={`col ${mine ? 'me' : ''}`} key={name}>
        <h3><span>{name}{mine && ' (you)'}</span><span>{list.length}</span></h3>
        {mine && !list.length && <small style={{ padding: '0 4px' }}>Nothing is waiting for you.</small>}
        {(cut ? list.slice(0, LIMIT) : list).map((f) => <Card key={f.district} form={f} reload={reload} />)}
        {cut && <button type="button" className="link" style={{ justifySelf: 'start' }} onClick={() => setOpen([...open, name])}>Show {list.length - LIMIT} more</button>}
      </div>
    })}</div>
    {out.length > 0 && <div className="out"><b>Rejected or removed</b>{out.map((f) =>
      <span key={f.district}><Link className="link" to={formUrl(f.district)}>{hi(f.district)}</Link><Stage stage={f.stage} /></span>)}</div>}
  </>
}

function Card({ form, reload }) {
  const { hi } = useConfig()
  const last = form.history.at(-1)
  const returned = form.stage.startsWith('returned')
  const pending = form.can_edit && !withAic(form) // it waits for this person's decision
  return <div className="card">
    <div className="row"><Link to={formUrl(form.district)}>{hi(form.district)}</Link>{returned && <span className="pill y">Returned</span>}</div>
    <small>{form.aic || 'तय नहीं'}{last && form.stage !== 'approved' && ` · waiting ${since(last.at)}`}</small>
    {returned && last.note && <p className="note">{last.note}</p>}
    {form.done != null && <div className="prog"><div className="meter"><i style={{ width: `${(form.done / TOTAL) * 100}%` }} /></div>{form.done} of {TOTAL} topics</div>}
    {pending && <FormButtons brief form={form} reload={reload} />}
  </div>
}
