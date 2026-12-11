import { forwardRef, useImperativeHandle, useState, useRef, useCallback } from 'react'
import './ChatInput.css'

// 시작 화면의 예시 버튼이 입력창에 문장을 넣고 사진 고르는 창을 열 수 있게 ref로 연다
const ChatInput = forwardRef(function ChatInput({ onSend, onImageAttach, pendingImages, onRemoveImage, disabled }, ref) {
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

  const handleKeyDown = (e) => {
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

  const handleDrop = (e) => {
    e.preventDefault()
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

      <div className="input-row" onDrop={handleDrop} onDragOver={e => e.preventDefault()}>
        <button className="attach-btn" onClick={() => fileInputRef.current?.click()} disabled={disabled} title="이미지 첨부">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48"/>
          </svg>
        </button>
        <input ref={fileInputRef} type="file" accept="image/*" multiple onChange={handleFileSelect} style={{ display: 'none' }} />

        <textarea
          ref={textareaRef}
          value={text}
          onChange={handleTextChange}
          onKeyDown={handleKeyDown}
          placeholder="예: 이 사진 얼굴 가려줘, 이번 달 영수증 합계, 어제 거실 습도"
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
        <span>Enter로 전송 · Shift+Enter로 줄바꿈</span>
      </div>
    </div>
  )
})

export default ChatInput
