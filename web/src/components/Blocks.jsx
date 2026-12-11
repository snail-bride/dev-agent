import ImageBlock from './ImageBlock'
import LineChart from './LineChart'
import './Blocks.css'

// 도구가 만든 화면 블록(app/tools/blocks.py). 모델을 거치지 않은 도구 결과 그대로다.

function LinkCard({ block }) {
  return (
    <a className="block link-card" href={block.url} target="_blank" rel="noreferrer">
      <div className="link-card-title">{block.title} <span className="link-card-arrow">↗</span></div>
      {block.description && <div className="link-card-desc">{block.description}</div>}
    </a>
  )
}

function formatCell(v) {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'number') return v.toLocaleString('ko-KR')
  return String(v)
}

function Table({ block }) {
  return (
    <div className="block table-block">
      {block.title && <div className="block-title">{block.title}</div>}
      <div className="table-scroll">
        <table>
          <thead>
            <tr>{block.columns.map((c, i) => <th key={i}>{c}</th>)}</tr>
          </thead>
          <tbody>
            {block.rows.length === 0 && (
              <tr><td colSpan={block.columns.length} className="table-empty">결과가 없어요</td></tr>
            )}
            {block.rows.map((row, r) => (
              <tr key={r}>
                {row.map((v, c) => <td key={c} className={typeof v === 'number' ? 'num' : ''}>{formatCell(v)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {block.sql && (
        <details className="table-sql">
          <summary>어떻게 계산했나요</summary>
          <pre>{block.sql}</pre>
        </details>
      )}
    </div>
  )
}

export default function Blocks({ blocks }) {
  if (!blocks?.length) return null
  return (
    <div className="blocks">
      {blocks.map((b, i) => {
        if (b.type === 'link') return <LinkCard key={i} block={b} />
        if (b.type === 'table') return <Table key={i} block={b} />
        if (b.type === 'chart') return <LineChart key={i} block={b} />
        if (b.type === 'image') return <ImageBlock key={i} block={b} />
        return null // 모르는 블록은 건너뛴다(서버가 먼저 배포돼도 화면이 깨지지 않게)
      })}
    </div>
  )
}
