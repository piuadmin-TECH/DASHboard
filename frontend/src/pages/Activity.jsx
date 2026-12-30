import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { Head, Message, Table } from '../components/ui.jsx'
import { dateTime } from '../logic.js'

const WHAT = {
  sign_in: 'Signed in', sign_in_google: 'Signed in with Google', google_unknown: 'Google sign-in refused, the email is on no account', user_email: 'Changed Google account of', sign_out: 'Signed out', wrong_password: 'Wrong password', locked: 'Locked after 5 wrong passwords',
  refused_off: 'Tried to sign in, account is off', password_changed: 'Changed own password', password_reset: 'Gave a new password to',
  download: 'Downloaded', user_added: 'Added user', user_on: 'Turned on account', user_off: 'Turned off account',
  user_districts: 'Changed districts of', mapping: 'Changed the mapping of', summary_approved: 'Approved the summary of', backup: 'Backup saved', backup_failed: 'Backup failed',
}

export default function Activity() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const load = async (before = 0) => {
    setBusy(true); setError('')
    try {
      const next = await api(`/activity?before=${before}`)
      setData((old) => ({ ...next, rows: before ? [...old.rows, ...next.rows] : next.rows, more: next.rows.length === next.size }))
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  useEffect(() => { load() }, [])
  if (!data) return <Message error={error} />
  return <>
    <Head title="Activity" note="Sign-ins, downloads and changes to users and the mapping. Newest first, in India time." />
    <div className="wrap">
      {error && <p className="err" role="alert">{error}</p>}
      {data.backup && <p className="mut">Last backup: {dateTime(data.backup)}</p>}
      <Table heads={['When', 'Who', 'What', 'Details']} empty="Nothing recorded yet."
        rows={data.rows.map((r) => ({ key: r.id, cells: [dateTime(r.at), <b>{r.user_id}</b>, WHAT[r.action] || r.action, r.detail || '–'] }))} />
      {data.more && <button className="btn" disabled={busy} onClick={() => load(data.rows.at(-1).id)}>Show older</button>}
    </div>
  </>
}
