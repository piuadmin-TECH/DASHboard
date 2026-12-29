import { Downloads, FormButtons, Head, Message, Stage } from '../components/ui.jsx'
import { useApp, useConfig, useLoad } from '../context.js'
import { count, dateTime, isDone, TOTAL, track, periodLabel } from '../logic.js'

export default function AicHome() {
  const { me, period } = useApp()
  const { acsOf, hi } = useConfig()
  const { data: forms, error, reload } = useLoad(`/forms?period=${period}`)
  if (!forms) return <Message error={error} />
  return <>
    <Head title={me.role === 'AIC' ? 'My districts' : 'District progress'} note={periodLabel(period)} />
    <div className="wrap">
      {!forms.length && <div className="c">No district is assigned to your ID yet. Ask the Super Admin to add one.</div>}
      <div className="tiles">
        {forms.map((f) => {
          const n = f.answers ? f.answers.filter(isDone).length : 0, last = f.history.at(-1), sent = track(f).aic
          return <div className="box" key={f.district}>
            <div className="row"><h2 style={{ flex: 1 }}>{hi(f.district)}</h2><Stage stage={f.stage} /></div>
            <p className="mut" style={{ marginTop: 4 }}>{count(f.acs.length, 'constituency', 'constituencies')}: {acsOf(f.acs).map((a) => a.hindi).join(', ')}</p>
            {f.answers && <><p style={{ margin: '16px 0 6px', fontWeight: 600 }}>{n} of {TOTAL} topics done</p>
              <div className="meter"><i style={{ width: `${(n / TOTAL) * 100}%` }} /></div></>}
            {sent && <p style={{ marginTop: 12 }}>Submitted {dateTime(sent.at)}</p>}
            {['returned_aic', 'rejected', 'removed'].includes(f.stage) && <p className="note" style={{ marginTop: 14 }}><b>{me.stages[f.stage]}</b> by {last.user_id}{last.note && `: ${last.note}`}</p>}
            <div className="row" style={{ marginTop: 12 }}>
              <FormButtons form={f} reload={reload} /><span className="sp" />{f.answers && <Downloads small districts={[f.district]} period={period} />}
            </div>
          </div>
        })}
      </div>
    </div>
  </>
}
