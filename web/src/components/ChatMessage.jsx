import ReactMarkdown from 'react-markdown'
import Blocks from './Blocks'

const TOOL_LABELS = {
  blur: '모자이크',
  receipt: '영수증 정리',
  receipt_query: '영수증 조회',
  climate: '온습도',
}

function formatTime(date) {
  return new Date(date).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' })
}

// 같은 도구를 여러 번 불렀으면 배지 하나로 묶는다
function uniqueTools(usedTools) {
  return [...new Set(usedTools || [])]
}

// role: 'user'(나), 'agent'(에이전트/하모하모), 'other'(방의 상대), 'error'.
// label은 에이전트 이름(방에서는 '하모하모'), ranBy는 방에서 명령어를 실행한 사람 이름이다.
export default function ChatMessage({ message, onShare }) {
  const { role, content, usedTools, blocks, imagePreviews, imageCount, timestamp, messageId, label = '에이전트', ranBy, senderName } = message

  if (role === 'error') {
    return (
      <div className="message error-message">
        <div className="message-avatar error-avatar">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <circle cx="12" cy="12" r="10"/><path d="M15 9l-6 6M9 9l6 6"/>
          </svg>
        </div>
        <div className="message-body">
          <div className="message-role">
            <span style={{ color: 'var(--red)' }}>오류</span>
            <span className="timestamp">{formatTime(timestamp)}</span>
          </div>
          <div className="message-content">{content}</div>
        </div>
      </div>
    )
  }

  if (role === 'user') {
    return (
      <div className="message user-message">
        <div className="message-avatar user-avatar">나</div>
        <div className="message-body">
          <div className="message-role">
            <span>나</span>
            <span className="timestamp">{formatTime(timestamp)}</span>
          </div>
          {!imagePreviews?.length && imageCount > 0 && (
            <div className="message-image-count">📷 사진 {imageCount}장</div>
          )}
          {imagePreviews?.length > 0 && (
            <div className="message-images">
              {imagePreviews.map((url, i) => (
                <img key={i} src={url} alt={`첨부 이미지 ${i + 1}`} />
              ))}
            </div>
          )}
          <div className="message-content">{content}</div>
        </div>
      </div>
    )
  }

  if (role === 'other') {
    return (
      <div className="message other-message">
        <div className="message-avatar other-avatar">{(senderName || '?').slice(0, 1)}</div>
        <div className="message-body">
          <div className="message-role">
            <span>{senderName}</span>
            <span className="timestamp">{formatTime(timestamp)}</span>
          </div>
          <div className="message-content">{content}</div>
        </div>
      </div>
    )
  }

  return (
    <div className="message agent-message">
      <div className="message-avatar agent-avatar">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M12 2a4 4 0 0 1 4 4v2H8V6a4 4 0 0 1 4-4z"/>
          <rect x="3" y="8" width="18" height="12" rx="2"/>
          <circle cx="9" cy="14" r="1.5"/>
          <circle cx="15" cy="14" r="1.5"/>
        </svg>
      </div>
      <div className="message-body">
        <div className="message-role">
          <span style={{ color: 'var(--green)' }}>{label}</span>
          {ranBy && <span className="ran-by">{ranBy}님이 실행</span>}
          {uniqueTools(usedTools).map(t => (
            <span key={t} className={`tool-badge ${t}`}>{TOOL_LABELS[t] || t}</span>
          ))}
          <span className="timestamp">{formatTime(timestamp)}</span>
        </div>

        <div className="message-content markdown-body">
          <ReactMarkdown>
            {content}
          </ReactMarkdown>
        </div>

        <Blocks blocks={blocks} />

        {/* 저장된 답만 공유할 수 있다(서버가 message_id로 그 답을 찾아 복사한다) */}
        {onShare && messageId && (
          <button type="button" className="share-btn" onClick={() => onShare(messageId)}>링크 공유</button>
        )}
      </div>
    </div>
  )
}
