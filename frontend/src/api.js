// Every call to the Python server goes through here.
export async function api(path, { method = 'GET', body, timeout } = {}) {
  let res
  try {
    res = await fetch('/api' + path, {
      method,
      signal: timeout && AbortSignal.timeout(timeout),
      headers: { 'X-AlphaNode': '1', ...(body && { 'Content-Type': 'application/json' }) },
      body: body && JSON.stringify(body),
    })
  } catch {
    throw Object.assign(new Error('The server cannot be reached. Check that it is running.'), { status: 0 })
  }
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const text = typeof data?.detail === 'string' ? data.detail : 'Something went wrong. Try again.'
    if (res.status === 401 && path !== '/sign-in') window.dispatchEvent(new Event('signed-out'))
    throw Object.assign(new Error(text), { status: res.status })
  }
  return data
}

export const formPath = (district, period, end = '') =>
  `/forms/${encodeURIComponent(district)}${end}?period=${period}`

export function exportUrl(format, period, districts) {
  const q = new URLSearchParams({ period, format })
  districts.forEach((d) => q.append('district', d))
  return '/api/export?' + q
}

/** A report of one constituency, district, division or the state. */
export const reportUrl = (format, period, level, name) =>
  '/api/report?' + new URLSearchParams({ period, format, level, name })
