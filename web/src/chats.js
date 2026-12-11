// 화면이 들고 있는 대화들의 상태. 응답을 기다리는 것은 앱 전체가 아니라 대화 하나다.
//
// 대화는 화면 키(key)로 가리킨다. 새 대화는 서버가 첫 답을 줄 때까지 id가 없어서, 서버 id만으로는
// "이 답이 어느 대화 것인지"를 알 수 없다. 서버에서 불러온 대화는 id를 그대로 키로 쓴다.
//
// 메모리에는 지금 보는 대화와, 응답을 기다리거나 아직 못 본 답이 있는 대화만 둔다.
// 나머지는 서버에 저장돼 있으니 다시 열 때 불러온다.

const TITLE_LIMIT = 40 // 서버 make_title과 같은 길이

let seq = 0
export const newChatKey = () => `local-${Date.now()}-${++seq}`

const emptyChat = () => ({ id: null, messages: [], pending: false, unread: false })

export function initialState(key = newChatKey()) {
  return { activeKey: key, chats: { [key]: emptyChat() } }
}

export const activeChat = (state) => state.chats[state.activeKey]

// 보낼 수 있는지. 지금은 보고 있는 대화가 답을 기다리는 동안만 막는다(다른 대화는 따로 보낼 수 있다).
// 동시에 나가는 요청 수를 줄이고 싶으면 여기서 정한다. 예: 기다리는 대화가 2개 이상이면 막기.
export function canSend(state) {
  return !activeChat(state).pending
}

// 보는 대화를 바꾼다. 떠나는 대화는 기다리는 중이 아니면 버린다(이미 봤고, 서버에 있다).
function switchTo(state, key, chat) {
  const chats = { ...state.chats, [key]: chat }
  const left = state.activeKey
  if (left !== key && !chats[left]?.pending) delete chats[left]
  return { activeKey: key, chats }
}

// 요청이 끝났을 때(답 또는 오류). 그사이 대화가 지워졌으면 아무것도 하지 않는다.
function settle(state, key, message, id) {
  const chat = state.chats[key]
  if (!chat) return state
  return {
    ...state,
    chats: {
      ...state.chats,
      [key]: {
        ...chat,
        id: id ?? chat.id,
        messages: [...chat.messages, message],
        pending: false,
        unread: key !== state.activeKey,
      },
    },
  }
}

export function reducer(state, action) {
  switch (action.type) {
    case 'sent': {
      const chat = state.chats[action.key]
      if (!chat) return state
      return {
        ...state,
        chats: { ...state.chats, [action.key]: { ...chat, messages: [...chat.messages, action.message], pending: true } },
      }
    }
    case 'replied':
      return settle(state, action.key, action.message, action.conversationId)
    case 'failed':
      return settle(state, action.key, action.message)
    case 'started':
      return switchTo(state, action.key, emptyChat())
    case 'opened': {
      const chat = state.chats[action.key]
      return chat ? switchTo(state, action.key, { ...chat, unread: false }) : state
    }
    case 'loaded': {
      // 같은 서버 대화를 다른 키로 들고 있었다면 새로 불러온 것으로 바꾼다
      const chats = Object.fromEntries(Object.entries(state.chats).filter(([, c]) => c.id !== action.id))
      return switchTo({ ...state, chats }, action.id, { ...emptyChat(), id: action.id, messages: action.messages })
    }
    case 'noted': {
      // 요청과 상관없는 오류(대화 열기·지우기 실패)는 보고 있는 대화에 보여 준다
      const chat = activeChat(state)
      return {
        ...state,
        chats: { ...state.chats, [state.activeKey]: { ...chat, messages: [...chat.messages, action.message] } },
      }
    }
    case 'removed': {
      const wasActive = activeChat(state).id === action.id
      const chats = Object.fromEntries(Object.entries(state.chats).filter(([, c]) => c.id !== action.id))
      return wasActive ? { activeKey: action.key, chats: { ...chats, [action.key]: emptyChat() } } : { ...state, chats }
    }
    default:
      return state
  }
}

function localTitle(chat) {
  const first = chat.messages.find(m => m.role === 'user')
  const title = (first?.content || '').split(/\s+/).filter(Boolean).join(' ') || '사진'
  return title.length <= TITLE_LIMIT ? title : title.slice(0, TITLE_LIMIT) + '…'
}

// 사이드바에 보여 줄 목록. 서버 목록에, 서버 목록에 아직 없는 대화(첫 답을 기다리거나, 첫 요청이 실패했거나,
// 방금 첫 답을 받아 목록을 다시 받기 전인 것)를 맨 위에 더하고, 대화마다 기다리는 중·읽지 않음·보는 중을 표시한다.
export function sidebarItems(state, conversations) {
  const entries = Object.entries(state.chats)
  const listed = new Set(conversations.map(c => c.id))
  const item = (key, chat, base) => ({
    ...base,
    key,
    pending: !!chat?.pending,
    unread: !!chat?.unread,
    active: key === state.activeKey,
  })

  const unsaved = entries
    .filter(([, c]) => !listed.has(c.id) && (c.pending || c.unread))
    .map(([key, c]) => item(key, c, { id: c.id, title: localTitle(c), updated_at: c.messages.at(-1).timestamp }))
    .reverse() // 나중에 보낸 것이 위로

  const saved = conversations.map(conv => {
    const [key, chat] = entries.find(([, c]) => c.id === conv.id) || [null, null]
    return item(key, chat, conv)
  })

  return [...unsaved, ...saved]
}
