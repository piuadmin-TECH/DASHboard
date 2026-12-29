import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AcNames, Choice, Downloads, Head, Score, SCORES, Stage, withAic } from '../components/ui.jsx'
import { Decision, Marks } from '../components/Decision.jsx'
import { FormPanel, Track } from '../components/FormPanel.jsx'
import { useApp, useConfig } from '../context.js'
import { isDone, TOTAL, periodLabel } from '../logic.js'

const EMPTY = { acs: [], score: null, change: '', title: '', details: '', none: false }

/**
 * The detailed form, in Hindi: every topic with its description. An AIC fills it in and submits it here.
 * The others (onReview is set) read it here, write remarks, decide on each topic, and approve or return the form.
 */
export default function FillForm({ editor, start, edit, onReview, onTaken }) {
  const { me, period, toast } = useApp()
  const { acsOf, hi, wholeOf, zoneOf } = useConfig()
  const { form, status, error, setAnswer, setRemark, act, retry } = editor
  const { district } = form
  const go = useNavigate()
  const [busy, setBusy] = useState(false)
  const aic = !onReview // the AIC who has the form
  const [wants, setEditing] = useState(aic || edit || withAic(form))
  const editing = wants && form.can_edit
  const remarks = (k) => Object.entries(form.remarks[k] || {}).filter(([who, t]) => t && (who !== me.tag || !form.can_edit))
  const [i, setTopic] = useState(() => {
    if (start != null) return start
    if (form.locked.length) return form.fix[0]
    const remarked = form.answers.findIndex((_, k) => remarks(k).length)
    return remarked >= 0 ? remarked : Math.max(0, form.answers.findIndex((a) => !isDone(a)))
  })
  const a = form.answers[i], acs = acsOf(form.acs), set = (part) => setAnswer(i, part)
  const last = form.history.at(-1), closed = form.locked.includes(i)
  const finish = async (action, text) => {
    setBusy(true)
    const done = await act(action)
    setBusy(false)
    if (done) { toast(`${hi(district)}: ${text}`); go('/') }
  }
  const submit = () => {
    const missing = form.answers.findIndex((x) => !isDone(x))
    if (missing >= 0) setTopic(missing) // the server sends the full list of what is missing
    finish('submit', `submitted to ${form.zic || 'the ZIC'}.`)
  }
  // An AIC starts the topic again. For the others the AIC's answer stays beside it, so it can be brought back.
  const removeAnswer = () => window.confirm('Remove the answer to this topic?') && set(aic ? EMPTY : { none: true })

  const nav = <>
    <button className="btn" disabled={i === 0} onClick={() => setTopic(i - 1)}>Previous</button>
    <button className="btn p" disabled={i === TOTAL - 1} onClick={() => setTopic(i + 1)}>Next topic</button>
  </>

  return <>
    <Head title={`${hi(district)} district form`} note={periodLabel(period)}>
      <Stage stage={form.stage} /><b>{form.answers.filter(isDone).length} of {TOTAL} done</b>{form.can_edit && <small role="status">{status}</small>}
      {onReview && <div className="row"><Downloads districts={[district]} period={period} /><button className="btn" onClick={onReview}>Back to short view</button></div>}
    </Head>
    <div className="wrap">
      <div className="auto">
        <div><small>ज़िला</small>{onReview ? <b>{hi(district)}</b>
          : <select aria-label="ज़िला" value={district} onChange={(e) => go(`/forms/${encodeURIComponent(e.target.value)}`)}>
            {[...new Set([district, ...me.districts])].sort().map((d) => <option key={d} value={d}>{hi(d)}</option>)}</select>}</div>
        {[['AIC', form.aic || 'तय नहीं'], ['ज़ोन', hi(zoneOf(district))], ['ZIC', form.zic || 'तय नहीं'], ['अवधि', periodLabel(period)], ['विधानसभा क्षेत्र', wholeOf(district) === district ? acs.length : acs.map((c) => c.hindi).join(', ')]].map(([k, v]) =>
          <div key={k}><small>{k}</small><b>{v}</b></div>)}
      </div>
      {form.stage === 'returned_aic' && last?.note && <p className="note"><b>Returned by {last.role}:</b> {last.note}{form.locked.length > 0 && <><br />Only point {form.fix.map((k) => k + 1).join(', ')} can be changed. The other points are locked.</>}</p>}
      <div className={onReview ? 'side' : ''}><div className="fill">
        <div className="c tl">{me.topics.map((t, k) => {
          // A ZIC or GM sees their own decision on each topic; the others see whether it is filled in.
          const mark = form.marks[k]?.[me.tag], filled = isDone(form.answers[k]), done = form.can_mark ? mark === 'ok' : filled
          return <button key={k} className={k === i ? 'on' : ''} onClick={() => setTopic(k)}>
            <span className={`d ${done ? 'k' : ''}`}>{done ? '✓' : k + 1}</span>{t}
            {form.can_mark && mark === 'back' && <span className="pill y">To return</span>}
            {onReview && !filled && <span className="pill">Not filled</span>}
            {remarks(k).length > 0 && <span className="pill y">टिप्पणी</span>}
            {form.locked.length > 0 && form.fix.includes(k) && <span className="pill y">सुधारें</span>}</button>
        })}</div>
        <div className="c">
          <h2>{i + 1}. {me.topics[i]}</h2>
          <div className="marks"><Marks form={form} i={i} /></div>
          {remarks(i).map(([who, t]) => <p className="note" key={who} style={{ marginTop: 12 }}><b>{who}:</b> {t}</p>)}
          {editing && !closed ? <>
          <label className="row" style={{ marginTop: 12 }}>
            <input type="checkbox" checked={a.none} onChange={(e) => set({ none: e.target.checked })} style={{ width: 20, height: 20 }} />
            इस विषय पर बताने योग्य कुछ नहीं</label>
          {!a.none && <>
            <div className="l">{hi(district)} के कौन से विधानसभा क्षेत्र? <small>(एक या ज़्यादा)</small></div>
            <div className="chips">
              {acs.map((c) => {
                const on = a.acs.includes(c.no)
                return <button key={c.no} className={`chip ${on ? 'on' : ''}`} aria-pressed={on}
                  onClick={() => set({ acs: on ? a.acs.filter((n) => n !== c.no) : [...a.acs, c.no] })}>{c.no} {c.hindi}</button>
              })}
              <button className="chip" onClick={() => set({ acs: acs.map((c) => c.no) })}>सभी</button>
            </div>
            <div className="l">स्थिति <small>(−2 बहुत खराब, +2 बहुत अच्छी)</small></div>
            <Choice options={SCORES} value={a.score} onChange={(v) => set({ score: v })} />
            <label className="l" htmlFor="title" style={{ display: 'block' }}>शीर्षक <small>(ज़रूरी, छोटी सूची में यही दिखेगा)</small></label>
            <input type="text" id="title" maxLength="120" value={a.title} onChange={(e) => set({ title: e.target.value })} />
            <label className="l" htmlFor="details" style={{ display: 'block' }}>विवरण <small>(ज़रूरी)</small></label>
            <textarea id="details" rows="5" maxLength="4000" value={a.details} onChange={(e) => set({ details: e.target.value })} />
          </>}
          </> : <Answer form={form} a={a} />}
          {onReview && a.edited_by && <p className="mut" style={{ marginTop: 12 }}>{a.edited_by} ने {a.original ? 'बदला' : 'भरा'}{a.original && <>। AIC का शीर्षक: “{a.original.none ? 'बताने योग्य कुछ नहीं' : a.original.title}” <Score value={a.original.none ? null : a.original.score} /></>}</p>}
          {onReview && form.can_edit && !closed && <div className="acts" style={{ marginTop: 12 }}>
            <button className="link" onClick={() => setEditing(!editing)}>{editing ? 'Done editing' : 'Edit'}</button>
            {!a.none && <button className="link no" onClick={removeAnswer}>Remove</button>}</div>}
          {onReview && form.can_edit && !form.can_mark && <><label className="l" htmlFor="remark" style={{ display: 'block' }}>{me.tag} की टिप्पणी <small>(ज़रूरी नहीं)</small></label>
            <input type="text" id="remark" maxLength="1000" value={form.remarks[i]?.[me.tag] || ''} onChange={(e) => setRemark(i, me.tag, e.target.value)} /></>}
          {!form.can_mark && <div className="row" style={{ marginTop: 16 }}>
            {nav}
            {aic && <><button className="btn no" disabled={closed} onClick={removeAnswer}>Remove answer</button>
              <span className="sp" /><Downloads districts={[district]} period={period} /></>}
          </div>}
          {aic && error && <p className="err" role="alert">{error} {status === 'Not saved' && <button className="btn" onClick={retry}>Try now</button>}</p>}
        </div>
      </div>
      {onReview && <div className="stackd">
        {form.can_mark && <div className="c point"><h2>Decision and remark: point {i + 1}</h2>
          <Decision editor={editor} i={i} /><div className="row">{nav}</div></div>}
        <FormPanel editor={editor} onTaken={onTaken} /><Track form={form} /></div>}
      </div>
      {aic && <div className="row end">
        <button className="btn ok" disabled={busy} onClick={submit}>Approve and submit to ZIC</button>
        <button className="btn no" disabled={busy} onClick={() => window.confirm('Remove this whole form? You can restore it later.') && finish('remove', 'removed.')}>Remove form</button>
      </div>}
    </div>
  </>
}

/** One answer to read, when it is not being changed. */
function Answer({ form, a }) {
  if (a.none) return <p style={{ marginTop: 14 }}>इस विषय पर बताने योग्य कुछ नहीं</p>
  return <dl className="answer">
    <dt>विधानसभा क्षेत्र</dt><dd>{a.acs.length ? <AcNames form={form} acs={a.acs} /> : '–'}</dd>
    <dt>स्थिति</dt><dd><Score value={a.score} /></dd>
    <dt>शीर्षक</dt><dd><b>{a.title || 'अभी नहीं भरा'}</b></dd>
    <dt>विवरण</dt><dd>{a.details || 'अभी नहीं भरा'}</dd>
  </dl>
}
