import { useRef, useState } from 'react'
import { average, METRICS, signed, periodLabel, periodTick } from '../logic.js'

/** A small label that follows the mouse. `over(item)` goes on each shape, `move` and `leave` on the whole drawing. */
function useTip() {
  const [item, setItem] = useState(null)
  const box = useRef(null)
  const at = useRef([0, 0])
  const place = () => {
    if (!box.current) return
    const [x, y] = at.current, { offsetWidth: w, offsetHeight: h } = box.current
    box.current.style.left = `${Math.max(8, Math.min(x + 14, window.innerWidth - w - 8))}px`
    box.current.style.top = `${y - h - 12 < 8 ? y + 20 : y - h - 12}px`
  }
  const move = (e) => { at.current = [e.clientX, e.clientY]; place() }
  return {
    item, move,
    leave: () => setItem(null),
    // A tap has no hover, so touch goes straight to the click.
    over: (next) => (e) => { if (e.pointerType !== 'touch') { at.current = [e.clientX, e.clientY]; setItem(next) } },
    show: (content) => <div className="tip" ref={(el) => { box.current = el; place() }}>{content}</div>,
  }
}

/** A small line for one topic. `points` has a value or null for each period, in order. */
export function Trajectory({ name, periods, points, digits }) {
  const tip = useTip()
  const x = (i) => 6 + i * (188 / Math.max(periods.length - 1, 1)), y = (v) => 28 - v * 11
  const known = points.map((v, i) => ({ v, i })).filter((p) => p.v != null)
  const now = points.at(-1)
  const near = known.find((p) => p.i === tip.item)
  return <div>
    <p><span>{name}</span><b>{now == null ? '–' : signed(now, digits)}</b></p>
    <svg viewBox="0 0 200 72" role="img" onPointerMove={tip.move} onPointerLeave={tip.leave}
      aria-label={`${name}: ${known.map((p) => `${periodLabel(periods[p.i])} ${signed(p.v, digits)}`).join(', ') || 'दर्ज नहीं'}`}>
      <path d="M4 6H196M4 50H196" stroke="#eef0f4" /><path d="M4 28H196" stroke="#b9c1ce" />
      <polyline points={known.map((p) => `${x(p.i)},${y(p.v)}`).join(' ')} fill="none" stroke="#257de0" strokeWidth="2" strokeLinejoin="round" />
      {known.map((p) => (p === near || p === known.at(-1)) &&
        <circle key={p.i} cx={x(p.i)} cy={y(p.v)} r="4" fill="#257de0" stroke="#fff" strokeWidth="1.5" />)}
      {known.map((p) => <rect key={p.i} x={x(p.i) - 14} y="0" width="28" height="56" fill="transparent" onPointerEnter={tip.over(p.i)} />)}
      <text x="4" y="68" fontSize="11" fill="#666">{periodTick(periods[0])}</text>
      {periods.length > 1 && <text x="196" y="68" fontSize="11" fill="#666" textAnchor="end">{periodTick(periods.at(-1))}</text>}
    </svg>
    {near && tip.show(<><b>{periodLabel(periods[near.i])}</b><br />{signed(near.v, digits)}</>)}
  </div>
}

export function TopicBars({ topics, only, onPick }) {
  return topics.filter((t) => t.average != null).map((t) => {
    const v = t.average, w = Math.abs(v) * 19, left = v < 0
    return <button type="button" className="bar" key={t.metric.name} aria-pressed={only === t.metric.name} onClick={() => onPick(t.metric.name)} style={only && only !== t.metric.name ? { opacity: 0.4 } : null}>
      <span>{t.metric.name}</span>
      <div className="trk">
        <i className={left ? 'neg' : ''} style={{ width: `${w}%`, [left ? 'right' : 'left']: '50%', background: left ? '#dc3c3d' : '#2370cd',
          borderRadius: left ? '4px 0 0 4px' : '0 4px 4px 0' }} />
        <span style={{ [left ? 'right' : 'left']: `calc(${50 + w}% + 6px)` }}>{signed(v, 1)}</span>
      </div>
    </button>
  })
}

export function Trend({ rows, metrics }) {
  const tip = useTip()
  const wanted = metrics.map((m) => METRICS.indexOf(m))
  const points = [...new Set(rows.map((r) => r.period))].sort().map((period) => ({
    period, v: average(rows.filter((r) => r.period === period).flatMap((r) => wanted.map((i) => r.scores[i])).filter((x) => x != null)),
  })).filter((p) => p.v != null)
  if (!points.length) return <p className="mut">अभी कोई फॉर्म जमा नहीं हुआ।</p>
  const x = (i) => 42 + i * (498 / Math.max(points.length - 1, 1)), y = (v) => 95 - v * 40
  const last = points.at(-1)
  const near = points.find((p) => p.period === tip.item)
  return <><svg viewBox="0 0 600 205" role="img" aria-label="Average score by month" onPointerMove={tip.move} onPointerLeave={tip.leave}>
    {[-2, -1, 0, 1, 2].map((t) => <g key={t}>
      <path d={`M42 ${y(t)}H540`} stroke={t ? '#e7e7e7' : '#8a93a3'} />
      <text x="32" y={y(t) + 4} textAnchor="end" fontSize="13" fill="#666">{signed(t)}</text></g>)}
    <polyline points={points.map((p, i) => `${x(i)},${y(p.v)}`).join(' ')} fill="none" stroke="#257de0" strokeWidth="2" />
    {points.map((p, i) => <g key={p.period} onPointerEnter={tip.over(p.period)} onPointerLeave={tip.leave}>
      <circle cx={x(i)} cy={y(p.v)} r="18" fill="transparent" />
      <circle className="dot" cx={x(i)} cy={y(p.v)} r={near === p ? 7 : 4.5} fill="#257de0" stroke="#fff" strokeWidth="2" />
      <text x={x(i)} y="200" textAnchor="middle" fontSize="13" fill="#666">{periodTick(p.period)}</text></g>)}
    <text x={x(points.length - 1) + 11} y={y(last.v) + 5} fontSize="14" fontWeight="600">{signed(last.v, 1)}</text>
  </svg>
  {near && tip.show(<><b>{periodLabel(near.period)}</b><br />औसत {signed(near.v, 1)}</>)}</>
}
