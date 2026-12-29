import { useState } from 'react'
import Board from '../components/Board.jsx'
import { Downloads, FormTable, Head, Message } from '../components/ui.jsx'
import { useApp, useConfig, useLoad } from '../context.js'
import { periodLabel } from '../logic.js'

export default function Forms() {
  const { me, period } = useApp()
  const { hi, zoneOf } = useConfig()
  const { data: forms, error, reload } = useLoad(`/forms?period=${period}`)
  const [stage, setStage] = useState('')
  const [zone, setZone] = useState('')
  if (!forms) return <Message error={error} />
  const state = ['GM', 'Super Admin'].includes(me.role) // they approve from the board here; their dashboard is read only
  const pool = forms.filter((f) => !zone || zoneOf(f.district) === zone)
  const shown = pool.filter((f) => !stage || f.stage === stage)
  const byStage = <label className="f">Stage<select value={stage} onChange={(e) => setStage(e.target.value)}>
    <option value="">All</option>{Object.entries(me.stages).map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
  return <>
    <Head title={me.role === 'AIC' ? 'My forms' : 'Forms'} note={periodLabel(period)}>
      {state && <label className="f">Zone<select value={zone} onChange={(e) => setZone(e.target.value)}>
        <option value="">All</option>{Object.keys(me.zones).map((z) => <option key={z} value={z}>{hi(z)}</option>)}</select></label>}
      {!state && byStage}
      <div className="row"><Downloads period={period} districts={shown.filter((f) => f.answers).map((f) => f.district)} /></div>
    </Head>
    <div className="wrap">
      {state && <section>
        <div className="sec"><h2>Forms this month</h2>
          <small>A form moves to the right at each approval.{me.role === 'GM' && ' Your column is highlighted.'}</small></div>
        <Board forms={pool} reload={reload} />
      </section>}
      <section>
        {state && <div className="sec"><h2>All forms</h2>{byStage}</div>}
        <FormTable forms={shown} reload={reload} empty="No form matches." />
      </section>
    </div>
  </>
}
