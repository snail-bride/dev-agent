import './WelcomeScreen.css'

const suggestions = [
  { icon: '\uD83D\uDE36', text: '(사진 첨부) 얼굴 가려줘' },
  { icon: '\uD83E\uDDFE', text: '(영수증 사진 첨부) 이 영수증 정리해줘' },
  { icon: '\uD83D\uDCB0', text: '이번 달 영수증 합계 얼마야?' },
  { icon: '\uD83C\uDF21\uFE0F', text: '어제 거실 습도 어땠어?' },
]

export default function WelcomeScreen() {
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
        사진 얼굴 가리기, 영수증 정리와 조회, 집 온습도를 채팅으로 할 수 있어요.
      </p>
      <div className="suggestions">
        {suggestions.map((s, i) => (
          <div key={i} className="suggestion-chip">
            <span className="suggestion-icon">{s.icon}</span>
            <span>{s.text}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
