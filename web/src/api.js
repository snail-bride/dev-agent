// 화면과 API는 같은 주소(chat.hahamomo.com)에서 나간다. 로컬 개발에서는 vite가 /agent, /health를 8000으로 넘긴다.

export async function sendMessage(question, files = [], conversationId = null) {
  const form = new FormData()
  form.append('question', question)
  if (conversationId) form.append('conversation_id', conversationId)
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
  if (!res.ok) throw new Error(`요청이 실패했어요 (HTTP ${res.status})`)
  return res.status === 204 ? null : res.json()
}

// 대화 기록(기한 없이 저장). 서버가 로그인한 사용자의 것만 돌려준다.
export const listConversations = () => getJson('/conversations')
export const getConversation = (id) => getJson(`/conversations/${encodeURIComponent(id)}`)
export const deleteConversation = (id) => getJson(`/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' })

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
