import { useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import logo from '../assets/logo.jpg'

function Shell({ children }) {
  return <div className="login">
    <img src={logo} alt="AlphaNode Consultancy" width="1520" height="1260" />
    <div><b>AlphaNode</b>{children}</div>
  </div>
}

/** A password field with a button that shows what was typed. */
function Password({ id, autoComplete }) {
  const [shown, setShown] = useState(false)
  return <div className="pass">
    <input type={shown ? 'text' : 'password'} id={id} name={id} autoComplete={autoComplete} autoCapitalize="none" spellCheck="false" required />
    <button type="button" className="link" aria-pressed={shown} aria-label="Show password" onClick={() => setShown(!shown)}>{shown ? 'Hide' : 'Show'}</button>
  </div>
}

function useSubmit(send, onDone) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e) => {
    e.preventDefault()
    const data = Object.fromEntries(new FormData(e.currentTarget))
    setBusy(true)
    setError('')
    try { await send(data); onDone() } catch (x) { setError(x.message) } finally { setBusy(false) }
  }
  return { error, busy, submit }
}

const GSI = 'https://accounts.google.com/gsi/client'

/** Google's script, loaded once, and only when the server has a Google client ID. */
function loadGoogle() {
  loadGoogle.done ||= new Promise((resolve, reject) => {
    const s = Object.assign(document.createElement('script'), { src: GSI, async: true, onload: resolve, onerror: reject })
    document.head.append(s)
  }).catch((e) => { loadGoogle.done = null; throw e })
  return loadGoogle.done
}

/** Google's own "Sign in with Google" button. The ID token it gives goes to the server, which checks it. */
function GoogleButton({ onDone }) {
  const box = useRef(null)
  const done = useRef(onDone)
  done.current = onDone
  const [options, setOptions] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { api('/sign-in/options').then(setOptions, () => setOptions({})) }, [])
  useEffect(() => {
    if (!options?.google_client_id) return
    let live = true
    loadGoogle().then(() => {
      if (!live || !box.current) return
      const id = window.google.accounts.id
      id.initialize({
        client_id: options.google_client_id,
        hd: options.google_domain, // Google shows only company accounts; the server checks again
        ux_mode: 'popup',
        callback: async ({ credential }) => {
          setBusy(true); setError('')
          try { await api('/sign-in/google', { method: 'POST', body: { credential } }); done.current() } catch (x) { setError(x.message) } finally { setBusy(false) }
        },
      })
      id.renderButton(box.current, { type: 'standard', theme: 'outline', size: 'large', text: 'signin_with', width: 300 })
    }, () => live && setError('Google sign-in cannot load. Check the internet, or use your username and password.'))
    return () => { live = false }
  }, [options])
  if (!options?.google_client_id) return null
  return <div className="google">
    <p className="mut">Use your @{options.google_domain} Google account.</p>
    <div ref={box} aria-busy={busy} />
    {busy && <p className="mut">Signing in…</p>}
    {error && <p className="err" role="alert">{error}</p>}
    <div className="or"><span>or</span></div>
  </div>
}

export function SignIn({ onDone }) {
  const { error, busy, submit } = useSubmit((d) => api('/sign-in', { method: 'POST', body: d }), onDone)
  return <Shell><form onSubmit={submit}>
    <h1>Sign in</h1>
    <p className="mut">Your ID decides which pages and districts you see.</p>
    <GoogleButton onDone={onDone} />
    <label className="l" htmlFor="id">Username</label>
    <input type="text" id="id" name="id" autoComplete="username" autoCapitalize="characters" required autoFocus />
    <label className="l" htmlFor="password">Password</label>
    <Password id="password" autoComplete="current-password" />
    {error && <p className="err" role="alert">{error}</p>}
    <button className="btn p" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
    <small>Forgot your password? Ask the Super Admin for a new one.</small>
  </form></Shell>
}

/** The first page after a temporary password, or a page of the app (inside) for anyone who wants a new password. */
export function ChangePassword({ onDone, inside }) {
  const { error, busy, submit } = useSubmit((d) => {
    if (d.new !== d.again) throw new Error('The two new passwords are different.')
    return api('/password', { method: 'POST', body: { current: d.current, new: d.new } })
  }, onDone)
  const form = <form className={inside ? 'box' : undefined} style={inside && { maxWidth: 440 }} onSubmit={submit}>
    {inside ? <h2>Change your password</h2> : <h1>Choose your password</h1>}
    <p className="mut">Use at least 10 characters.{inside && ' Your other devices are signed out.'}</p>
    {[['current', inside ? 'Current password' : 'Temporary password', 'current-password'], ['new', 'New password', 'new-password'], ['again', 'New password again', 'new-password']].map(([n, t, a]) =>
      <div key={n}><label className="l" htmlFor={n}>{t}</label><Password id={n} autoComplete={a} /></div>)}
    {error && <p className="err" role="alert">{error}</p>}
    <button className="btn p" disabled={busy}>{busy ? 'Saving…' : 'Save password'}</button>
  </form>
  return inside ? <div className="wrap">{form}</div> : <Shell>{form}</Shell>
}
