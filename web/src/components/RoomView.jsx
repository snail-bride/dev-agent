import { useState, useEffect, useRef, useCallback } from 'react'
import { getRoomMessages, sendRoomMessage } from '../api'
import { mergeMessages, lastId, toScreen, ROOM_POLL_MS } from '../rooms'
import ChatMessage from './ChatMessage'
import ChatInput from './ChatInput'
import './RoomView.css'

const NO_IMAGES = []
const noop = () => {}

// 사람끼리 대화방. 메시지는 chats.js가 아니라 이 화면이 들고 있다.
// 열면 전부 받아 오고, 열어 둔 동안 ROOM_POLL_MS마다 마지막 id 뒤의 글만 받아 온다.
// 탭이 백그라운드거나 이전 요청이 아직 끝나지 않았으면 그 차례는 건너뛴다.
export default function RoomView({ room, commands = [], onSent }) {
  // 서버 메시지(id 오름차순). 화면 모양으로는 그릴 때 바꾼다.
  const [messages, setMessages] = useState([])
  const [errors, setErrors] = useState([])
  const [sending, setSending] = useState(false)
  const messagesRef = useRef([])
  // 지금 열린 방 id. 늦게 온 응답이 다른 방 것이면 버린다.
  const roomRef = useRef(room.id)
  const endRef = useRef(null)

  const merge = useCallback((incoming) => {
    messagesRef.current = mergeMessages(messagesRef.current, incoming)
    setMessages(messagesRef.current)
  }, [])

  const addError = (err) => setErrors(prev => [...prev, { role: 'error', content: err.message, timestamp: new Date() }])

  useEffect(() => {
    const id = room.id
    roomRef.current = id
    messagesRef.current = []
    setMessages([])
    setErrors([])
    setSending(false)

    let inFlight = true
    getRoomMessages(id)
      .then(r => { if (roomRef.current === id) merge(r.messages) })
      .catch(err => { if (roomRef.current === id) addError(err) })
      .finally(() => { inFlight = false })

    const timer = setInterval(() => {
      if (document.hidden || inFlight) return
      inFlight = true
      getRoomMessages(id, lastId(messagesRef.current))
        .then(r => { if (roomRef.current === id) merge(r.messages) })
        // 받아 오기 실패는 3초마다 쌓이지 않게 화면에 붙이지 않는다. 다음 차례에 다시 받는다.
        .catch(() => {})
        .finally(() => { inFlight = false })
    }, ROOM_POLL_MS)

    return () => {
      clearInterval(timer)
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
      merge(r.messages)
      onSent?.()
    } catch (err) {
      if (roomRef.current === id) addError(err)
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
