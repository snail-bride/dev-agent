// 화면과 API는 같은 주소(chat.hahamomo.com)에서 나간다. 로컬 개발에서는 vite가 /agent, /health를 8000으로 넘긴다.

export async function sendMessage(question, files = [], conversationId = null, pushEndpoint = null) {
  const form = new FormData()
  form.append('question', question)
  if (conversationId) form.append('conversation_id', conversationId)
  // 이 기기의 알림 구독. 있으면 답이 끝났을 때 이 기기로만 알림이 온다
  if (pushEndpoint) form.append('push_endpoint', pushEndpoint)
  for (const file of files) form.append('files', file)

  const res = await fetch('/agent', { method: 'POST', body: form })
  // oauth2-proxy는 /agent에서 세션이 없으면 로그인 페이지로 보내지 않고 401을 준다(--api-route)
  if (res.status === 401) {
    throw new Error('로그인이 만료됐어요. 새로고침해서 다시 로그인해 주세요.')
  }
  if (res.status === 403) {
    throw new Error('이 채팅을 쓸 권한이 없어요. 관리자에게 blur-users 그룹을 요청해 주세요.')
  }
  if (!res.ok) {
    let detail = `요청이 실패했어요 (HTTP ${res.status})`
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') detail = body.detail
    } catch { /* 본문이 JSON이 아니면 기본 문장 */ }
    throw new Error(detail)
  }
  return res.json()
}

async function getJson(url, init) {
  const res = await fetch(url, init)
  if (res.status === 401) throw new Error('로그인이 만료됐어요. 새로고침해서 다시 로그인해 주세요.')
  if (!res.ok) {
    let detail = `요청이 실패했어요 (HTTP ${res.status})`
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') detail = body.detail
    } catch { /* 본문이 JSON이 아니면 기본 문장 */ }
    throw new Error(detail)
  }
  return res.status === 204 ? null : res.json()
}

const postJson = (url, body) =>
  getJson(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

// 대화 기록(기한 없이 저장). 서버가 로그인한 사용자의 것만 돌려준다.
export const listConversations = () => getJson('/conversations')
export const getConversation = (id) => getJson(`/conversations/${encodeURIComponent(id)}`)
export const deleteConversation = (id) => getJson(`/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' })

// 공유 링크(HMO-9). 만들기·목록·끊기는 로그인한 본인 것만, 공개 조회(/api/s)는 로그인 없이.
export const previewShare = (messageId) => postJson('/shares/preview', { message_id: messageId })
export const createShare = (messageId, days) => postJson('/shares', { message_id: messageId, days })
export const listShares = () => getJson('/shares')
export const revokeShare = (token) => getJson(`/shares/${encodeURIComponent(token)}`, { method: 'DELETE' })

// 404는 끊김·만료·없음을 구분하지 않는다. null이면 "만료됐어요"를 보여 준다.
export async function getShared(token) {
  const res = await fetch(`/api/s/${encodeURIComponent(token)}`)
  if (res.status === 404) return null
  if (!res.ok) throw new Error(`불러오지 못했어요 (HTTP ${res.status})`)
  return res.json()
}

// 사람끼리 대화(가족). 로그인한 사람 기준으로 서버가 멤버 여부를 확인한다.
export const listPeople = () => getJson('/people')
export const openRoom = (email) => postJson('/rooms', { with: email })
// active: 쓰는 중(포커스 + 최근 60초 안의 입력). 이때 받아 간 글은 서버가 알림을 보내지 않는다
export function getRoomMessages(id, after = null, active = false) {
  const q = new URLSearchParams()
  if (after !== null) q.set('after', after)
  if (active) q.set('active', '1')
  const qs = q.toString()
  return getJson(`/rooms/${encodeURIComponent(id)}/messages${qs ? `?${qs}` : ''}`)
}
export const sendRoomMessage = (id, text) => postJson(`/rooms/${encodeURIComponent(id)}/messages`, { text })

export async function fetchCommands() {
  try {
    const res = await fetch('/commands')
    return res.ok ? res.json() : []
  } catch {
    return []
  }
}

export async function healthCheck() {
  try {
    const res = await fetch('/health')
    return res.ok
  } catch {
    return false
  }
}

// 알림(Web Push). 주인은 서버가 로그인한 사람으로 정한다.
export const getPushConfig = () => getJson('/push/config')
export const savePushSubscription = (sub) => postJson('/push/subscriptions', sub)
export const getPushPrefs = () => getJson('/push/prefs')
export const putPushPrefs = (prefs) =>
  getJson('/push/prefs', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(prefs) })
