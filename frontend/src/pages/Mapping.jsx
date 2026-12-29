import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { Head, Message, Table } from '../components/ui.jsx'
import { useApp, useConfig, useLoad } from '../context.js'
import { count } from '../logic.js'

const NOBODY = 'अभी कोई नहीं'

/** Which constituencies are on which form, and which AIC and ZIC have it. For the Super Admin and the DHs. */
export default function Mapping() {
  const { setMe, toast } = useApp()
  const { hi, acsOf, zoneOf } = useConfig()
  const { data, error, reload } = useLoad('/mapping')
  const { data: people, error: peopleError } = useLoad('/users')
  const [map, setMap] = useState(null)
  const [open, setOpen] = useState('')
  const [search, setSearch] = useState('')
  useEffect(() => { if (data) setMap(data) }, [data])
  if (!map || !people) return <Message error={error || peopleError} />

  const show = (d) => { setOpen(d); window.scrollTo(0, 0) }
  const names = (acs) => acsOf(acs).map((a) => a.hindi).join(', ')
  const text = (d) => `${d} ${hi(d)} ${hi(zoneOf(d))} ${map[d].map((f) => `${f.AIC} ${f.ZIC} ${acsOf(f.acs).map((a) => `${a.hindi} ${a.name}`).join(' ')}`).join(' ')}`
  const found = Object.keys(map).filter((d) => text(d).toLowerCase().includes(search.trim().toLowerCase()))
  const forms = Object.values(map).flat().length
  const saved = async (next) => {
    setMap(next); show(''); toast(`${hi(open)}: mapping saved.`)
    setMe(await api('/me')) // the list of forms has changed
  }

  return <>
    <Head title="Mapping" note={`${count(Object.keys(map).length, 'district')}, ${count(forms, 'form')} a month`}>
      <input type="text" aria-label="Search" placeholder="Search district, constituency or username" style={{ width: 'min(100%, 320px)' }} value={search} onChange={(e) => setSearch(e.target.value)} /></Head>
    <div className="wrap">
      {open && <Editor key={open} district={open} was={map[open]} people={people} onSaved={saved}
        onReload={() => { show(''); reload() }} onCancel={() => show('')} />}
      <Table heads={['District', 'Constituencies on each form', 'AIC', 'ZIC', '']} empty="No district matches."
        rows={found.map((d) => {
          const each = (what) => map[d].map((f, i) => <div key={f.name} style={{ marginTop: i ? 8 : 0 }}>{what(f)}</div>)
          return { key: d, cells: [
            <b>{hi(d)}</b>, each((f) => <>{map[d].length > 1 && <b>{hi(f.name)}: </b>}{names(f.acs)}</>),
            each((f) => <>{f.AIC || NOBODY}{map[d].length > 1 && <small> ({hi(f.name).match(/भाग \d+/)?.[0]})</small>}</>),
            each((f) => f.ZIC || NOBODY), <button className="link" onClick={() => show(d)}>Change</button>] }
        })} />
    </div>
  </>
}

function Editor({ district, was, people, onSaved, onReload, onCancel }) {
  const { hi, acsOf } = useConfig()
  const [forms, setForms] = useState(was.map((f, i) => ({ ...f, key: i })))
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const all = acsOf(was.flatMap((f) => f.acs))
  const set = (key, part) => setForms(forms.map((f) => (f.key === key ? { ...f, ...part } : f)))
  // Each constituency is on one form: choosing it here takes it off the other.
  const move = (key, no) => setForms(forms.map((f) => ({ ...f, acs: f.key === key ? [...new Set([...f.acs, no])].sort((a, b) => a - b) : f.acs.filter((n) => n !== no) })))
  const add = () => setForms([...forms, { key: Math.max(...forms.map((f) => f.key)) + 1, name: '', acs: [], AIC: '', ZIC: forms[0].ZIC }])
  const remove = (key) => { // its constituencies go to the first form that stays
    const gone = forms.find((f) => f.key === key), rest = forms.filter((f) => f.key !== key)
    setForms(rest.map((f, i) => (i ? f : { ...f, acs: [...f.acs, ...gone.acs].sort((a, b) => a - b) })))
  }
  const empty = forms.some((f) => !f.acs.length)
  const save = async () => {
    setBusy(true); setError(null)
    try {
      const next = await api(`/mapping/${encodeURIComponent(district)}`, { method: 'PUT', body: { was, forms: forms.map(({ key, ...f }) => f) } })
      await onSaved(next)
    } catch (e) { setError(e); setBusy(false) }
  }
  const pick = (f, role) => <label className="f">{role}<select value={f[role]} onChange={(e) => set(f.key, { [role]: e.target.value })}>
    <option value="">{NOBODY}</option>{people.filter((p) => p.role === role && (p.active || p.id === f[role])).map((p) => <option key={p.id}>{p.id}</option>)}</select></label>

  return <div className="box" style={{ marginBottom: 20 }}>
    <div className="row"><h2>{hi(district)}</h2><span className="sp" /><button className="link" onClick={onCancel}>Close</button></div>
    <p className="mut">Each form is filled in by one AIC. Tap a constituency to put it on that form. For a new login, first add the person on the <Link to="/users">Users</Link> page.</p>
    {forms.map((f, i) => <div className="c" key={f.key} role="group" aria-label={`Form ${i + 1}`} style={{ marginTop: 14 }}>
      <div className="row"><b>Form {i + 1}</b>{pick(f, 'AIC')}{pick(f, 'ZIC')}<span className="sp" />
        {forms.length > 1 && <button className="link no" onClick={() => remove(f.key)}>Remove this form</button>}</div>
      <div className="chips" style={{ marginTop: 10 }}>{all.map((a) => {
        const on = f.acs.includes(a.no)
        return <button type="button" key={a.no} className={`chip ${on ? 'on' : ''}`} aria-pressed={on} onClick={() => move(f.key, a.no)}>{a.no} {a.hindi}</button>
      })}</div>
      {!f.acs.length && <p className="mut" style={{ marginTop: 8 }}>Choose at least one constituency for this form.</p>}
    </div>)}
    <p className="note" style={{ marginTop: 14 }}>Reports that were already submitted stay as they are. The change applies to this month&apos;s forms that were never submitted, and to every month after.</p>
    {error && <p className="err" role="alert">{error.message} {error.status === 409 && <button className="btn" onClick={onReload}>Reload</button>}</p>}
    <div className="row" style={{ marginTop: 14 }}>
      <button className="btn p" disabled={busy || empty} onClick={save}>Save mapping</button>
      {forms.length < all.length && <button className="btn" onClick={add}>Add a form for another AIC</button>}
      <button className="btn" onClick={onCancel}>Cancel</button></div>
  </div>
}
