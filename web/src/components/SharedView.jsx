import { useEffect, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import Blocks from './Blocks'
import { getShared } from '../api'
import './Share.css'

// 로그인 없이 여는 공유 화면(/s/<토큰>). 읽기 전용이고 스냅숏 하나만 불러온다.

function formatDate(iso) {
  return new Date(iso).toLocaleString('ko-KR', { year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export default function SharedView({ token }) {
  const [state, setState] = useState({ phase: 'loading' })

  useEffect(() => {
    document.title = '하모하모 공유'
    getShared(token)
      .then(share => setState(share ? { phase: 'ok', share } : { phase: 'gone' }))
      .catch(err => setState({ phase: 'error', message: err.message }))
  }, [token])

  return (
    <div className="shared-page">
      <header className="shared-header">하모하모</header>
      <main className="shared-main">
        {state.phase === 'loading' && <div className="shared-status">불러오는 중...</div>}
        {state.phase === 'gone' && (
          <div className="shared-status">
            <div className="shared-status-title">만료됐어요</div>
            <div>링크가 끊겼거나 유효기간이 지났어요. 보낸 사람에게 다시 받아 주세요.</div>
          </div>
        )}
        {state.phase === 'error' && <div className="shared-status">{state.message}</div>}
        {state.phase === 'ok' && (
          <article className="shared-card">
            {state.share.question && <div className="shared-question">{state.share.question}</div>}
            <div className="message-content markdown-body">
              <ReactMarkdown>{state.share.content}</ReactMarkdown>
            </div>
            <Blocks blocks={state.share.blocks} />
            <footer className="shared-footer">
              {state.share.answered_at && <span>{formatDate(state.share.answered_at)}의 답이에요.</span>}
              <span>{formatDate(state.share.expires_at)}까지 볼 수 있어요.</span>
            </footer>
          </article>
        )}
      </main>
    </div>
  )
}
