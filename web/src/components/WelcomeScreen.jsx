import './WelcomeScreen.css'

// needsPhoto: 사진이 있어야 하는 예시. 누르면 바로 보내지 않고 문장을 넣은 뒤 사진 고르는 창을 연다.
const suggestions = [
  // 명령어 예시 3개 + AI에게 묻는 자유 질문 예시 1개
  { icon: '\uD83C\uDF21\uFE0F', label: '/온습도 일주일 거실', text: '/온습도 일주일 거실' },
  { icon: '\uD83C\uDFEA', label: '/조회 가게별', text: '/조회 가게별' },
  { icon: '\u2753', label: '/도움말', text: '/도움말' },
  { icon: '\uD83D\uDCAC', label: '지난주 편의점에서 얼마 썼어? (AI)', text: '지난주 편의점에서 얼마 썼어?' },
]

export default function WelcomeScreen({ onPick }) {
  return (
    <div className="welcome">
      <div className="welcome-icon">
        <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
          <path d="M12 2a4 4 0 0 1 4 4v2H8V6a4 4 0 0 1 4-4z"/>
          <rect x="3" y="8" width="18" height="12" rx="2"/>
          <circle cx="9" cy="14" r="1.5"/>
          <circle cx="15" cy="14" r="1.5"/>
        </svg>
      </div>
      <h2>무엇을 도와드릴까요?</h2>
      <p className="welcome-desc">
        자주 쓰는 건 아래 버튼이나 / 명령어로, 나머지는 그냥 물어보세요.
      </p>
      <div className="suggestions">
        {suggestions.map((s, i) => (
          <button key={i} type="button" className="suggestion-chip" onClick={() => onPick(s)}>
            <span className="suggestion-icon">{s.icon}</span>
            <span>{s.label}</span>
          </button>
        ))}
      </div>
    </div>
  )
}
