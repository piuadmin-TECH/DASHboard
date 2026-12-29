import { Track } from '../components/FormPanel.jsx'
import { Downloads, Head, Score, Stage, Table } from '../components/ui.jsx'
import { useApp, useConfig } from '../context.js'
import { decided, periodLabel, TOTAL } from '../logic.js'

/** The short view of a sent form: topic, score and heading. Reading it in full and acting on it happen on the detailed form. */
export default function ReviewForm({ editor, onOpen }) {
  const { me, period } = useApp()
  const { hi } = useConfig()
  const { form, status, error } = editor
  const { district } = form
  const { ok, back } = decided(form, me.tag)

  return <>
    <Head title={`${hi(district)} district form`} note={periodLabel(period)}>
      <Stage stage={form.stage} />{form.can_edit && <small role="status">{status}</small>}
      <div className="row"><Downloads districts={[district]} period={period} />
        <button className="btn p" onClick={() => onOpen()}>Open detailed form</button></div>
    </Head>
    <div className="wrap"><div className="side">
      <Table heads={['विषय', 'स्थिति', 'शीर्षक']} rows={form.answers.map((a, i) => ({ key: i, cells: [
        <button className="link topic" onClick={() => onOpen(i)}>{i + 1}. {me.topics[i]}</button>,
        <Score value={a.none ? null : a.score} />,
        a.none ? 'बताने योग्य कुछ नहीं' : a.title || <span className="mut">अभी नहीं भरा</span>] }))} />
      <div className="stackd">
        <div className="c"><h2>Detailed form</h2>
          <p style={{ marginTop: 10 }}>{form.can_mark ? 'Read each description, write remarks, and approve or return the points there.' : 'Read each description and the remarks there.'}</p>
          {form.can_mark && <p style={{ marginTop: 10 }}><b>{ok} of {TOTAL} points approved</b>{back > 0 && `, ${back} to return`}</p>}
          {error && <p className="err" role="alert">{error}</p>}
          <button className="btn p full" onClick={() => onOpen()}>Open detailed form</button></div>
        <Track form={form} />
      </div>
    </div></div>
  </>
}
