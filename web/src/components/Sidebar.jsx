import './Sidebar.css'

// 내 대화 목록. 고르면 그 대화를 불러와 이어 간다. 대화는 기한 없이 저장된다.

function formatWhen(iso) {
  const d = new Date(iso)
  const now = new Date()
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' })
  }
  return `${d.getMonth() + 1}/${d.getDate()}`
}

export default function Sidebar({ conversations, activeId, open, onSelect, onNew, onDelete, onClose }) {
  return (
    <>
      {open && <div className="sidebar-backdrop" onClick={onClose} />}
      <aside className={`sidebar ${open ? 'open' : ''}`}>
        <button type="button" className="new-chat-btn" onClick={onNew}>＋ 새 대화</button>
        <nav className="conversation-list">
          {conversations.length === 0 && <div className="conversation-empty">아직 대화가 없어요</div>}
          {conversations.map(c => (
            <div key={c.id} className={`conversation-item ${c.id === activeId ? 'active' : ''}`}
                 onClick={() => onSelect(c.id)} role="button" tabIndex={0}
                 onKeyDown={e => { if (e.key === 'Enter') onSelect(c.id) }}>
              <span className="conversation-title" title={c.title}>{c.title}</span>
              <span className="conversation-when">{formatWhen(c.updated_at)}</span>
              <button type="button" className="conversation-delete" title="대화 지우기"
                      onClick={e => { e.stopPropagation(); onDelete(c) }}>×</button>
            </div>
          ))}
        </nav>
      </aside>
    </>
  )
}
