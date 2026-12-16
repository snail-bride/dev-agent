import test from 'node:test'
import assert from 'node:assert/strict'
import { mergeMessages, lastId, nextCursor, toScreen, ROOM_POLL_MS } from './rooms.js'

test('합칠 때 id로 중복을 없애고 id 오름차순으로 둔다', () => {
  const merged = mergeMessages([{ id: 1 }, { id: 3 }], [{ id: 3 }, { id: 2 }])
  assert.deepEqual(merged.map((m) => m.id), [1, 2, 3])
})

test('이미 있는 id는 원래 메시지를 그대로 둔다', () => {
  const merged = mergeMessages([{ id: 1, content: '처음' }], [{ id: 1, content: '다시' }])
  assert.equal(merged.length, 1)
  assert.equal(merged[0].content, '처음')
})

test('마지막 id: 비어 있으면 null, 아니면 가장 큰 id', () => {
  assert.equal(lastId([]), null)
  assert.equal(lastId([{ id: 4 }, { id: 9 }]), 9)
})

test('하모하모 메시지는 agent로, 누가 시켰는지와 도구를 함께 담는다', () => {
  const s = toScreen({
    id: 5, sender: null, sender_name: '하모하모', mine: false, content: '거실 23도',
    blocks: [{ type: 'text' }], used_tools: ['sensor'], ran_by: 'a@x.com', ran_by_name: '아빠',
    created_at: '2026-12-16T10:00:00',
  })
  assert.equal(s.role, 'agent')
  assert.equal(s.label, '하모하모')
  assert.equal(s.ranBy, '아빠')
  assert.deepEqual(s.usedTools, ['sensor'])
  assert.deepEqual(s.blocks, [{ type: 'text' }])
  assert.equal(s.timestamp, '2026-12-16T10:00:00')
})

test('내 글은 user, 상대 글은 other(보낸 사람 이름 포함)', () => {
  const mine = toScreen({ sender: 'a@x.com', sender_name: '아빠', mine: true, content: '안녕', created_at: 't' })
  assert.equal(mine.role, 'user')
  assert.equal(mine.content, '안녕')
  assert.equal(mine.senderName, undefined)

  const other = toScreen({ sender: 'b@x.com', sender_name: '엄마', mine: false, content: '응', created_at: 't' })
  assert.equal(other.role, 'other')
  assert.equal(other.senderName, '엄마')
  assert.equal(other.label, undefined)
})

test('받아 오기 간격은 3초', () => {
  assert.equal(ROOM_POLL_MS, 3000)
})

test('보낸 글의 id는 받아 오기 커서를 옮기지 않는다', () => {
  // 커서 10, 화면에는 10이 있고 내가 보낸 12가 붙었다. 그 사이 상대가 11을 썼다.
  let cursor = 10
  let screen = mergeMessages([{ id: 10 }], [{ id: 12 }])
  // 다음 받아 오기는 after=cursor(10)로 가서 11, 12를 받는다
  assert.equal(cursor, 10)
  const fetched = [{ id: 11 }, { id: 12 }]
  screen = mergeMessages(screen, fetched)
  cursor = nextCursor(cursor, fetched)
  assert.deepEqual(screen.map((m) => m.id), [10, 11, 12])
  assert.equal(cursor, 12)
})

test('커서: 받아 온 것이 없으면 그대로, 처음(null)이면 받아 온 마지막 id', () => {
  assert.equal(nextCursor(10, []), 10)
  assert.equal(nextCursor(null, []), null)
  assert.equal(nextCursor(null, [{ id: 3 }, { id: 5 }]), 5)
  assert.equal(nextCursor(7, [{ id: 5 }]), 7)
})
