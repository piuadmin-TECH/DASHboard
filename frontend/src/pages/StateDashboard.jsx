import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { reportUrl } from '../api.js'
import { Trajectory } from '../components/charts.jsx'
import { Head, Message } from '../components/ui.jsx'
import { useApp, useConfig, useLoad } from '../context.js'
import { average, CORE, METRICS, periodLabel, signed, TOTAL } from '../logic.js'

/** The page of the GM and Super Admin. It only shows; forms are approved on the Forms page. */
export default function StateDashboard() {
  const { me, period } = useApp()
  const { hi, zoneOf } = useConfig()
  const { data: summary, error } = useLoad(`/summary?period=${period}`)
  const { data: trend, error: trendError } = useLoad(`/trend?period=${period}`)
  const [params, setParams] = useSearchParams() // in the address, so Back from a report returns to the same district
  if (!summary || !trend) return <Message error={error || trendError} />

  const all = Object.values(me.zones).flat()
  const district = all.includes(params.get('district')) ? params.get('district') : ''
  const zone = district ? zoneOf(district) : me.zones[params.get('division')] ? params.get('division') : ''
  const pick = (next) => setParams(next, { replace: true, preventScrollReset: true })
  const pickDistrict = (d) => pick(d ? { district: d } : zone ? { division: zone } : {})

  const chosen = district ? [district] : zone ? me.zones[zone] : []
  const rows = trend.filter((r) => !chosen.length || chosen.includes(r.district))
  const periods = [...new Set([...trend.map((r) => r.period), period])].sort()
  const score = (list, p, metrics) =>
    average(list.filter((r) => r.period === p).flatMap((r) => metrics.map((m) => r.scores[m.topic])).filter((v) => v != null))
  const now = score(rows, period, CORE), before = periods.length > 1 ? score(rows, periods.at(-2), CORE) : null
  const report = summary.districts[district]
  const text = district ? report?.text : zone ? summary.zones[zone] : summary.all
  const words = text?.map((t, i) => (i % 2 ? <b key={i}>{t}</b> : t))

  return <>
    <Head title="State dashboard" note={periodLabel(period)}>
      <label className="f">Division<select value={zone} onChange={(e) => pick(e.target.value ? { division: e.target.value } : {})}>
        <option value="">All</option>{Object.keys(me.zones).map((z) => <option key={z} value={z}>{hi(z)}</option>)}</select></label>
      <label className="f">District<select value={district} onChange={(e) => pickDistrict(e.target.value)}>
        <option value="">All</option>{(zone ? me.zones[zone] : all).map((d) => <option key={d} value={d}>{hi(d)}</option>)}</select></label>
      <DownloadReport key={`${period}${zone}${district}`} sent={Object.keys(summary.districts)} acs={summary.acs} zone={zone} district={district} />
    </Head>
    <div className="wrap state">
      <div aria-live="polite">
        <div className="ttl"><h2>{district ? hi(district) : zone ? `${hi(zone)} संभाग` : 'पूरा राज्य'}</h2>
          {district && <span className={`pill ${!report ? '' : report.stage === 'approved' ? 'g' : 'y'}`}>
            {!report ? 'No report' : report.stage === 'approved' ? 'Approved' : 'Under review'}</span>}</div>
        {now != null && <p className="mut avg">Average <b>{signed(now, 1)}</b>{before != null && ` · ${periodLabel(periods.at(-2))}: ${signed(before, 1)}`}</p>}
        {!text ? <p className="para mut">इस महीने की रिपोर्ट अभी उपलब्ध नहीं है।</p>
          : district && report.forms.length === 1 && report.forms[0] === district ? <Link className="para" to={`/forms/${encodeURIComponent(district)}`}>{words}<span>Open full report →</span></Link>
          : district ? <><p className="para">{words}</p><div className="acts">{report.forms.map((f) =>
            <Link className="link" key={f} to={`/forms/${encodeURIComponent(f)}`}>{hi(f)}: open full report →</Link>)}</div></>
            : <p className="para">{words}</p>}
      </div>
      <section className="around">
        <h2>Trajectory by issue</h2>
        <small>Score each month, −2 (bottom) to +2 (top). The darker line is 0.</small>
        <div className="paths">{METRICS.map((m) => <Trajectory key={m.name} name={m.name} periods={periods} digits={district && rows.every((r) => Number.isInteger(r.scores[m.topic] ?? 0)) ? 0 : 1}
          points={periods.map((p) => score(rows, p, [m]))} />)}</div>
      </section>
    </div>
  </>
}

const LEVELS = [['ac', 'AC-wise', 'One constituency: only the topics where it is named'], ['district', 'District-wise', `All ${TOTAL} topics of one district`],
  ['division', 'Division-wise', 'All districts of one division'], ['state', 'State-wide', 'All districts']]

/** The button and its panel. It offers only places that have a report this month. */
function DownloadReport({ sent, acs, zone, district }) {
  const { me, period } = useApp()
  const { hi, acsOf } = useConfig()
  const places = Object.groupBy(acsOf(acs), (a) => a.district) // the constituencies of the reports that were sent
  const [open, setOpen] = useState(false)
  const has = sent.includes(district)
  const [level, setLevel] = useState(has ? 'district' : zone && !district ? 'division' : 'state')
  const [names, setNames] = useState({})
  const box = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    const close = (e) => { if (e.key === 'Escape' || (e.type === 'pointerdown' && !box.current.contains(e.target))) setOpen(false) }
    document.addEventListener('pointerdown', close)
    document.addEventListener('keydown', close)
    return () => { document.removeEventListener('pointerdown', close); document.removeEventListener('keydown', close) }
  }, [open])

  const districts = Object.values(me.zones).flat().filter((d) => sent.includes(d))
  const divisions = Object.keys(me.zones).filter((z) => me.zones[z].some((d) => sent.includes(d)))
  const first = has ? district : districts.find((d) => me.zones[zone]?.includes(d)) || districts[0]
  const start = { ac: String((places[first] || Object.values(places)[0])?.[0].no ?? ''), district: first, division: divisions.includes(zone) ? zone : divisions[0], state: '' }
  const name = names[level] ?? start[level]
  const set = (e) => setNames({ ...names, [level]: e.target.value })
  return <div className="get" ref={box}>
    <button type="button" className="btn" aria-expanded={open} onClick={() => setOpen(!open)}>Download report</button>
    {open && <div className="panel" role="dialog" aria-label="Download report">
      {!sent.length ? <p>No report has been sent this month.</p> : <>
        {LEVELS.map(([k, label, note]) => <label key={k}><input type="radio" name="level" checked={level === k} onChange={() => setLevel(k)} />
          <span>{label}<small>{note}</small></span></label>)}
        {level === 'ac' && <label className="f">Constituency<select value={name} onChange={set}>{Object.entries(places).map(([d, list]) =>
          <optgroup key={d} label={hi(d)}>{list.map((a) => <option key={a.no} value={a.no}>{a.no} {a.hindi}</option>)}</optgroup>)}</select></label>}
        {level === 'district' && <label className="f">District<select value={name} onChange={set}>{districts.map((d) => <option key={d} value={d}>{hi(d)}</option>)}</select></label>}
        {level === 'division' && <label className="f">Division<select value={name} onChange={set}>{divisions.map((z) => <option key={z} value={z}>{hi(z)}</option>)}</select></label>}
        <div className="row"><a className="btn p" href={reportUrl('docx', period, level, name)} download>Word</a>
          <a className="btn p" href={reportUrl('xlsx', period, level, name)} download>Excel</a></div>
        <small>Reports not yet approved are marked as under review.</small>
      </>}
    </div>}
  </div>
}
