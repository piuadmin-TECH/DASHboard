import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Downloads, Head, Message, Stage, Table, When } from '../components/ui.jsx'
import { useApp, useConfig, useLoad } from '../context.js'
import { count, periodShort, track } from '../logic.js'

const lastSubmit = (f) => f.history.findLast((h) => ['submit', 'take'].includes(h.action))

/** Every form submitted before, in all months, newest first. */
export default function Submissions() {
  const { me, setPeriod } = useApp()
  const { hi, wholeOf } = useConfig()
  const { data, error } = useLoad('/submissions')
  const [district, setDistrict] = useState('')
  const [year, setYear] = useState('')
  const go = useNavigate()
  if (!data) return <Message error={error} />
  const years = [...new Set(data.map((f) => f.period.slice(0, 4)))].sort().reverse()
  const shown = data.filter((f) => (!district || wholeOf(f.district) === district) && (!year || f.period.startsWith(year)))
  const open = (f) => { setPeriod(f.period); go(`/forms/${encodeURIComponent(f.district)}`) }
  return <>
    <Head title="Past submissions" note={`${count(shown.length, 'form')} submitted, newest first`}>
      <label className="f">District<select value={district} onChange={(e) => setDistrict(e.target.value)}>
        <option value="">All</option>{[...new Set(me.districts.map(wholeOf))].map((d) => <option key={d} value={d}>{hi(d)}</option>)}</select></label>
      <label className="f">Year<select value={year} onChange={(e) => setYear(e.target.value)}>
        <option value="">All</option>{years.map((y) => <option key={y}>{y}</option>)}</select></label>
    </Head>
    <div className="wrap">
      <Table empty="No form has been submitted yet." heads={['Month', 'District', 'Submitted', 'ZIC approved', 'GM decided', 'Result', 'Remark', '']}
        rows={shown.map((f) => {
          const t = track(f)
          return { key: f.district + f.period, cells: [
            <b style={{ whiteSpace: 'nowrap' }}>{periodShort(f.period)}</b>, hi(f.district), <When entry={lastSubmit(f)} />, <When entry={t.zic} />, <When entry={t.gm} />,
            <Stage stage={f.stage} />, t.last.note,
            <div className="acts"><button className="link" onClick={() => open(f)}>Open</button>{!!f.sent && <Downloads small districts={[f.district]} period={f.period} />}</div>,
          ] }
        })} />
    </div>
  </>
}
