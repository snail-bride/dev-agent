import './Sidebar.css'

// 내 대화 목록. 고르면 그 대화를 불러와 이어 간다. 대화는 기한 없이 저장된다.
// 아래에는 내가 공유한 링크(살아 있는 것만)를 두고 언제든 끊을 수 있게 한다.

function formatWhen(iso) {
  const d = new Date(iso)
  const now = new Date()
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' })
  }
  return `${d.getMonth() + 1}/${d.getDate()}`
}

function expiresIn(iso) {
  const days = Math.ceil((new Date(iso) - new Date()) / 86400000)
  return days <= 1 ? '오늘까지' : `${days}일 남음`
}

export default function Sidebar({ conversations, activeId, open, onSelect, onNew, onDelete, onClose, shares = [], onRevoke }) {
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
        {shares.length > 0 && (
          <section className="share-list">
            <div className="share-list-title">공유한 링크</div>
            {shares.map(s => (
              <div key={s.token} className="share-item">
                <a className="conversation-title" href={`/s/${s.token}`} target="_blank" rel="noreferrer"
                   title={s.question || s.title}>{s.question || s.title}</a>
                <span className="conversation-when">{expiresIn(s.expires_at)}</span>
                <button type="button" className="share-revoke" title="링크 끊기" onClick={() => onRevoke(s)}>끊기</button>
              </div>
            ))}
          </section>
        )}
      </aside>
    </>
  )
}
