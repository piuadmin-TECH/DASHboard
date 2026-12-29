import { useCallback, useEffect, useRef, useState } from 'react'
import { api, formPath } from './api.js'
import { isDone, TOTAL } from './logic.js'
import { dropUnsaved, keepUnsaved, readUnsaved } from './unsaved.js'

const RETRY = 5000
// What a person can change on each topic. A remark and a mark (the decision) are kept under the person's role.
const KINDS = ['answers', 'remarks', 'marks']
const each = (make) => Object.fromEntries(KINDS.map((kind) => [kind, make(kind)]))
const nothing = () => each(() => ({}))
const isEmpty = (w) => KINDS.every((kind) => !Object.keys(w[kind]).length)
const join = (a, b) => each((kind) => ({ ...a[kind], ...b[kind] }))
/** Puts this person's own remarks or marks on top of those from the server. */
const lay = (all, mine, tag) => Object.entries(mine).reduce((out, [i, v]) => ({ ...out, [i]: { ...out[i], [tag]: v } }), all)
// The fields a person fills in. The server adds others, such as who edited the answer.
const typed = (a) => JSON.stringify([[...(a?.acs || [])].sort((x, y) => x - y), a?.score ?? null, a?.change || '', a?.title || '', a?.details || '', !!a?.none])
// No answer from the server, or a server that is restarting: the same save can work a little later.
const isPassing = (e) => !e.status || e.status >= 500 || e.status === 429

/**
 * One district form with autosave. Changes show at once and are sent half a second later,
 * one save at a time. The version number stops two people overwriting each other.
 * Changes that cannot be sent are kept in the browser and sent again until the server has them.
 */
export function useForm(district, period, me) {
  const [form, setForm] = useState(null)
  const [status, setStatus] = useState('Saved')
  const [error, setError] = useState('')
  // waiting: not sent yet. sending: on its way. before: the server's copy of what was changed.
  const box = useRef({ version: 0, waiting: nothing(), sending: nothing(), before: nothing(), server: null, written: '', open: true, timer: 0, queue: Promise.resolve() }).current

  const keep = useCallback(() => {
    // After the page is left, the same form may be open again with newer typing: do not touch that.
    if (!box.open && JSON.stringify(readUnsaved(me.id, district, period)) !== box.written) return true
    const left = join(box.sending, box.waiting)
    if (isEmpty(left)) { box.before = nothing(); dropUnsaved(me.id, district, period); return true }
    const value = { ...left, before: box.before, topics: TOTAL }
    box.written = JSON.stringify(value)
    return keepUnsaved(me.id, district, period, value)
  }, [district, period, me.id, box])

  /** Gets the server's copy and puts any unsaved typing back on top of it. */
  const load = useCallback(async () => {
    setError('')
    const f = await api(formPath(district, period))
    const kept = isEmpty(box.waiting) ? readUnsaved(me.id, district, period) : { ...box.waiting, before: box.before }
    box.version = f.version
    box.server = f
    box.waiting = nothing()
    box.before = nothing()
    if (!kept) { setForm(f); setStatus('Saved'); return }
    if (!f.can_edit || !f.answers) {
      setForm(f)
      setStatus('Not saved')
      setError('This form is no longer with you, so your last changes could not be saved. They are still kept on this device.')
      return
    }
    const has = (kind, i) => (kind === 'answers' ? f.answers[i] : f[kind][i]?.[me.tag] || '')
    const same = (kind, a, b) => (kind === 'answers' ? typed(a) === typed(b) : (a || '') === (b || ''))
    const old = { answers: kept.answers, remarks: kept.remarks, marks: kept.marks || {} }
    // Leave out what the server already has: a save can arrive although its reply was lost.
    const left = each((kind) => Object.fromEntries(Object.entries(old[kind]).filter(([i, v]) => !same(kind, v, has(kind, i)))))
    const clash = KINDS.some((kind) => Object.keys(left[kind]).some((i) => !same(kind, kept.before[kind]?.[i], has(kind, i))))
    if (clash && !window.confirm('This form was changed somewhere else after you typed your last changes. Press OK to put your typing back, or Cancel to keep the newer copy.')) {
      setForm(f)
      setStatus('Saved')
      keep()
      return
    }
    box.waiting = left
    box.before = each((kind) => Object.fromEntries(Object.keys(left[kind]).map((i) => [i, has(kind, i)])))
    setForm({
      ...f,
      answers: f.answers.map((a, i) => (left.answers[i] ? { ...a, ...left.answers[i] } : a)),
      remarks: lay(f.remarks, left.remarks, me.tag),
      marks: lay(f.marks, left.marks, me.tag),
    })
    keep()
    setStatus(isEmpty(box.waiting) ? 'Saved' : 'Saving…')
  }, [district, period, me.id, me.tag, box, keep])

  const flush = useCallback(() => {
    clearTimeout(box.timer)
    const later = () => {
      clearTimeout(box.timer)
      if (box.open) box.timer = setTimeout(flush, RETRY)
    }
    const send = async (again) => {
      if (isEmpty(box.waiting)) return true
      const body = box.waiting
      box.waiting = nothing()
      box.sending = body
      setStatus('Saving…')
      try {
        const saved = await api(formPath(district, period), { method: 'PATCH', body: { version: box.version, topics: TOTAL, ...body }, timeout: 45000 })
        box.version = saved.version
        box.server = saved
        box.sending = nothing()
        // What was typed meanwhile now starts from the copy just saved.
        Object.keys(box.waiting.answers).forEach((i) => { box.before.answers[i] = saved.answers[i] })
        for (const kind of ['remarks', 'marks']) Object.keys(box.waiting[kind]).forEach((i) => { box.before[kind][i] = saved[kind][i]?.[me.tag] || '' })
        keep()
        // Only the marks of who changed what come back; the text on screen may already be newer.
        setForm((f) => ({ ...f, answers: f.answers.map((a, i) => ({ ...a, original: saved.answers[i].original, edited_by: saved.answers[i].edited_by })), marks: lay(saved.marks, box.waiting.marks, me.tag) }))
        setStatus(isEmpty(box.waiting) ? 'Saved' : 'Saving…')
        setError('')
        return true
      } catch (e) {
        // Keep the unsaved changes so the next try sends them again.
        box.waiting = join(body, box.waiting)
        box.sending = nothing()
        setStatus('Not saved')
        if (e.status === 409 && box.open) {
          // The server has a newer copy: get it, put the typing back on it and save again.
          try {
            await load()
            if (isEmpty(box.waiting)) return true
            if (again) return await send(false)
            e = { status: 0 }
          } catch (x) { e = x }
        }
        if (isPassing(e)) {
          setError(readUnsaved(me.id, district, period)
            ? 'No connection. Your typing is kept on this device and will be saved by itself when the connection returns.'
            : 'No connection. Keep this page open: your typing will be saved by itself when the connection returns.')
          later()
        } else setError(e.message)
        return false
      }
    }
    box.queue = box.queue.then(() => send(true))
    return box.queue
  }, [district, period, me.id, me.tag, box, keep, load])

  const change = (kind, index, next) => {
    if (!(index in box.waiting[kind]) && !(index in box.sending[kind])) {
      box.before[kind][index] = kind === 'answers' ? box.server.answers[index] : box.server[kind][index]?.[me.tag] || ''
    }
    box.waiting[kind][index] = next
    keep()
    setStatus('Saving…')
    clearTimeout(box.timer)
    box.timer = setTimeout(flush, 500)
  }
  const setAnswer = (i, part) => {
    const next = { ...form.answers[i], ...part }
    setForm({ ...form, answers: form.answers.map((a, k) => (k === i ? next : a)) })
    change('answers', i, next)
  }
  const setRemark = (i, role, text) => {
    setForm({ ...form, remarks: { ...form.remarks, [i]: { ...form.remarks[i], [role]: text } } })
    change('remarks', i, text)
  }
  const setMark = (i, role, mark) => {
    setForm({ ...form, marks: lay(form.marks, { [i]: mark }, role) })
    change('marks', i, mark)
  }
  /** Approves every finished topic that has no decision yet. */
  const approveRest = () => {
    const rest = form.answers.map((a, i) => i).filter((i) => isDone(form.answers[i]) && !form.marks[i]?.[me.tag] && !form.locked.includes(i))
    setForm({ ...form, marks: lay(form.marks, Object.fromEntries(rest.map((i) => [i, 'ok'])), me.tag) })
    rest.forEach((i) => change('marks', i, 'ok'))
  }
  /** Moves the form on. Returns the new form, or null if the server refused. */
  const act = async (action, note = '') => {
    if (!(await flush())) return null
    try {
      const f = await api(formPath(district, period, '/action'), { method: 'POST', body: { version: box.version, action, note } })
      box.version = f.version
      box.server = f
      setForm(f)
      return f
    } catch (e) {
      setError(e.message)
      return null
    }
  }

  useEffect(() => {
    box.open = true
    load().then(flush, (e) => setError(e.message))
    const warn = (e) => { if (!isEmpty(join(box.sending, box.waiting))) e.preventDefault() }
    const back = () => { if (!document.hidden && !isEmpty(box.waiting)) flush() }
    window.addEventListener('beforeunload', warn)
    window.addEventListener('online', back)
    document.addEventListener('visibilitychange', back)
    return () => {
      window.removeEventListener('beforeunload', warn)
      window.removeEventListener('online', back)
      document.removeEventListener('visibilitychange', back)
      box.open = false
      flush()
    }
  }, [load, flush, box])

  return { form, status, error, setAnswer, setRemark, setMark, approveRest, act, retry: flush }
}
