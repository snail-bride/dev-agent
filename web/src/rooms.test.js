import test from 'node:test'
import assert from 'node:assert/strict'
import { mergeMessages, lastId, toScreen, ROOM_POLL_MS } from './rooms.js'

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
