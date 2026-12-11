// 화면과 API는 같은 주소(chat.hahamomo.com)에서 나간다. 로컬 개발에서는 vite가 /agent, /health를 8000으로 넘긴다.

export async function sendMessage(question, files = [], conversationId = null) {
  const form = new FormData()
  form.append('question', question)
  if (conversationId) form.append('conversation_id', conversationId)
  for (const file of files) form.append('files', file)

  const res = await fetch('/agent', { method: 'POST', body: form })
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

export async function healthCheck() {
  try {
    const res = await fetch('/health')
    return res.ok
  } catch {
    return false
  }
}
