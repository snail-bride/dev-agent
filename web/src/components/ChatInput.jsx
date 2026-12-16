import { forwardRef, useImperativeHandle, useState, useRef, useCallback } from 'react'
import './ChatInput.css'

// 시작 화면의 예시 버튼이 입력창에 문장을 넣고 사진 고르는 창을 열 수 있게 ref로 연다
// 자주 쓰는 것만 버튼으로 둔다(2026-12-11 사용자 결정). 버튼은 명령어를 대신 보내 줄 뿐이다.
// 사진이 필요한 버튼은 바로 보내지 않고 명령어를 넣은 뒤 사진 고르는 창을 연다.
export const QUICK_ACTIONS = [
  // 모자이크, 영수증은 사용자 혼자 쓰는 기능이라 버튼에서 빼고 명령어로만 쓴다(2026-12-16 사용자 결정)
  { icon: '\uD83C\uDF21\uFE0F', label: '온습도', text: '/온습도' },
  { icon: '\uD83D\uDCB3', label: '가계부', text: '/가계부' },
  { icon: '\uD83D\uDCB0', label: '이번 달 합계', text: '/가계부 이번달' },
]

const DEFAULT_PLACEHOLDER = '무엇이든 물어보세요. 명령어는 / 로 시작해요'

const ChatInput = forwardRef(function ChatInput({ onSend, onImageAttach, pendingImages, onRemoveImage, onQuick, commands = [], disabled, allowImages = true, placeholder = DEFAULT_PLACEHOLDER }, ref) {
  const [text, setText] = useState('')
  const textareaRef = useRef(null)
  const fileInputRef = useRef(null)

  useImperativeHandle(ref, () => ({
    fill(value) {
      setText(value)
      textareaRef.current?.focus()
    },
    pickImages() {
      fileInputRef.current?.click()
    },
  }), [])

  const handleSubmit = useCallback(() => {
    if (disabled) return
    if (!text.trim() && pendingImages.length === 0) return
    onSend(text)
    setText('')
    if (textareaRef.current) textareaRef.current.style.height = 'auto'
  }, [text, pendingImages, disabled, onSend])

  // '/'로 시작하고 아직 띄어쓰기 전이면 명령어 목록을 보여 준다
  const slashQuery = /^\/\S*$/.test(text) ? text.toLowerCase() : null
  const suggestions = slashQuery === null ? [] : commands.filter(c => c.name.toLowerCase().startsWith(slashQuery))

  const chooseCommand = (c) => {
    setText(c.name + ' ')
    textareaRef.current?.focus()
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Tab' && suggestions.length > 0) {
      e.preventDefault()
      chooseCommand(suggestions[0])
      return
    }
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSubmit()
    }
  }

  const handleTextChange = (e) => {
    setText(e.target.value)
    const el = e.target
    el.style.height = 'auto'
    el.style.height = Math.min(el.scrollHeight, 200) + 'px'
  }

  const handleFileSelect = (e) => {
    const files = Array.from(e.target.files)
    if (files.length > 0) onImageAttach(files)
    e.target.value = ''
  }

  // allowImages가 false면(방) 끌어 놓은 사진도 받지 않는다
  const handleDrop = (e) => {
    e.preventDefault()
    if (!allowImages) return
    const files = Array.from(e.dataTransfer.files).filter(f => f.type.startsWith('image/'))
    if (files.length > 0) onImageAttach(files)
  }

  return (
    <div className="input-area">
      {pendingImages.length > 0 && (
        <div className="pending-images">
          {pendingImages.map((img, i) => (
            <div key={i} className="pending-image">
              <img src={img.previewUrl} alt="" />
              <button className="remove-image-btn" onClick={() => onRemoveImage(i)}>
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
                  <path d="M18 6L6 18M6 6l12 12"/>
                </svg>
              </button>
            </div>
          ))}
        </div>
      )}

      <div className="quick-actions">
        {QUICK_ACTIONS.map(a => (
          <button key={a.text} type="button" className="quick-action" disabled={disabled} onClick={() => onQuick(a)}>
            <span>{a.icon}</span>{a.label}
          </button>
        ))}
      </div>

      {suggestions.length > 0 && (
        <div className="command-suggestions" role="listbox">
          {suggestions.map(c => (
            <button key={c.name} type="button" className={`command-suggestion ${c.enabled ? '' : 'off'}`}
                    onMouseDown={e => { e.preventDefault(); chooseCommand(c) }}>
              <code>{c.usage}</code>
              <span>{c.description}{c.enabled ? '' : ' (꺼져 있어요)'}</span>
            </button>
          ))}
        </div>
      )}

      <div className="input-row" onDrop={handleDrop} onDragOver={e => e.preventDefault()}>
        {allowImages && (
          <>
            <button className="attach-btn" onClick={() => fileInputRef.current?.click()} disabled={disabled} title="이미지 첨부">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48"/>
              </svg>
            </button>
            <input ref={fileInputRef} type="file" accept="image/*" multiple onChange={handleFileSelect} style={{ display: 'none' }} />
          </>
        )}

        <textarea
          ref={textareaRef}
          value={text}
          onChange={handleTextChange}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          rows={1}
          disabled={disabled}
        />

        <button
          className={`send-btn ${(text.trim() || pendingImages.length > 0) && !disabled ? 'active' : ''}`}
          onClick={handleSubmit}
          disabled={disabled || (!text.trim() && pendingImages.length === 0)}
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/>
          </svg>
        </button>
      </div>

      <div className="input-footer">
        <span>Enter로 전송 · Shift+Enter로 줄바꿈 · /도움말로 명령어 보기 · Tab으로 명령어 고르기</span>
      </div>
    </div>
  )
})

export default ChatInput
