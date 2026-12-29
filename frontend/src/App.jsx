import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api } from './api.js'
import { AppContext } from './context.js'
import { DID, hindiName, periodLabel } from './logic.js'
import { ChangePassword, SignIn } from './pages/SignIn.jsx'
import Activity from './pages/Activity.jsx'
import AicHome from './pages/AicHome.jsx'
import Dashboard from './pages/Dashboard.jsx'
import StateDashboard from './pages/StateDashboard.jsx'
import Forms from './pages/Forms.jsx'
import FormPage from './pages/FormPage.jsx'
import Approved from './pages/Approved.jsx'
import Mapping from './pages/Mapping.jsx'
import Notifications from './pages/Notifications.jsx'
import Submissions from './pages/Submissions.jsx'
import Summaries from './pages/Summaries.jsx'
import Tracking from './pages/Tracking.jsx'
import Users from './pages/Users.jsx'
import { dropUnsaved, listUnsaved } from './unsaved.js'

const HOME = { AIC: ['My districts', AicHome], ZIC: ['Dashboard', Dashboard], GM: ['Dashboard', StateDashboard], 'Super Admin': ['Dashboard', StateDashboard] }

const POLL = 15000

/** Asks the server for notifications every 15 seconds. */
function useNotices(me, toast) {
  const [notices, setNotices] = useState([])
  const [news, setNews] = useState(0)
  const newest = useRef(null)
  const id = me && !me.must_change ? me.id : null
  const hindi = me?.hindi
  useEffect(() => {
    newest.current = null
    setNotices([])
    if (!id) return undefined
    let live = true
    const ask = () => api('/notifications').then((list) => {
      if (!live) return
      setNotices(list)
      const top = list[0]?.id || 0
      if (newest.current != null && top > newest.current) {
        toast(`${hindiName(hindi, list[0].district)}: ${list[0].by_id} (${list[0].by_role}) ${DID[list[0].action]}।`)
        setNews((n) => n + 1)
      }
      newest.current = top
    }, () => {}) // the next try may work; pages show their own errors
    ask()
    const timer = setInterval(ask, POLL)
    return () => { live = false; clearInterval(timer) }
  }, [id, hindi, toast])
  const markSeen = (ids) => {
    setNotices((list) => list.map((n) => (ids.includes(n.id) ? { ...n, seen: 1 } : n)))
    api('/notifications/seen', { method: 'POST', body: { ids } }).catch((e) => toast(e.message))
  }
  return { notices, news, markSeen }
}

/** Points to forms with typing that has not reached the server, once their page is no longer open. */
function Unsaved({ me, period, setPeriod }) {
  const { pathname } = useLocation()
  const [list, setList] = useState([])
  useEffect(() => {
    let timer = 0
    const look = () => {
      clearTimeout(timer)
      const now = listUnsaved(me.id).filter((u) => !(u.period === period && decodeURIComponent(pathname) === `/forms/${u.district}`))
      if (now.length) timer = setTimeout(() => setList(now), 1500) // a save on its way needs a moment
      else setList([])
    }
    look()
    window.addEventListener('unsaved', look)
    return () => { clearTimeout(timer); window.removeEventListener('unsaved', look) }
  }, [me.id, period, pathname])
  return list.map((u) => {
    const name = hindiName(me.hindi, u.district)
    return <div className="note keep" role="alert" key={u.district + u.period}>
      <span><b>{name}, {periodLabel(u.period)}:</b> your last changes are not saved yet. They are kept on this device. Open the form when you have internet to save them.</span>
      <Link className="btn" to={`/forms/${encodeURIComponent(u.district)}`} onClick={() => setPeriod(u.period)}>Open form</Link>
      <button className="link no" onClick={() => window.confirm(`Delete the unsaved changes to ${name}?`) && dropUnsaved(me.id, u.district, u.period)}>Delete them</button>
    </div>
  })
}

export default function App() {
  const [me, setMe] = useState(undefined) // undefined: asking the server; null: signed out
  const [period, setPeriod] = useState('')
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const timer = useRef(0)
  const go = useNavigate()

  const load = useCallback(() => api('/me').then((m) => {
    setMe(m)
    setPeriod(m.periods[0])
    setError('')
  }, (e) => (e.status === 401 ? setMe(null) : setError(e.message))), [])
  useEffect(() => {
    load()
    const out = () => setMe(null)
    window.addEventListener('signed-out', out)
    return () => window.removeEventListener('signed-out', out)
  }, [load])

  const toast = useCallback((text) => {
    setNote(text)
    clearTimeout(timer.current)
    timer.current = setTimeout(() => setNote(''), 5000)
  }, [])
  const { notices, news, markSeen } = useNotices(me, toast)
  const signOut = async () => {
    try { await api('/sign-out', { method: 'POST' }); setMe(null); go('/') } catch (e) { toast(e.message) }
  }

  if (error) return <div className="wrap"><div className="c"><p className="err">{error}</p><button className="btn" onClick={load}>Try again</button></div></div>
  if (me === undefined) return <div className="wrap"><p>Loading…</p></div>
  if (!me) return <SignIn onDone={() => { go('/'); load() }} />
  if (me.must_change) return <ChangePassword onDone={load} />

  const [homeName, Home] = HOME[me.role]
  const admin = me.role === 'Super Admin'
  const unseen = notices.filter((n) => !n.seen).length
  const link = ({ isActive }) => (isActive ? 'on' : '')
  return (
    <AppContext.Provider value={{ me, setMe, period, setPeriod, toast, notices, news, markSeen }}>
      <div className="app">
      <div className="menu">
        <b>AlphaNode</b>
        <select aria-label="Month" value={period} onChange={(e) => setPeriod(e.target.value)}>
          {me.periods.map((p) => <option key={p} value={p}>{periodLabel(p)}</option>)}</select>
        <nav>
          <NavLink to="/" end className={link}>{homeName}</NavLink>
          <NavLink to="/forms" className={link}>{me.role === 'AIC' ? 'My forms' : 'Forms'}</NavLink>
          {admin && <NavLink to="/districts" className={link}>District progress</NavLink>}
          {me.role !== 'AIC' && <NavLink to="/summaries" className={link}>Summaries</NavLink>}
          {me.role !== 'AIC' && <NavLink to="/tracking" className={link}>Tracking</NavLink>}
          <NavLink to="/submissions" className={link}>Past submissions</NavLink>
          {(admin || me.role === 'GM') && <NavLink to="/approved" className={link}>Approved records</NavLink>}
          <NavLink to="/notifications" className={link}>Notifications{unseen > 0 && <i>{unseen}</i>}</NavLink>
          {admin && <NavLink to="/mapping" className={link}>Mapping</NavLink>}
          {admin && <NavLink to="/users" className={link}>Users</NavLink>}
          {admin && <NavLink to="/activity" className={link}>Activity</NavLink>}
        </nav>
        <div className="who"><span>{me.id}</span><Link className="link" to="/password">Password</Link><button className="link" onClick={signOut}>Sign out</button></div>
      </div>
      <main>
      <Unsaved me={me} period={period} setPeriod={setPeriod} />
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/submissions" element={<Submissions />} />
        <Route path="/notifications" element={<Notifications />} />
        {me.role !== 'AIC' && <Route path="/summaries" element={<Summaries />} />}
        {me.role !== 'AIC' && <Route path="/tracking" element={<Tracking />} />}
        <Route path="/forms" element={<Forms />} />
        <Route path="/forms/:district" element={<FormPage />} />
        {admin && <Route path="/districts" element={<AicHome />} />}
        {admin && <Route path="/mapping" element={<Mapping />} />}
        {admin && <Route path="/users" element={<Users />} />}
        {admin && <Route path="/activity" element={<Activity />} />}
        <Route path="/password" element={<ChangePassword inside onDone={() => { toast('Your password is changed.'); go('/') }} />} />
        {(admin || me.role === 'GM') && <Route path="/approved" element={<Approved />} />}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </main>
      </div>
      <div role="status" aria-live="polite">{note && <div className="toast">{note}</div>}</div>
    </AppContext.Provider>
  )
}
