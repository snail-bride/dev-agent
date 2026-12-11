import './Sidebar.css'

// 내 대화 목록. 고르면 그 대화를 불러와 이어 간다. 대화는 기한 없이 저장된다.
// 항목은 chats.js의 sidebarItems가 만든다: 답을 기다리는 대화(pending)와 못 본 답(unread)을 표시한다.

function formatWhen(iso) {
  const d = new Date(iso)
  const now = new Date()
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' })
  }
  return `${d.getMonth() + 1}/${d.getDate()}`
}

export default function Sidebar({ conversations, open, onSelect, onNew, onDelete, onClose }) {
  return (
    <>
      {open && <div className="sidebar-backdrop" onClick={onClose} />}
      <aside className={`sidebar ${open ? 'open' : ''}`}>
        <button type="button" className="new-chat-btn" onClick={onNew}>＋ 새 대화</button>
        <nav className="conversation-list">
          {conversations.length === 0 && <div className="conversation-empty">아직 대화가 없어요</div>}
          {conversations.map(c => (
            <div key={c.key ?? c.id} className={`conversation-item ${c.active ? 'active' : ''}`}
                 onClick={() => onSelect(c)} role="button" tabIndex={0}
                 onKeyDown={e => { if (e.key === 'Enter') onSelect(c) }}>
              {c.pending && <span className="conversation-pending" role="img" aria-label="답을 기다리는 중" title="답을 기다리는 중" />}
              {!c.pending && c.unread && <span className="conversation-unread" role="img" aria-label="새 답이 있어요" title="새 답이 있어요" />}
              <span className="conversation-title" title={c.title}>{c.title}</span>
              <span className="conversation-when">{formatWhen(c.updated_at)}</span>
              {/* 답을 기다리는 대화를 지우면 서버가 답을 저장하면서 되살린다. 끝난 뒤에 지우게 한다.
                  못 지울 때도 자리는 남겨서 시각 표시가 줄마다 같은 곳에 오게 한다. */}
              <button type="button" className={`conversation-delete ${c.id && !c.pending ? '' : 'off'}`}
                      title="대화 지우기" disabled={!c.id || c.pending}
                      onClick={e => { e.stopPropagation(); onDelete(c) }}>×</button>
            </div>
          ))}
        </nav>
      </aside>
    </>
  )
}
