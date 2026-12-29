import { useNavigate } from 'react-router-dom'
import { Head, Table } from '../components/ui.jsx'
import { useApp, useConfig } from '../context.js'
import { dateTime, DID, periodShort } from '../logic.js'

export default function Notifications() {
  const { notices, markSeen, setPeriod } = useApp()
  const { hi } = useConfig()
  const go = useNavigate()
  const unseen = notices.filter((n) => !n.seen).map((n) => n.id)
  const open = (n) => {
    markSeen([n.id])
    setPeriod(n.period)
    go(`/forms/${encodeURIComponent(n.district)}`)
  }
  return <>
    <Head title="Notifications" note={unseen.length ? `${unseen.length} new` : 'Nothing new'}>
      {unseen.length > 0 && <button className="btn" onClick={() => markSeen(unseen)}>Mark all as read</button>}</Head>
    <div className="wrap">
      <Table empty="No notifications yet. You will see one here when a form is submitted, approved, returned or rejected."
        heads={['District', 'What happened', 'Remark', 'Month', 'When', '']}
        rows={notices.map((n) => ({ key: n.id, className: n.seen ? '' : 'unseen', cells: [
          <b>{hi(n.district)}</b>, `${n.by_id} (${n.by_role}) ${DID[n.action]}`, n.note,
          periodShort(n.period), dateTime(n.at),
          <button className="link" onClick={() => open(n)}>Open form</button>] }))} />
    </div>
  </>
}
