import { useState, useRef, useEffect, useCallback } from 'react'
import { sendMessage, healthCheck, fetchCommands, listConversations, getConversation, deleteConversation, listShares, revokeShare } from './api'
import Sidebar from './components/Sidebar'
import ChatMessage from './components/ChatMessage'
import ChatInput from './components/ChatInput'
import Header from './components/Header'
import WelcomeScreen from './components/WelcomeScreen'
import ShareDialog from './components/ShareDialog'
import './App.css'

// 사진만 보내고 글을 안 쓴 경우. 에이전트가 무엇을 할지 되묻는다.
const PHOTO_ONLY_QUESTION = '사진을 보냈어요'

export default function App() {
  const [messages, setMessages] = useState([])
  const [isLoading, setIsLoading] = useState(false)
  const [isConnected, setIsConnected] = useState(null)
  const [pendingImages, setPendingImages] = useState([])
  // 서버가 준 대화 id. 다음 메시지에 실어 보내야 대화가 이어진다.
  const [conversationId, setConversationId] = useState(null)
  const messagesEndRef = useRef(null)
  const inputRef = useRef(null)
  const [commands, setCommands] = useState([])
  const [conversations, setConversations] = useState([])
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [shares, setShares] = useState([])
  // 공유 창을 연 답의 message_id. null이면 닫혀 있다.
  const [shareTarget, setShareTarget] = useState(null)

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [])

  useEffect(() => { scrollToBottom() }, [messages, isLoading, scrollToBottom])

  useEffect(() => { fetchCommands().then(setCommands) }, [])

  const refreshConversations = useCallback(() => {
    listConversations().then(setConversations).catch(() => {})
  }, [])
  useEffect(() => { refreshConversations() }, [refreshConversations])

  const refreshShares = useCallback(() => {
    listShares().then(setShares).catch(() => {})
  }, [])
  useEffect(() => { refreshShares() }, [refreshShares])

  const handleRevoke = async (share) => {
    if (!window.confirm('이 링크를 끊을까요? 받은 사람은 더 이상 볼 수 없어요.')) return
    try {
      await revokeShare(share.token)
    } catch (err) {
      setMessages(prev => [...prev, { role: 'error', content: err.message, timestamp: new Date() }])
    }
    refreshShares()
  }

  // 저장된 메시지를 화면 메시지 모양으로 바꾼다. 사진은 저장하지 않아 장수만 보여 준다.
  const toScreenMessage = (m) => m.role === 'user'
    ? { role: 'user', content: m.content, imageCount: m.image_count, timestamp: m.created_at }
    : { role: 'agent', content: m.content, usedTools: m.used_tools, blocks: m.blocks, timestamp: m.created_at, messageId: m.id }

  const openConversation = async (id) => {
    setSidebarOpen(false)
    if (id === conversationId || isLoading) return
    try {
      const conv = await getConversation(id)
      setMessages(conv.messages.map(toScreenMessage))
      setConversationId(id)
      setPendingImages([])
    } catch (err) {
      setMessages(prev => [...prev, { role: 'error', content: err.message, timestamp: new Date() }])
    }
  }

  const removeConversation = async (conv) => {
    if (!window.confirm(`"${conv.title}" 대화를 지울까요? 되돌릴 수 없어요.`)) return
    try {
      await deleteConversation(conv.id)
      if (conv.id === conversationId) handleClear()
      refreshConversations()
      refreshShares() // 대화를 지우면 그 대화의 링크도 사라진다
    } catch (err) {
      setMessages(prev => [...prev, { role: 'error', content: err.message, timestamp: new Date() }])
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
    if (!text.trim() && pendingImages.length === 0) return

    const files = pendingImages.map(img => img.file)
    const userMsg = {
      role: 'user',
      content: text,
      imagePreviews: pendingImages.map(img => img.previewUrl),
      timestamp: new Date(),
    }

    setMessages(prev => [...prev, userMsg])
    setPendingImages([])
    setIsLoading(true)

    try {
      const response = await sendMessage(text.trim() || PHOTO_ONLY_QUESTION, files, conversationId)
      setConversationId(response.conversation_id)
      refreshConversations()
      const agentMsg = {
        role: 'agent',
        content: response.answer || '',
        usedTools: response.used_tools || [],
        blocks: response.blocks || [],
        messageId: response.message_id,
        timestamp: new Date(),
      }
      setMessages(prev => [...prev, agentMsg])
    } catch (err) {
      setMessages(prev => [...prev, { role: 'error', content: err.message, timestamp: new Date() }])
    } finally {
      setIsLoading(false)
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

  const handleClear = () => {
    setMessages([])
    setPendingImages([])
    setConversationId(null)
    setSidebarOpen(false)
  }

  return (
    <div className="layout">
    <Sidebar
      conversations={conversations}
      activeId={conversationId}
      open={sidebarOpen}
      onSelect={openConversation}
      onNew={handleClear}
      onDelete={removeConversation}
      onClose={() => setSidebarOpen(false)}
      shares={shares}
      onRevoke={handleRevoke}
    />
    <div className="app">
      <Header isConnected={isConnected} onClear={handleClear} onMenu={() => setSidebarOpen(true)} />

      <main className="chat-area">
        {messages.length === 0 && !isLoading ? (
          <WelcomeScreen onPick={handlePick} />
        ) : (
          <div className="messages-container">
            {messages.map((msg, i) => (
              <ChatMessage key={i} message={msg} onShare={setShareTarget} />
            ))}

            {isLoading && (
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
        disabled={isLoading}
      />
    </div>
    {shareTarget && (
      <ShareDialog messageId={shareTarget} onClose={() => setShareTarget(null)} onCreated={refreshShares} />
    )}
    </div>
  )
}
