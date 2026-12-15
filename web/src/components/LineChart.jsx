import { useMemo, useState } from 'react'

// 서버 블록: {"type":"chart","kind":"line","title","unit","series":[{"name","style","points":[{"t","v"}]}],"link"}
// 라이브러리 없이 SVG로 그린다. 빌드에 그대로 들어가서 CDN에 기대지 않는다.

const W = 640
const H = 240
const PAD = { top: 12, right: 16, bottom: 28, left: 44 }
const COLORS = ['var(--accent)', 'var(--green)', 'var(--orange)', 'var(--purple)', 'var(--red)']
const DASHED_COLOR = 'var(--text-secondary)'

/**
 * 점 목록을 선 구간으로 나눈다. 반환값은 점 목록의 목록이고, 각 목록이 선 하나로 그려진다.
 * room-climate는 값이 없는 구간에 점을 주지 않는다. 그 구간은 끊지 않고 그냥 잇는다(2026-12-11 사용자 결정).
 * 나중에 끊기로 하면 여기서만 나누면 된다.
 */
export function splitAtGaps(points) {
  return [points]
}

function niceTicks(min, max, count = 4) {
  if (min === max) return [min]
  const step = (max - min) / count
  return Array.from({ length: count + 1 }, (_, i) => min + step * i)
}

function formatX(ms, spanMs) {
  const d = new Date(ms)
  const hm = d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false })
  if (spanMs <= 36 * 3600 * 1000) return hm
  return `${d.getMonth() + 1}/${d.getDate()}`
}

function formatTooltipTime(ms) {
  return new Date(ms).toLocaleString('ko-KR', {
    month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
  })
}

export default function LineChart({ block }) {
  // hover: 마우스(또는 손가락) 위치. x는 viewBox 좌표, px/py/w는 상자를 놓을 화면 픽셀이다.
  const [hover0, setHover0] = useState(null)
  const hoverX = hover0?.x ?? null

  const lines = useMemo(() => {
    let colorIdx = 0
    return (block.series || []).map(s => {
      const points = (s.points || [])
        .filter(p => p.v !== null && p.v !== undefined)
        .map(p => ({ x: Date.parse(p.t), y: p.v }))
        .sort((a, b) => a.x - b.x)
      const dashed = s.style === 'dashed'
      const color = dashed ? DASHED_COLOR : COLORS[colorIdx++ % COLORS.length]
      return { name: s.name, dashed, color, points, segments: splitAtGaps(points) }
    })
  }, [block])

  const all = lines.flatMap(l => l.points)
  if (all.length === 0) {
    return (
      <div className="block chart-block">
        <div className="block-title">{block.title}</div>
        <div className="chart-empty">이 기간에 값이 없어요</div>
      </div>
    )
  }

  const xMin = Math.min(...all.map(p => p.x))
  const xMax = Math.max(...all.map(p => p.x))
  const yRawMin = Math.min(...all.map(p => p.y))
  const yRawMax = Math.max(...all.map(p => p.y))
  const yPad = Math.max((yRawMax - yRawMin) * 0.1, 0.5)
  const yMin = yRawMin - yPad
  const yMax = yRawMax + yPad

  const sx = x => PAD.left + ((x - xMin) / Math.max(xMax - xMin, 1)) * (W - PAD.left - PAD.right)
  const sy = y => PAD.top + (1 - (y - yMin) / (yMax - yMin)) * (H - PAD.top - PAD.bottom)
  const path = seg => seg.map((p, i) => `${i ? 'L' : 'M'}${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`).join('')

  // 마우스 위치에서 가장 가까운 시각의 값들
  const hover = hoverX === null ? null : (() => {
    const t = xMin + ((hoverX - PAD.left) / (W - PAD.left - PAD.right)) * (xMax - xMin)
    const values = lines.map(l => {
      if (!l.points.length) return null
      const nearest = l.points.reduce((a, b) => (Math.abs(b.x - t) < Math.abs(a.x - t) ? b : a))
      return { name: l.name, color: l.color, ...nearest }
    }).filter(Boolean)
    // 그라파나처럼 값이 큰 순서로 보여 준다. 선 색과 순서가 달라도 색 점으로 구분된다.
    values.sort((a, b) => b.y - a.y)
    return { t, values }
  })()

  const onMove = e => {
    const rect = e.currentTarget.getBoundingClientRect()
    const x = ((e.clientX - rect.left) / rect.width) * W
    if (x < PAD.left || x > W - PAD.right) return setHover0(null)
    setHover0({ x, px: e.clientX - rect.left, py: e.clientY - rect.top, w: rect.width })
  }

  const span = xMax - xMin
  const xTicks = niceTicks(xMin, xMax, 4)
  const yTicks = niceTicks(yMin, yMax, 4)

  return (
    <div className="block chart-block">
      <div className="block-title">
        {block.title} <span className="chart-unit">({block.unit})</span>
      </div>
      <div className="chart-area">
      <svg viewBox={`0 0 ${W} ${H}`} className="chart-svg"
           onPointerMove={onMove} onPointerDown={onMove} onPointerLeave={() => setHover0(null)}>
        {yTicks.map((y, i) => (
          <g key={`y${i}`}>
            <line x1={PAD.left} x2={W - PAD.right} y1={sy(y)} y2={sy(y)} className="chart-grid" />
            <text x={PAD.left - 6} y={sy(y) + 4} textAnchor="end" className="chart-axis">{y.toFixed(1)}</text>
          </g>
        ))}
        {xTicks.map((x, i) => (
          <text key={`x${i}`} x={sx(x)} y={H - 8} textAnchor="middle" className="chart-axis">{formatX(x, span)}</text>
        ))}
        {lines.map(l => l.segments.map((seg, i) => (
          seg.length === 1
            ? <circle key={`${l.name}${i}`} cx={sx(seg[0].x)} cy={sy(seg[0].y)} r="2" fill={l.color} />
            : <path key={`${l.name}${i}`} d={path(seg)} fill="none" stroke={l.color} strokeWidth="1.8"
                    strokeDasharray={l.dashed ? '5 4' : undefined} />
        )))}
        {hover && (
          <g>
            <line x1={hoverX} x2={hoverX} y1={PAD.top} y2={H - PAD.bottom} className="chart-cursor" />
            {hover.values.map(v => <circle key={v.name} cx={sx(v.x)} cy={sy(v.y)} r="3.5" fill={v.color} />)}
          </g>
        )}
      </svg>
      {hover && (
        // 커서 오른쪽에 띄우고, 오른쪽 절반에서는 왼쪽으로 넘긴다(상자가 차트 밖으로 잘리지 않게).
        <div className="chart-tooltip"
             style={{
               left: hover0.px, top: hover0.py,
               transform: `translate(${hover0.px > hover0.w / 2 ? 'calc(-100% - 16px)' : '16px'}, -50%)`,
             }}>
          <div className="chart-tooltip-time">{formatTooltipTime(hover.t)}</div>
          {hover.values.map(v => (
            <div key={v.name} className="chart-tooltip-row">
              <span className="chart-tooltip-dot" style={{ background: v.color }} />
              <span className="chart-tooltip-name">{v.name}</span>
              <span className="chart-tooltip-value">{v.y}{block.unit}</span>
            </div>
          ))}
        </div>
      )}
      </div>
      <div className="chart-legend">
        {lines.map(l => (
          <span key={l.name} className="chart-legend-item">
            <span className={`chart-swatch ${l.dashed ? 'dashed' : ''}`} style={{ borderColor: l.color }} />
            {l.name}{l.points.length === 0 && <span className="chart-nodata"> (이 기간에 값이 없어요)</span>}
          </span>
        ))}
      </div>
      {block.link && <a className="chart-link" href={block.link} target="_blank" rel="noreferrer">자세히 보기 ↗</a>}
    </div>
  )
}
