import { useEffect, useState } from 'react'

// 모자이크 미리보기. dev-agent가 blur에서 받아 로그인한 본인에게만 내보낸다(저장하지 않음, no-store).
// <img src>가 아니라 fetch로 받는 이유: 응답 헤더 X-Review-Status로 "확인 전/확인됨"을 표시하고,
// 404(만료)·409(처리 중)를 사진 깨짐 대신 문장으로 보여 주려고.

const STATUS_LABEL = {
  needs_review: '자동 모자이크(확인 전)',
  reviewed: '확인됨',
  saved: '저장됨',
}

export default function ImageBlock({ block }) {
  const [state, setState] = useState({ phase: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let url = null
    let cancelled = false
    setState({ phase: 'loading' })
    fetch(block.src, { cache: 'no-store' })
      .then(async res => {
        if (res.ok) {
          url = URL.createObjectURL(await res.blob())
          if (!cancelled) setState({ phase: 'ok', url, status: res.headers.get('X-Review-Status') })
          return
        }
        let detail = '사진을 불러오지 못했어요'
        let pending = false
        try {
          const body = await res.json()
          detail = body.detail || detail
          pending = body.pending === true  // 409 중 실제로 처리 중일 때만 "다시 보기"를 띄운다
        } catch { /* 본문이 JSON이 아님 */ }
        if (!cancelled) setState({ phase: pending ? 'pending' : 'error', detail })
      })
      .catch(() => { if (!cancelled) setState({ phase: 'error', detail: '사진을 불러오지 못했어요' }) })
    return () => {
      cancelled = true
      if (url) URL.revokeObjectURL(url)
    }
  }, [block.src, attempt])

  return (
    <div className="block image-block">
      <div className="image-block-head">
        <span className="image-block-caption">{block.caption}</span>
        {state.phase === 'ok' && STATUS_LABEL[state.status] && (
          <span className={`image-status ${state.status}`}>{STATUS_LABEL[state.status]}</span>
        )}
      </div>
      {state.phase === 'loading' && <div className="image-placeholder">불러오는 중…</div>}
      {state.phase === 'pending' && (
        <div className="image-placeholder">
          {state.detail} <button type="button" className="image-retry" onClick={() => setAttempt(a => a + 1)}>다시 보기</button>
        </div>
      )}
      {state.phase === 'error' && <div className="image-placeholder">{state.detail}</div>}
      {state.phase === 'ok' && (
        <a href={state.url} target="_blank" rel="noreferrer" title="크게 보기">
          <img src={state.url} alt={block.caption || '모자이크 결과'} />
        </a>
      )}
      <div className="image-actions">
        {state.phase === 'ok' && <a href={state.url} download={`mosaic-${block.caption || 'image'}.jpg`}>저장</a>}
        {block.link && state.phase !== 'error' && (
          <a href={block.link} target="_blank" rel="noreferrer">{block.linkLabel || '열기'} ↗</a>
        )}
      </div>
    </div>
  )
}
