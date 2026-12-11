import './WelcomeScreen.css'

// needsPhoto: 사진이 있어야 하는 예시. 누르면 바로 보내지 않고 문장을 넣은 뒤 사진 고르는 창을 연다.
const suggestions = [
  { icon: '\uD83D\uDE36', label: '(사진 첨부) 얼굴 가려줘', text: '이 사진 얼굴 가려줘', needsPhoto: true },
  { icon: '\uD83E\uDDFE', label: '(영수증 사진 첨부) 이 영수증 정리해줘', text: '이 영수증 정리해줘', needsPhoto: true },
  { icon: '\uD83D\uDCB0', label: '이번 달 영수증 합계 얼마야?', text: '이번 달 영수증 합계 얼마야?' },
  { icon: '\uD83C\uDF21\uFE0F', label: '어제 거실 습도 어땠어?', text: '어제 거실 습도 어땠어?' },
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
        사진 얼굴 가리기, 영수증 정리와 조회, 집 온습도를 채팅으로 할 수 있어요.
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
