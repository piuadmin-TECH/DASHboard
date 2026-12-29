import { Link } from 'react-router-dom'
import { Downloads, Head, Message, Table } from '../components/ui.jsx'
import { useApp, useConfig, useLoad } from '../context.js'
import { dateTime, periodLabel } from '../logic.js'

export default function Approved() {
  const { period } = useApp()
  const { hi, zoneOf } = useConfig()
  const { data, error } = useLoad(`/approved?period=${period}`)
  if (!data) return <Message error={error} />
  return <>
    <Head title="Approved records" note={`${periodLabel(period)}. Final copies, read only.`}>
      <div className="row"><Downloads period={period} districts={data.map((r) => r.district)} /></div></Head>
    <div className="wrap">
      <Table empty="No form is approved for this month yet." heads={['District', 'Zone', 'Submitted by', 'ZIC', 'Approved by', 'Approved on', 'Edited topics', 'Download', '']}
        rows={data.map((r) => ({ key: r.district, cells: [<b>{hi(r.district)}</b>, hi(zoneOf(r.district)), r.filled_by, r.accepted_by || 'कोई नहीं', r.approved_by, dateTime(r.approved_at),
          r.edits || 'कोई नहीं', <Downloads small districts={[r.district]} period={period} />,
          <Link className="link" to={`/forms/${encodeURIComponent(r.district)}`}>View</Link>] }))} />
    </div>
  </>
}
