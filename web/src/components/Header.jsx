import './Header.css'

export default function Header({ isConnected, onClear, onMenu }) {
  return (
    <header className="header">
      <div className="header-left">
        <button className="menu-btn" onClick={onMenu} title="대화 목록">☰</button>
        <div className="logo">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M12 2a4 4 0 0 1 4 4v2H8V6a4 4 0 0 1 4-4z"/>
            <rect x="3" y="8" width="18" height="12" rx="2"/>
            <circle cx="9" cy="14" r="1.5"/>
            <circle cx="15" cy="14" r="1.5"/>
          </svg>
        </div>
        <div className="header-title">
          <h1>하모하모</h1>
          <span className="header-subtitle">blur · 영수증 · 온습도</span>
        </div>
      </div>
      <div className="header-right">
        <div className={`connection-status ${isConnected === null ? 'checking' : isConnected ? 'connected' : 'disconnected'}`}>
          <span className="status-dot"></span>
          <span className="status-text">
            {isConnected === null ? '확인 중' : isConnected ? '연결됨' : '연결 끊김'}
          </span>
        </div>
        <button className="clear-btn" onClick={onClear} title="새 대화">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6h14z"/>
          </svg>
        </button>
      </div>
    </header>
  )
}
