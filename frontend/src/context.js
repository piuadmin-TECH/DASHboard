import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api } from './api.js'
import { hindiName, wholeOf } from './logic.js'

// me (signed-in person and lists from the server), period, setPeriod, toast,
// notices (notifications), markSeen, news (goes up when a new notification arrives)
export const AppContext = createContext(null)
export const useApp = () => useContext(AppContext)

/** Loads data for a page. It loads again, without a flicker, when a notification arrives. */
export function useLoad(path) {
  const { news } = useApp()
  const [state, setState] = useState({ path: '', data: null, error: '' })
  const load = useCallback(() => {
    let live = true
    api(path).then(
      (data) => live && setState({ path, data, error: '' }),
      (e) => live && setState({ path, data: null, error: e.message }),
    )
    return () => { live = false }
  }, [path])
  useEffect(() => load(), [load, news])
  return { ...(state.path === path ? state : { data: null, error: '' }), reload: load }
}

export function useConfig() {
  const { me } = useApp()
  const whole = (name) => wholeOf(me.hindi, name)
  return {
    hi: (name) => hindiName(me.hindi, name), // district, form or zone name in Hindi, as shown on every page
    wholeOf: whole, // the district of a form
    zoneOf: (name) => Object.keys(me.zones).find((z) => me.zones[z].includes(whole(name))),
    acsOf: (list) => me.constituencies.filter((a) => list.includes(a.no)), // number and names of these constituencies
  }
}
