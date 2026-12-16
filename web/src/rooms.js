// 사람끼리 대화방 화면에서 쓰는 순수 함수. 서버 메시지를 화면 메시지로 바꾸고 받아 온 것을 합친다.

// 새 메시지를 몇 ms마다 받아 올지
export const ROOM_POLL_MS = 3000

// id로 중복을 없애고 id 오름차순으로 돌려준다. 이미 있는 id는 먼저 있던 것을 둔다.
export function mergeMessages(list, incoming) {
  const byId = new Map()
  for (const m of [...list, ...incoming]) {
    if (!byId.has(m.id)) byId.set(m.id, m)
  }
  return [...byId.values()].sort((a, b) => a.id - b.id)
}

// 가장 큰 id. 비어 있으면 null (다음 받아 오기의 after 값).
export function lastId(list) {
  return list.length ? Math.max(...list.map((m) => m.id)) : null
}

// 받아 오기 커서를 GET 응답으로만 앞으로 옮긴다. 보낸 글(POST 응답)의 id로 옮기면
// 그 사이 상대가 쓴 글을 건너뛰게 된다. 커서는 줄어들지 않는다.
export function nextCursor(cursor, fetched) {
  const last = lastId(fetched)
  if (last === null) return cursor
  return cursor === null ? last : Math.max(cursor, last)
}

// 서버 메시지를 화면 메시지로. sender가 null이면 하모하모, mine이면 내 글, 아니면 상대 글.
export function toScreen(m) {
  if (m.sender === null) {
    return {
      role: 'agent',
      label: '하모하모',
      ranBy: m.ran_by_name,
      content: m.content,
      blocks: m.blocks,
      usedTools: m.used_tools,
      timestamp: m.created_at,
    }
  }
  if (m.mine) return { role: 'user', content: m.content, timestamp: m.created_at }
  return { role: 'other', senderName: m.sender_name, content: m.content, timestamp: m.created_at }
}
