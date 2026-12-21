import { useState, useEffect, useRef, useCallback } from 'react'
import { getRoomMessages, sendRoomMessage } from '../api'
import { mergeMessages, nextCursor, toScreen, ROOM_POLL_MS } from '../rooms'
import { isActive } from '../push'
import ChatMessage from './ChatMessage'
import ChatInput from './ChatInput'
import './RoomView.css'

const NO_IMAGES = []
const noop = () => {}

// 사람끼리 대화방. 메시지는 chats.js가 아니라 이 화면이 들고 있다.
// 열면 전부 받아 오고, 열어 둔 동안 ROOM_POLL_MS마다 커서 뒤의 글만 받아 온다.
// 커서는 받아 오기(GET) 응답으로만 옮긴다. 보낸 글의 id로 옮기면 그 사이 상대가 쓴 글을 건너뛴다.
// 탭이 백그라운드거나 이전 요청이 아직 끝나지 않았으면 그 차례는 건너뛴다.
export default function RoomView({ room, commands = [], onSent }) {
  // 서버 메시지(id 오름차순). 화면 모양으로는 그릴 때 바꾼다.
  const [messages, setMessages] = useState([])
  const [errors, setErrors] = useState([])
  const [sending, setSending] = useState(false)
  const messagesRef = useRef([])
  // 받아 오기 커서(after 값). GET 응답만 앞으로 옮긴다.
  const cursorRef = useRef(null)
  // 지금 방의 받아 오기 함수. 보낸 뒤 한 번 바로 받아 올 때 쓴다.
  const pollRef = useRef(noop)
  const inputRef = useRef(null)
  // 지금 열린 방 id. 늦게 온 응답이 다른 방 것이면 버린다.
  const roomRef = useRef(room.id)
  const endRef = useRef(null)
  // 마지막 키보드·마우스·터치 입력 시각. 받아 오기에 "쓰는 중"(active=1)을 붙일지 정한다.
  // 쓰는 중에 받아 간 글은 서버가 이 사람에게 알림을 보내지 않는다(PC에서 대화하는 동안 휴대폰이 울리지 않게).
  const lastInputRef = useRef(Date.now())

  useEffect(() => {
    const mark = () => { lastInputRef.current = Date.now() }
    const events = ['keydown', 'pointerdown', 'pointermove', 'wheel', 'touchstart']
    for (const e of events) window.addEventListener(e, mark, { passive: true })
    return () => { for (const e of events) window.removeEventListener(e, mark) }
  }, [])

  const merge = useCallback((incoming) => {
    messagesRef.current = mergeMessages(messagesRef.current, incoming)
    setMessages(messagesRef.current)
  }, [])

  const addError = (err) => setErrors(prev => [...prev, { role: 'error', content: err.message, timestamp: new Date() }])

  useEffect(() => {
    const id = room.id
    roomRef.current = id
    messagesRef.current = []
    cursorRef.current = null
    setMessages([])
    setErrors([])
    setSending(false)

    let inFlight = false
    const fetchAfterCursor = (onError) => {
      if (inFlight) return
      inFlight = true
      const active = isActive({ hasFocus: document.hasFocus(), lastInputAt: lastInputRef.current, now: Date.now() })
      getRoomMessages(id, cursorRef.current, active)
        .then(r => {
          if (roomRef.current !== id) return
          cursorRef.current = nextCursor(cursorRef.current, r.messages)
          merge(r.messages)
        })
        .catch(err => { if (roomRef.current === id) onError(err) })
        .finally(() => { inFlight = false })
    }

    fetchAfterCursor(addError)
    // 받아 오기 실패는 3초마다 쌓이지 않게 화면에 붙이지 않는다. 다음 차례에 다시 받는다.
    const poll = () => fetchAfterCursor(noop)
    pollRef.current = poll

    const timer = setInterval(() => {
      if (!document.hidden) poll()
    }, ROOM_POLL_MS)

    return () => {
      clearInterval(timer)
      if (pollRef.current === poll) pollRef.current = noop
      if (roomRef.current === id) roomRef.current = null
    }
  }, [room.id, merge])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, errors, sending])

  const handleSend = async (text) => {
    const body = text.trim()
    if (!body || sending) return
    const id = room.id
    setSending(true)
    try {
      const r = await sendRoomMessage(id, body)
      if (roomRef.current !== id) return
      // 보낸 글은 바로 보여 주되 커서는 옮기지 않고, 커서부터 한 번 받아 와 그 사이 상대 글을 채운다
      merge(r.messages)
      pollRef.current()
      onSent?.()
    } catch (err) {
      if (roomRef.current !== id) return
      addError(err)
      // ChatInput은 보내자마자 입력을 비우므로, 실패하면 쓴 글을 되돌려 놓는다
      inputRef.current?.fill(text)
    } finally {
      if (roomRef.current === id) setSending(false)
    }
  }

  return (
    <>
      <main className="chat-area room-view">
        <div className="room-title">{room.name}</div>
        <div className="messages-container">
          {messages.length === 0 && errors.length === 0 && (
            <div className="room-empty">{room.name}님과의 대화예요. 첫 글을 남겨 보세요.</div>
          )}
          {messages.map(m => (
            <ChatMessage key={m.id} message={toScreen(m)} />
          ))}
          {errors.map((e, i) => (
            <ChatMessage key={`error-${i}`} message={e} />
          ))}
          {sending && (
            <div className="message agent-message">
              <div className="message-body">
                <div className="thinking-indicator">
                  <div className="thinking-dots">
                    <span></span><span></span><span></span>
                  </div>
                  <span className="thinking-text">처리 중...</span>
                </div>
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>
      </main>

      <ChatInput
        ref={inputRef}
        placeholder="메시지를 보내세요. /가계부 같은 명령어도 돼요"
        onQuick={(a) => handleSend(a.text)}
        commands={commands.filter(c => c.room)}
        onSend={handleSend}
        onImageAttach={noop}
        pendingImages={NO_IMAGES}
        onRemoveImage={noop}
        disabled={sending}
        allowImages={false}
      />
    </>
  )
}
