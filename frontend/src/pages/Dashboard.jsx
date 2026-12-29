import { useState } from 'react'
import { Link } from 'react-router-dom'
import Board from '../components/Board.jsx'
import { TopicBars, Trend } from '../components/charts.jsx'
import { Average, Downloads, Head, Message } from '../components/ui.jsx'
import { useApp, useConfig, useLoad } from '../context.js'
import { analyse, CORE, METRICS, signed, periodLabel } from '../logic.js'

const bold = (text) => text.map((t, i) => (i % 2 ? <b key={i}>{t}</b> : t)) // every second piece is bold

/** The ZIC's page. The GM and Super Admin have StateDashboard.jsx. */
export default function Dashboard() {
  const { period } = useApp()
  const { hi } = useConfig()
  const { data: forms, error, reload } = useLoad(`/forms?period=${period}`)
  const { data: summary, error: summaryError } = useLoad(`/summary?period=${period}`)
  const { data: trend } = useLoad(`/trend?period=${period}`)
  const [topic, setTopic] = useState('')
  if (!forms || !summary) return <Message error={error || summaryError} />
  if (!forms.length) return <Message>No district is assigned to your ID yet. Ask the Super Admin to add one.</Message>

  const facts = analyse(forms)
  const metrics = topic ? METRICS.filter((m) => m.name === topic) : CORE

  return <>
    <Head title="Zone dashboard" note={periodLabel(period)}>
      <div className="row"><Downloads period={period} districts={forms.filter((f) => f.answers).map((f) => f.district)} /></div></Head>
    <div className="wrap">
      <section>
        <div className="sec"><h2>Forms this month</h2>
          <small>A form moves to the right at each approval. Your column is highlighted.</small></div>
        <Board forms={forms} reload={reload} />
      </section>

      <section className="around">
        <div className="sec"><h2>Summary of reports</h2></div>
        <p className="mut avg">{facts.average != null && <>Average <b>{signed(facts.average, 1)}</b> · </>}{facts.sent.length} of {forms.length} forms reported</p>
        <p className="para">{bold(summary.all)}</p>
        <div className="places">{forms.map(({ district }) => {
          const report = summary.districts[district]
          return <Link key={district} to={`/forms/${encodeURIComponent(district)}`}>
            <h3>{hi(district)}</h3><Average value={report?.average} />
            <p>{report ? bold(report.short) : <span className="mut">इस महीने की रिपोर्ट अभी उपलब्ध नहीं है।</span>}</p><span className="mut" aria-hidden="true">→</span></Link>
        })}</div>
        {facts.sent.length > 0 && <div className="two">
          <div><h2>Average situation by topic</h2><small>Scale −2 to +2. Select a topic to show only that topic by month.</small>
            <TopicBars topics={facts.topics} only={topic} onPick={(t) => setTopic(t === topic ? '' : t)} /></div>
          <div><h2>Average situation, up to 8 months</h2><small>{topic || 'All topics except the four party topics'}</small>
            {trend && <Trend metrics={metrics} rows={trend} />}</div>
        </div>}
      </section>
    </div>
  </>
}
