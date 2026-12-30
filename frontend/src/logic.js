// Pure functions: progress, number formats and the dashboard's written analysis.
// Short Hindi names for charts and the analysis, in the order of TOPICS in backend/rules.py.
export const METRICS = [
  'कानून-व्यवस्था', 'भाजपा', 'कांग्रेस', 'आरएलपी', 'तीसरा मोर्चा', 'प्रशासनिक सेवाएँ', 'सामाजिक सौहार्द',
  'युवा एवं रोजगार', 'किसान एवं सिंचाई', 'जनजातीय मुद्दे', 'अनुसूचित जनजाति के मुद्दे', 'महिला सुरक्षा एवं कल्याण', 'ओबीसी: गुर्जर एवं जाट',
  'सामान्य वर्ग', 'जल संबंधी मुद्दे', 'विधायक की सक्रियता', 'राजनीतिक घटनाक्रम', 'भ्रष्टाचार', 'पर्यावरण', 'अन्य',
].map((name, topic) => ({ name, topic, party: topic >= 1 && topic <= 4 }))
// The party topics are never mixed into an average with the others.
export const CORE = METRICS.filter((m) => !m.party)
/** A district, zone or form in Hindi. The forms of a district shared by several AICs are "Kota 1" and "Kota 2". */
export const wholeOf = (hindi, name) => (hindi[name] ? name : name.replace(/ \d+$/, ''))
export const hindiName = (hindi, name) => {
  const whole = wholeOf(hindi, name)
  return whole === name ? hindi[name] || name : `${hindi[whole] || whole} (भाग ${name.slice(whole.length + 1)})`
}

export const TOTAL = METRICS.length

export const isDone = (a) =>
  a.none || (a.acs.length > 0 && a.score != null && a.title.trim() !== '' && a.details.trim() !== '')
/** How many topics this person has approved, wants to return, and still has to decide. */
export function decided(form, tag) {
  const mine = Object.values(form.marks).map((m) => m[tag])
  const ok = mine.filter((m) => m === 'ok').length, back = mine.filter((m) => m === 'back').length
  return { ok, back, left: TOTAL - ok - back }
}
export const value = (a) => (a.none ? null : a.score)

export const average = (list) => (list.length ? list.reduce((x, y) => x + y, 0) / list.length : null)

export function signed(x, digits = 0) {
  const r = Number(x.toFixed(digits))
  return (r > 0 ? '+' : r < 0 ? '−' : '') + Math.abs(r).toFixed(digits)
}
export const colour = (s) =>
  s <= -1.5 ? '#dc3c3d' : s <= -0.5 ? '#f2aaa6' : s < 0.5 ? '#e2e4e8' : s < 1.5 ? '#9dc8f7' : '#2370cd'

export const names = (list, n = 3) =>
  list.length > n ? `${list.slice(0, n).join(', ')} और ${list.length - n} अन्य`
    : list.length > 1 ? `${list.slice(0, -1).join(', ')} और ${list.at(-1)}` : list[0] || ''
export const count = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`

// A period is a month, 2026-12. Forms from the older weekly version have the Monday's date, 2026-12-21.
const show = (iso, options) => new Date(iso).toLocaleDateString('hi-IN', { timeZone: 'UTC', ...options })
const isMonth = (period) => period.length === 7
export const periodLabel = (p) =>
  isMonth(p) ? show(p, { month: 'long', year: 'numeric' }) : `${show(p, { day: 'numeric', month: 'short', year: 'numeric' })} से शुरू सप्ताह`
export const periodShort = (p) => (isMonth(p) ? show(p, { month: 'short', year: 'numeric' }) : periodLabel(p))
export const periodTick = (p) => show(p, isMonth(p) ? { month: 'short' } : { day: 'numeric', month: 'short' })
export const dateTime = (iso) => new Date(iso).toLocaleString('hi-IN',
  { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' })

/** How long ago something happened, in whole hours or days. */
export function since(iso, now = Date.now()) {
  const hours = Math.floor((now - new Date(iso)) / 3600000)
  return hours < 1 ? 'less than 1 hour' : hours < 24 ? count(hours, 'hour') : count(Math.floor(hours / 24), 'day')
}

/** Forms that count in the analysis: sent, and not rejected. */
export const reported = (forms) => forms.filter((f) => f.sent && f.answers && f.stage !== 'rejected')

/** One value for each district. A district shared by several AICs has several forms and gets the average of them. */
const perDistrict = (list) => Object.values(Object.groupBy(list, (x) => x.whole)).map((group) => average(group.map((x) => x.score)))
const topicScores = (forms, topic) =>
  forms.map((f) => ({ whole: f.whole, district: f.district, answer: f.answers[topic], score: value(f.answers[topic]) })).filter((x) => x.score != null)

export const districtAverage = (forms, metrics = CORE) =>
  average(metrics.flatMap((m) => perDistrict(topicScores(forms, m.topic))))

/** The facts behind the summary, the key numbers and the major issues. */
export function analyse(forms) {
  const sent = reported(forms)
  const topics = METRICS.map((metric) => {
    const all = topicScores(sent, metric.topic)
    const bad = all.filter((x) => x.score < 0)
      .sort((a, b) => a.score - b.score || b.answer.acs.length - a.answer.acs.length)
    return {
      metric, all, bad,
      average: average(perDistrict(all)),
      acs: bad.reduce((n, x) => n + x.answer.acs.length, 0),
    }
  })
  const issues = topics.filter((t) => t.bad.length)
    .sort((a, b) => b.bad.length - a.bad.length || a.average - b.average || b.acs - a.acs)
  const best = Math.max(...topics.map((t) => t.average ?? -9))
  const worst = topics.flatMap((t) => t.bad.filter((x) => x.score === -2))
  return {
    sent,
    silent: forms.filter((f) => !sent.includes(f)).map((f) => f.district),
    topics, issues,
    best, bestTopics: best > 0 ? topics.filter((t) => t.average != null && Math.abs(t.average - best) < 0.01) : [],
    weakest: sent.map((f) => ({ district: f.district, average: districtAverage([f]) }))
      .filter((x) => x.average != null).sort((a, b) => a.average - b.average)[0],
    average: districtAverage(sent),
    worstScores: worst.length,
    worstAcs: new Set(worst.flatMap((x) => x.answer.acs)).size,
  }
}

/** Where a form is and when each level finished with it, from its history. */
export function track(form) {
  let t = {}
  for (const h of form.history) {
    if (h.action === 'submit') t = { aic: h }
    else if (h.action === 'take') t = t.aic ? { ...t, zic: h } : { aic: h }
    else if (h.action === 'accept') t = { aic: t.aic, zic: h }
    else if (h.action === 'return_zic') t = { aic: t.aic }
    else if (h.action === 'return_aic' || h.action === 'remove' || h.action === 'restore') t = {}
    else if (h.action === 'approve' || h.action === 'reject') t = { ...t, gm: h }
    else if (h.action === 'reopen') t = { aic: t.aic, zic: t.zic }
  }
  return { ...t, last: form.history.at(-1) }
}

/** What someone did with a form. Goes right after their ID. */
export const DID = {
  submit: 'ने ZIC को जमा किया', take: 'ने अपने पास लिया', accept: 'ने स्वीकृत करके GM को भेजा', approve: 'ने स्वीकृत किया',
  reject: 'ने अस्वीकृत किया', return_aic: 'ने AIC को वापस भेजा', return_zic: 'ने ZIC को वापस भेजा', reopen: 'ने दोबारा खोला',
  remove: 'ने हटाया', restore: 'ने बहाल किया',
}
