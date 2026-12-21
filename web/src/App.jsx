import { useState, useRef, useEffect, useCallback, useReducer } from 'react'
import { sendMessage, healthCheck, fetchCommands, listConversations, getConversation, deleteConversation, listShares, revokeShare, listPeople, openRoom } from './api'
import { initialState, reducer, activeChat, canSend, sidebarItems, newChatKey } from './chats'
import Sidebar from './components/Sidebar'
import ChatMessage from './components/ChatMessage'
import ChatInput from './components/ChatInput'
import Header from './components/Header'
import WelcomeScreen from './components/WelcomeScreen'
import ShareDialog from './components/ShareDialog'
import RoomView from './components/RoomView'
import { openTarget, viewing, urlFor, currentEndpoint, syncPush } from './push'
import './App.css'

// 사진만 보내고 글을 안 쓴 경우. 에이전트가 무엇을 할지 되묻는다.
const PHOTO_ONLY_QUESTION = '사진을 보냈어요'

export default function App() {
  // 대화별 메시지와 응답 대기 상태(chats.js). 한 대화가 답을 기다려도 다른 대화는 쓸 수 있다.
  const [state, dispatch] = useReducer(reducer, undefined, () => initialState())
  const chat = activeChat(state)
  const [isConnected, setIsConnected] = useState(null)
  const [pendingImages, setPendingImages] = useState([])
  const messagesEndRef = useRef(null)
  // 대화를 불러오는 사이 사용자가 다른 곳으로 갔으면 늦게 온 결과로 화면을 바꾸지 않는다
  const openSeq = useRef(0)
  const inputRef = useRef(null)
  const [commands, setCommands] = useState([])
  const [conversations, setConversations] = useState([])
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [shares, setShares] = useState([])
  // 공유 창을 연 답의 message_id. null이면 닫혀 있다.
  const [shareTarget, setShareTarget] = useState(null)
  // 사람끼리 대화. 사이드바 탭('ai'|'people'), 사람 목록, 열린 방({id, name}). 방이 열려 있으면 AI 대화 대신 방을 보여 준다.
  const [tab, setTab] = useState('ai')
  const [people, setPeople] = useState([])
  const [activeRoom, setActiveRoom] = useState(null)
  // 방을 여는 사이 다른 곳으로 갔으면 늦게 온 결과로 방을 열지 않는다
  const roomSeq = useRef(0)
  // 알림을 눌러 연 주소(/?c=, /?room=). 처음 그릴 때 한 번만 읽는다.
  const [initialTarget] = useState(() => openTarget(window.location.search))
  // 서비스 워커가 "지금 무엇을 보고 있나"를 물으면 답하는 값. 그릴 때마다 최신으로 둔다.
  const view = viewing({ chatId: chat.id, pending: chat.pending, roomId: activeRoom?.id ?? null })
  const viewRef = useRef(view)
  viewRef.current = view

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [])

  useEffect(() => { scrollToBottom() }, [chat.messages, chat.pending, state.activeKey, scrollToBottom])

  useEffect(() => { fetchCommands().then(setCommands) }, [])

  const refreshConversations = useCallback(() => {
    listConversations().then(setConversations).catch(() => {})
  }, [])
  useEffect(() => { refreshConversations() }, [refreshConversations])

  const refreshShares = useCallback(() => {
    listShares().then(setShares).catch(() => {})
  }, [])
  useEffect(() => { refreshShares() }, [refreshShares])

  // 앱이 뜰 때 한 번 부른다. 서버는 이 호출로 로그인한 사람을 목록에 기록한다.
  const refreshPeople = useCallback(() => {
    listPeople().then(setPeople).catch(() => {})
  }, [])
  useEffect(() => { refreshPeople() }, [refreshPeople])

  const handleTab = (next) => {
    setTab(next)
    if (next === 'people') refreshPeople()
  }

  // 사람을 누르면 그 사람과의 방을 연다(없으면 서버가 만든다)
  const openPerson = async (person) => {
    setSidebarOpen(false)
    const seq = ++roomSeq.current
    try {
      const { id } = await openRoom(person.email)
      if (seq !== roomSeq.current) return
      setActiveRoom({ id, name: person.name })
      refreshPeople()
    } catch (err) {
      if (seq !== roomSeq.current) return
      setActiveRoom(null)
      dispatch({ type: 'noted', message: errorMessage(err) })
    }
  }

  // 알림을 눌러 열었으면 그 대화나 방을 연다. 방은 사람 목록에서 이름을 찾는다(없으면 첫 화면 그대로).
  useEffect(() => {
    if (!initialTarget) return
    if (initialTarget.type === 'conversation') {
      openConversation({ id: initialTarget.id })
    } else {
      listPeople().then((list) => {
        setPeople(list)
        const person = list.find((p) => p.room_id === initialTarget.id)
        if (person) openPerson(person)
      }).catch(() => {})
    }
    // 처음 한 번만
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialTarget])

  // 보는 곳이 바뀌면 주소를 맞춘다. 새로 고침 때 같은 화면을 다시 여는 용도로만 쓴다
  // (서비스 워커는 Client.url이 아니라 아래 메시지로 보는 곳을 묻는다).
  const viewUrl = urlFor(view)
  useEffect(() => {
    if (window.location.pathname + window.location.search !== viewUrl) window.history.replaceState(null, '', viewUrl)
  }, [viewUrl])

  // 이미 알림을 켠 기기면 뜰 때 한 번 서버에 다시 등록한다(주인 바뀜, 서버가 구독을 잃음, 키 바뀜)
  useEffect(() => { syncPush() }, [])

  useEffect(() => {
    if (!('serviceWorker' in navigator)) return
    const onMessage = (e) => {
      if (e.data?.type === 'hamo-viewing?') e.ports[0]?.postMessage(viewRef.current)
    }
    navigator.serviceWorker.addEventListener('message', onMessage)
    return () => navigator.serviceWorker.removeEventListener('message', onMessage)
  }, [])

  const closeRoom = () => {
    roomSeq.current++
    setActiveRoom(null)
  }

  const errorMessage = (err) => ({ role: 'error', content: err.message, timestamp: new Date() })

  const handleRevoke = async (share) => {
    if (!window.confirm('이 링크를 끊을까요? 받은 사람은 더 이상 볼 수 없어요.')) return
    try {
      await revokeShare(share.token)
    } catch (err) {
      dispatch({ type: 'noted', message: errorMessage(err) })
    }
    refreshShares()
  }

  // 저장된 메시지를 화면 메시지 모양으로 바꾼다. 사진은 저장하지 않아 장수만 보여 준다.
  const toScreenMessage = (m) => m.role === 'user'
    ? { role: 'user', content: m.content, imageCount: m.image_count, timestamp: m.created_at }
    : { role: 'agent', content: m.content, usedTools: m.used_tools, blocks: m.blocks, timestamp: m.created_at, messageId: m.id }

  // item은 sidebarItems가 만든 항목이다. key가 있으면 화면이 이미 들고 있는 대화다
  // (답을 기다리는 중이거나 아직 못 본 답이 있다). 서버에는 보낸 메시지가 아직 없으니 그대로 연다.
  const openConversation = async (item) => {
    setSidebarOpen(false)
    closeRoom()
    if (item.active) return
    const seq = ++openSeq.current
    if (item.key) {
      setPendingImages([])
      dispatch({ type: 'opened', key: item.key })
      return
    }
    try {
      const conv = await getConversation(item.id)
      if (seq !== openSeq.current) return
      setPendingImages([])
      dispatch({ type: 'loaded', id: item.id, messages: conv.messages.map(toScreenMessage) })
    } catch (err) {
      if (seq === openSeq.current) dispatch({ type: 'noted', message: errorMessage(err) })
    }
  }

  const removeConversation = async (conv) => {
    if (!window.confirm(`"${conv.title}" 대화를 지울까요? 되돌릴 수 없어요.`)) return
    try {
      await deleteConversation(conv.id)
      if (conv.active) setPendingImages([])
      dispatch({ type: 'removed', id: conv.id, key: newChatKey() })
      refreshConversations()
      refreshShares() // 대화를 지우면 그 대화의 링크도 사라진다
    } catch (err) {
      dispatch({ type: 'noted', message: errorMessage(err) })
    }
  }

  useEffect(() => {
    healthCheck().then(setIsConnected)
    const interval = setInterval(() => healthCheck().then(setIsConnected), 30000)
    return () => clearInterval(interval)
  }, [])

  // 사진은 미리 올리지 않고 메시지와 함께 한 번에 보낸다(서버가 바로 각 앱에 넘긴다)
  const handleImageAttach = (files) => {
    const newImages = files.map(file => ({ file, previewUrl: URL.createObjectURL(file) }))
    setPendingImages(prev => [...prev, ...newImages])
  }

  const removeImage = (index) => {
    setPendingImages(prev => {
      const next = [...prev]
      if (next[index]?.previewUrl) URL.revokeObjectURL(next[index].previewUrl)
      next.splice(index, 1)
      return next
    })
  }

  const handleSend = async (text) => {
    if (!canSend(state)) return
    if (!text.trim() && pendingImages.length === 0) return

    // 답은 지금 화면이 아니라 보낸 대화에 붙어야 한다. 보낼 때의 대화를 잡아 둔다.
    const key = state.activeKey
    const conversationId = chat.id
    openSeq.current++

    const files = pendingImages.map(img => img.file)
    const userMsg = {
      role: 'user',
      content: text,
      imagePreviews: pendingImages.map(img => img.previewUrl),
      timestamp: new Date(),
    }

    dispatch({ type: 'sent', key, message: userMsg })
    setPendingImages([])

    try {
      // 이 기기의 구독이 있으면 같이 보낸다. 답이 끝나면 이 기기로만 알림이 온다
      const pushEndpoint = await currentEndpoint()
      const response = await sendMessage(text.trim() || PHOTO_ONLY_QUESTION, files, conversationId, pushEndpoint)
      const agentMsg = {
        role: 'agent',
        content: response.answer || '',
        usedTools: response.used_tools || [],
        blocks: response.blocks || [],
        messageId: response.message_id,
        timestamp: new Date(),
      }
      dispatch({ type: 'replied', key, conversationId: response.conversation_id, message: agentMsg })
      refreshConversations()
    } catch (err) {
      dispatch({ type: 'failed', key, message: errorMessage(err) })
    }
  }

  // 시작 화면 예시: 사진이 필요 없으면 바로 보내고, 필요하면 문장만 넣고 사진 고르는 창을 연다
  const handlePick = (suggestion) => {
    if (suggestion.needsPhoto) {
      inputRef.current?.fill(suggestion.text)
      inputRef.current?.pickImages()
    } else {
      handleSend(suggestion.text)
    }
  }

  // 새 대화. 답을 기다리는 대화는 그대로 두고(사이드바에 남는다) 빈 대화로 옮긴다.
  const handleClear = () => {
    openSeq.current++
    setPendingImages([])
    setSidebarOpen(false)
    closeRoom()
    dispatch({ type: 'started', key: newChatKey() })
  }

  return (
    <div className="layout">
    <Sidebar
      // 방이 열려 있으면 AI 대화는 하나도 '보는 중'이 아니다(누르면 그 대화로 돌아간다)
      conversations={activeRoom
        ? sidebarItems(state, conversations).map(c => ({ ...c, active: false }))
        : sidebarItems(state, conversations)}
      open={sidebarOpen}
      onSelect={openConversation}
      onNew={handleClear}
      onDelete={removeConversation}
      onClose={() => setSidebarOpen(false)}
      shares={shares}
      onRevoke={handleRevoke}
      tab={tab}
      onTab={handleTab}
      people={people}
      onOpenPerson={openPerson}
      activeRoomId={activeRoom?.id ?? null}
    />
    <div className="app">
      <Header isConnected={isConnected} onClear={handleClear} onMenu={() => setSidebarOpen(true)} />

      {activeRoom ? (
        <RoomView key={activeRoom.id} room={activeRoom} commands={commands} onSent={refreshPeople} />
      ) : (<>
        <main className="chat-area">
          {chat.messages.length === 0 && !chat.pending ? (
            <WelcomeScreen onPick={handlePick} />
          ) : (
            // 대화를 바꾸면 메시지 컴포넌트를 새로 만든다(같은 자리의 다른 메시지가 상태를 물려받지 않게)
            <div className="messages-container" key={state.activeKey}>
              {chat.messages.map((msg, i) => (
                <ChatMessage key={i} message={msg} onShare={setShareTarget} />
              ))}

              {chat.pending && (
                <div className="message agent-message">
                  <div className="message-avatar agent-avatar">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M12 2a4 4 0 0 1 4 4v2H8V6a4 4 0 0 1 4-4z"/>
                      <rect x="3" y="8" width="18" height="12" rx="2"/>
                      <circle cx="9" cy="14" r="1.5"/>
                      <circle cx="15" cy="14" r="1.5"/>
                    </svg>
                  </div>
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
              <div ref={messagesEndRef} />
            </div>
          )}
        </main>

        <ChatInput
          ref={inputRef}
          onQuick={handlePick}
          commands={commands}
          onSend={handleSend}
          onImageAttach={handleImageAttach}
          pendingImages={pendingImages}
          onRemoveImage={removeImage}
          disabled={!canSend(state)}
        />
      </>)}
    </div>
    {shareTarget && (
      <ShareDialog messageId={shareTarget} onClose={() => setShareTarget(null)} onCreated={refreshShares} />
    )}
    </div>
  )
}
