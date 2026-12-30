import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { Head, Message, Table } from '../components/ui.jsx'
import { useApp, useConfig } from '../context.js'

const hasDistricts = (role) => ['AIC', 'ZIC'].includes(role)

export default function Users() {
  const { me, toast } = useApp()
  const { hi } = useConfig()
  const [people, setPeople] = useState(null)
  const [panel, setPanel] = useState('') // '', 'add', or the ID being edited
  const [search, setSearch] = useState('')
  const [fresh, setFresh] = useState(null) // { id, password }, shown once
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false) // one change at a time, so a second click cannot undo the first

  useEffect(() => { api('/users').then(setPeople, (e) => setError(e.message)) }, [])
  const run = async (work) => {
    if (busy) return
    setError(''); setBusy(true)
    try { await work() } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  if (!people) return <Message error={error} />

  const user = people.find((p) => p.id === panel)
  const found = people.filter((p) => `${p.id} ${p.role} ${p.email} ${p.districts.map((d) => `${d} ${hi(d)}`).join(' ')}`.toLowerCase().includes(search.toLowerCase()))
  const show = (what) => { setPanel(what); setError(''); window.scrollTo(0, 0) }
  const edit = (body) => run(async () => setPeople(await api(`/users/${user.id}`, { method: 'PATCH', body })))
  const add = (body) => run(async () => {
    const r = await api('/users', { method: 'POST', body })
    setPeople(r.users); setFresh(r); setPanel(''); toast(`${r.id} added.`)
  })

  return <>
    <Head title="Users" note={`${people.length} people. Role and districts decide what each person can open.`}>
      <input type="text" aria-label="Search" placeholder="Search username, email, role or district" style={{ width: 'min(100%, 270px)' }} value={search} onChange={(e) => setSearch(e.target.value)} />
      <button className="btn p" onClick={() => show('add')}>Add user</button>
    </Head>
    <div className="wrap">
      {error && <p className="err" role="alert">{error}</p>}
      {fresh && <div className="note">First password for <b>{fresh.id}</b>: <span className="pw">{fresh.password}</span><br />
        Give it to them now, it is not shown again. They choose their own at first sign-in. <button className="link" onClick={() => setFresh(null)}>Hide</button></div>}
      {panel === 'add' && <AddUser people={people} onAdd={add} onCancel={() => show('')} />}
      {user && <div className="box">
        <div className="row"><h2>{user.id}, {user.role}</h2><span className="sp" /><button className="link" onClick={() => show('')}>Close</button></div>
        <Email key={user.id} value={user.email} busy={busy} onSave={(email) => edit({ email })} />
        {hasDistricts(user.role) && <Districts people={people} id={user.id} role={user.role} value={user.districts} busy={busy} onChange={(districts) => edit({ districts, was: user.districts })} />}
        {user.id !== me.id ? <div className="row" style={{ marginTop: 18 }}>
          <button className="btn" disabled={busy} onClick={() => run(async () => setFresh(await api(`/users/${user.id}/reset-password`, { method: 'POST' })))}>Give a new password</button>
          <button className={`btn ${user.active ? 'no' : ''}`} disabled={busy} onClick={() => edit({ active: !user.active })}>{user.active ? 'Turn off account' : 'Turn on account'}</button></div>
          : <p className="mut">This is your own account.</p>}
      </div>}
      <Table heads={['Username', 'Role', 'Google account', 'Can open', 'Status', '']} empty="No one matches."
        rows={found.map((p) => ({ key: p.id, cells: [
          <b>{p.id}</b>, p.role, p.email || '–', p.role === 'GM' ? 'सभी ज़िले' : p.role === 'Super Admin' ? 'सब कुछ' : p.districts.map(hi).join(', ') || 'अभी कोई ज़िला नहीं',
          <span className={`pill ${p.active ? 'g' : ''}`}>{p.active ? 'Active' : 'Turned off'}</span>,
          <button className="link" onClick={() => show(p.id)}>Edit</button>] }))} />
    </div>
  </>
}

/** The company Google account of a person. With it they can use "Sign in with Google". */
function Email({ value, busy, onSave }) {
  const [text, setText] = useState(value)
  const changed = text.trim().toLowerCase() !== value
  return <form className="row" style={{ alignItems: 'end', margin: '6px 0 14px' }} onSubmit={(e) => { e.preventDefault(); if (changed) onSave(text) }}>
    <div style={{ flex: '1 1 260px' }}><label className="l" htmlFor="email">Google account <small>(for Sign in with Google; empty: none)</small></label>
      <input type="email" id="email" value={text} autoComplete="off" placeholder="name@alphanc.in" onChange={(e) => setText(e.target.value)} /></div>
    <button className="btn" disabled={busy || !changed}>Save email</button>
  </form>
}

function Districts({ people, id, role, value, busy, onChange }) {
  const { me } = useApp()
  const { hi } = useConfig()
  const toggle = (d) => {
    const on = value.includes(d)
    const holder = !on && people.find((p) => p.id !== id && p.role === role && p.districts.includes(d))
    if (holder && !window.confirm(`${hi(d)} is with ${holder.id}. Move it to ${id || 'the new user'}?`)) return
    onChange(on ? value.filter((x) => x !== d) : [...value, d])
  }
  return <div><div className="l">Districts <small>(one or more)</small></div>
    <div className="chips">{me.forms.map((d) =>
      <button type="button" key={d} className={`chip ${value.includes(d) ? 'on' : ''}`} aria-pressed={value.includes(d)} disabled={busy} onClick={() => toggle(d)}>{hi(d)}</button>)}</div></div>
}

function AddUser({ people, onAdd, onCancel }) {
  const { me } = useApp()
  const [role, setRole] = useState('AIC')
  const [districts, setDistricts] = useState([])
  const submit = (e) => {
    e.preventDefault()
    const { id, password, email } = Object.fromEntries(new FormData(e.currentTarget))
    onAdd({ id, password, email, role, districts })
  }
  return <form className="box" onSubmit={submit}>
    <h2>Add user</h2>
    <div className="tiles" style={{ gridTemplateColumns: 'repeat(auto-fit,minmax(200px,1fr))' }}>
      <div><label className="l" htmlFor="new-id">Username</label><input type="text" id="new-id" name="id" placeholder="AIC-050" autoComplete="off" autoFocus required /></div>
      <div><label className="l" htmlFor="new-role">Role</label><select id="new-role" value={role} onChange={(e) => { setRole(e.target.value); setDistricts([]) }}>
        {['AIC', 'ZIC', 'GM', 'Super Admin'].map((r) => <option key={r}>{r}</option>)}</select></div>
      <div><label className="l" htmlFor="new-email">Google account</label><input type="email" id="new-email" name="email" autoComplete="off" placeholder="name@alphanc.in" /></div>
      <div><label className="l" htmlFor="new-pw">First password</label><input type="text" id="new-pw" name="password" minLength="10" autoComplete="off" placeholder="Leave empty to create one" /></div>
    </div>
    {hasDistricts(role) ? <Districts people={people} role={role} value={districts} onChange={setDistricts} />
      : <p className="mut">{role === 'GM' ? 'A GM sees all districts.' : 'A Super Admin can open and change everything.'}</p>}
    <div className="row"><button className="btn p">Add user</button><button type="button" className="btn" onClick={onCancel}>Cancel</button></div>
  </form>
}
