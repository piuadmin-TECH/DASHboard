import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, exportUrl, formPath } from '../api.js'
import { useApp, useConfig } from '../context.js'
import { colour, dateTime, decided, signed, TOTAL, track } from '../logic.js'

const TONE = { zic: 'b', gm: 'b', returned_aic: 'y', returned_zic: 'y', approved: 'g', rejected: 'r', removed: 'r' }

export function Stage({ stage }) {
  return <span className={`pill ${TONE[stage] || ''}`}>{useApp().me.stages[stage]}</span>
}

export function Score({ value }) {
  return value == null
    ? <span className="sc" style={{ background: '#eee' }}>–</span>
    : <span className="sc" style={{ background: colour(value), color: Math.abs(value) > 1 ? '#fff' : '#1c2536' }}>{signed(value)}</span>
}

/** An average score, with one decimal. */
export function Average({ value }) {
  return value == null
    ? <span className="sc" style={{ boxShadow: 'inset 0 0 0 1px #cdd4df', color: '#5d6778' }}>–</span>
    : <span className="sc" style={{ background: colour(value), color: Math.abs(value) >= 1.5 ? '#fff' : '#1c2536' }}>{signed(value, 1)}</span>
}

export function Head({ title, note, children }) {
  return <div className="head"><div><h1>{title}</h1><small>{note}</small></div>{children}</div>
}

export function Message({ error, children }) {
  return <div className="wrap"><div className="c">{error ? <p className="err" role="alert">{error}</p> : children || 'Loading…'}</div></div>
}

export function Downloads({ districts, period, small }) {
  const look = small ? 'link' : 'btn'
  if (!districts.length) return null
  return <>
    <a className={look} href={exportUrl('xlsx', period, districts)} download>Excel</a>
    <a className={look} href={exportUrl('docx', period, districts)} download>Word</a>
  </>
}

/** Buttons of which one can be on. */
export function Choice({ options, value, onChange, small }) {
  return <div className={small ? 'chips' : 'seg'}>{options.map(([v, label]) => {
    const on = v === value
    return <button type="button" key={String(v)} aria-pressed={on} onClick={() => onChange(v)}
      className={(small ? 'chip ' : '') + (on ? 'on' : '')}>{label}</button>
  })}</div>
}

export const SCORES = [-2, -1, 0, 1, 2].map((v) => [v, signed(v)])

/** Constituency names in Hindi. */
export function AcNames({ form, acs }) {
  const { acsOf } = useConfig()
  return acs.length === form.acs.length ? `सभी ${acs.length}`
    : acsOf(acs).map((a) => a.hindi).join(', ')
}

/** A table that turns into labelled rows on a phone. */
export function Table({ heads, rows, empty = 'Nothing here.' }) {
  if (!rows.length) return <p className="mut">{empty}</p>
  return <div className="sheet"><table className="stack"><tbody>
    <tr>{heads.map((h, i) => <th key={i}>{h}</th>)}</tr>
    {rows.map(({ key, cells, style, className }) => <tr key={key} style={style} className={className}>
      {cells.map((c, i) => <td key={i} data-l={heads[i]}>{c}</td>)}</tr>)}
  </tbody></table></div>
}

/** When something happened, and who did it. */
export function When({ entry }) {
  return entry ? <><span style={{ whiteSpace: 'nowrap' }}>{dateTime(entry.at)}</span><br /><small>{entry.user_id}</small></> : <span className="mut">अभी नहीं</span>
}

// The server says what this person can do with each form: can_edit and actions.
export const canTake = (form) => form.actions.includes('take')
export const withAic = (form) => ['draft', 'returned_aic'].includes(form.stage)
const NEXT = { submit: 'send it to the ZIC', accept: 'send it to the GM', approve: 'save it as final' }
/** The approval that comes next at this stage. */
export const approval = (form) => ['submit', 'accept', 'approve'].find((a) => form.actions.includes(a))

/** Edit, Approve, Remove and Restore for one form, wherever a form is listed. `brief` leaves out Edit and Remove. */
export function FormButtons({ form, reload, brief }) {
  const { me, period, toast } = useApp()
  const { hi } = useConfig()
  const [busy, setBusy] = useState(false)
  const url = `/forms/${encodeURIComponent(form.district)}`
  // A ZIC or GM decides point by point, so the form is opened first unless all points are approved.
  const next = form.can_mark && me.role !== 'Super Admin' && decided(form, me.tag).ok < TOTAL ? null : approval(form)
  const act = async (action, note = '') => {
    setBusy(true)
    try {
      const f = await api(formPath(form.district, period, '/action'), { method: 'POST', body: { version: form.version, action, note } })
      toast(`${hi(form.district)}: ${me.stages[f.stage]}.`)
    } catch (e) {
      window.alert(e.message)
    }
    setBusy(false)
    reload()
  }
  const approve = () => window.confirm(`Approve the ${hi(form.district)} form and ${NEXT[next]}?`) && act(next)
  const remove = () => {
    if (me.role === 'AIC') return window.confirm(`Remove the ${hi(form.district)} form? You can restore it later.`) && act('remove')
    const note = window.prompt(`Why are you removing the ${hi(form.district)} form? It can be restored later.`)
    return note?.trim() && act('remove', note)
  }
  const view = form.answers && !(me.role === 'AIC' && form.can_edit)
  return <div className="acts">
    {view && <Link className="link" to={url}>{form.can_edit ? 'Review' : 'View'}</Link>}
    {!form.answers && canTake(form) && <Link className="link" to={url}>Fill in</Link>}
    {form.can_edit && !brief && <Link className="link" to={`${url}?edit=1`}>Edit</Link>}
    {form.can_edit && next && <button className="link ok" disabled={busy} onClick={approve}>Approve</button>}
    {form.can_edit && !brief && <button className="link no" disabled={busy} onClick={remove}>Remove</button>}
    {form.actions.includes('restore') && <button className="link" disabled={busy} onClick={() => act('restore')}>Restore</button>}
  </div>
}

export function FormTable({ forms, reload, empty }) {
  const { period } = useApp()
  const { hi } = useConfig()
  return <Table empty={empty} heads={['District', 'AIC', 'Submitted', 'Stage', 'Latest remark', 'Actions', 'Download']}
    rows={forms.map((f) => ({ key: f.district, cells: [
      <Link className="link name" to={`/forms/${encodeURIComponent(f.district)}`}>{hi(f.district)}</Link>, f.aic || 'तय नहीं', <When entry={track(f).aic} />, <Stage stage={f.stage} />, f.history.at(-1)?.note,
      <FormButtons form={f} reload={reload} />,
      f.answers && <div className="acts"><Downloads small districts={[f.district]} period={period} /></div>,
    ] }))} />
}
