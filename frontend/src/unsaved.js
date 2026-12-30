// What was typed but has not reached the server yet is also kept in this browser, so it survives a lost
// connection, a closed page or an ended session. It is removed as soon as the server has it.
import { TOTAL } from './logic.js'

const PREFIX = 'alphanode-unsaved|'
const key = (user, district, period) => PREFIX + [user, district, period].join('|')
const changed = () => window.dispatchEvent(new Event('unsaved'))

/** Returns { answers, remarks, before } or null. "before" is what the server had when the typing began. */
export function readUnsaved(user, district, period) {
  try {
    const kept = JSON.parse(localStorage.getItem(key(user, district, period)))
    if (!kept || kept.topics === TOTAL) return kept
    const move = (all) => afterNew(kept.topics === 18 ? all : afterSc(all))
    return { answers: move(kept.answers), remarks: move(kept.remarks), before: { answers: move(kept.before.answers), remarks: move(kept.before.remarks) }, topics: TOTAL }
  } catch { return null }
}

// Kept before topics 18 and 19 were added: the old 18 is now 20.
const afterNew = (all) => Object.fromEntries(Object.entries(all).map(([i, v]) => [Number(i) === 17 ? 19 : i, v]))
// Kept before topic 11 was added: the topics from the old 11 on have moved down by one.
const afterSc = (all) => Object.fromEntries(Object.entries(all).map(([i, v]) => [Number(i) >= 10 ? Number(i) + 1 : i, v]))

/** False when the browser does not let the page keep anything. */
export function keepUnsaved(user, district, period, value) {
  try { localStorage.setItem(key(user, district, period), JSON.stringify(value)) } catch { return false }
  changed()
  return true
}

export function dropUnsaved(user, district, period) {
  try { localStorage.removeItem(key(user, district, period)) } catch { /* nothing was kept */ }
  changed()
}

/** The forms of this person that still have unsaved typing in this browser. */
export function listUnsaved(user) {
  try {
    return Object.keys(localStorage).filter((k) => k.startsWith(PREFIX + user + '|'))
      .map((k) => { const [, , district, period] = k.split('|'); return { district, period } })
  } catch { return [] }
}
