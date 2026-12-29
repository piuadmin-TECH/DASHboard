import { useParams, useSearchParams } from 'react-router-dom'
import { canTake, Head, Message, Stage } from '../components/ui.jsx'
import { useApp, useConfig } from '../context.js'
import { periodLabel, TOTAL } from '../logic.js'
import { useForm } from '../useForm.js'
import FillForm from './FillForm.jsx'
import ReviewForm from './ReviewForm.jsx'

export default function FormPage() {
  const { district } = useParams()
  const { period } = useApp()
  return <Loaded key={district + period} district={district} period={period} />
}

/**
 * An AIC who has the form fills it in. Everyone else starts with the short view and goes on to the detailed form,
 * at one topic with ?topic=3, or ready to edit with ?edit=1.
 */
function Loaded({ district, period }) {
  const { me } = useApp()
  const [params, setParams] = useSearchParams()
  const editor = useForm(district, period, me)
  const { form, error } = editor
  const show = (to) => { setParams(to); window.scrollTo(0, 0) }
  const edit = params.get('edit') === '1', topic = Number(params.get('topic'))
  if (!form) return <Message error={error} />
  if (!form.answers) return <NotSent editor={editor} onTaken={() => show({ edit: 1 })} />
  if (form.can_edit && me.role === 'AIC') return <FillForm editor={editor} />
  if (edit || topic) return <FillForm key={params.toString()} editor={editor} edit={edit} start={topic >= 1 && topic <= TOTAL ? topic - 1 : 0}
    onReview={() => show({})} onTaken={() => show({ edit: 1 })} />
  return <ReviewForm editor={editor} onOpen={(i) => show({ topic: (i ?? (form.can_edit && form.locked.length ? form.fix[0] : 0)) + 1 })} />
}

export function TakeButton({ editor, onTaken }) {
  const { toast } = useApp()
  const { hi } = useConfig()
  const { form, act } = editor
  const holder = form.stage.endsWith('zic') ? 'ZIC' : 'AIC'
  const take = async () => {
    if (!window.confirm(`The ${hi(form.district)} form is with the ${holder}. If you take it over, the ${holder} can no longer change it. Continue?`)) return
    if (await act('take')) { toast('The form is now with you.'); onTaken?.() }
  }
  return canTake(form) && <button className="btn p" onClick={take}>Take over and fill it in</button>
}

function NotSent({ editor, onTaken }) {
  const { me, period, toast } = useApp()
  const { hi } = useConfig()
  const { form, error, act } = editor
  const last = form.history.at(-1)
  const removed = form.stage === 'removed'
  return <>
    <Head title={`${hi(form.district)} district form`} note={periodLabel(period)}><Stage stage={form.stage} /></Head>
    <div className="wrap"><div className="c take">
      {removed ? <>
        <h2>This form was removed</h2>
        <p>By {last.user_id}{last.note && `: “${last.note}”`}. Everything written in it is kept. Restoring gives it back to the AIC.</p>
      </> : <>
        <h2>The AIC has not submitted this form yet</h2>
        <p>You can wait, or fill it in yourself as {me.tag}. Whatever the AIC has filled in so far stays.</p>
      </>}
      {error && <p className="err" role="alert">{error}</p>}
      <div>{removed ? <button className="btn p" onClick={async () => { if (await act('restore')) toast('The form is back with the AIC.') }}>Restore form</button>
        : <TakeButton editor={editor} onTaken={onTaken} />}</div>
    </div></div>
  </>
}
