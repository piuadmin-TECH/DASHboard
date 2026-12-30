import { Link } from 'react-router-dom'
import { Head, Message, Stage, Table, When } from '../components/ui.jsx'
import { useApp, useConfig, useLoad } from '../context.js'
import { dateTime, track, periodLabel } from '../logic.js'

export default function Tracking() {
  const { period } = useApp()
  const { hi, zoneOf } = useConfig()
  const { data: forms, error } = useLoad(`/forms?period=${period}`)
  if (!forms) return <Message error={error} />
  const rows = forms.map((f) => ({ f, t: track(f) }))
    .sort((a, b) => (b.t.last?.at || '').localeCompare(a.t.last?.at || '') || a.f.district.localeCompare(b.f.district))
  return <>
    <Head title="Tracking" note={periodLabel(period)}><b>{rows.filter((r) => r.t.aic).length} of {forms.length} submitted</b></Head>
    <div className="wrap">
      <small>Latest change first. Times are in India time.</small>
      <Table heads={['District', 'Zone', 'AIC', 'Submitted', 'ZIC approved', 'GM decided', 'Status', 'Since', '']} rows={rows.map(({ f, t }) => ({ key: f.district, cells: [
        <b>{hi(f.district)}</b>, hi(zoneOf(f.district)), f.aic || 'तय नहीं', <When entry={t.aic} />, <When entry={t.zic} />, <When entry={t.gm} />,
        <Stage stage={f.stage} />, t.last ? dateTime(t.last.at) : 'शुरू नहीं हुआ',
        <Link className="link" to={`/forms/${encodeURIComponent(f.district)}`}>Open</Link>,
      ] }))} />
    </div>
  </>
}
