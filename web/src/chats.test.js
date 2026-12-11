import test from 'node:test'
import assert from 'node:assert/strict'
import { initialState, reducer, activeChat, canSend, sidebarItems } from './chats.js'

const user = (content) => ({ role: 'user', content, timestamp: new Date(0) })
const agent = (content) => ({ role: 'agent', content, timestamp: new Date(0) })
const error = (content) => ({ role: 'error', content, timestamp: new Date(0) })

const run = (state, ...actions) => actions.reduce(reducer, state)

test('응답을 기다리는 중에 새 대화를 열면 새 대화는 비어 있고 바로 쓸 수 있다', () => {
  const start = initialState('a')
  const state = run(start,
    { type: 'sent', key: 'a', message: user('온습도 알려 줘') },
    { type: 'started', key: 'b' })

  assert.equal(state.activeKey, 'b')
  assert.deepEqual(activeChat(state).messages, [])
  assert.equal(activeChat(state).pending, false)
  assert.equal(canSend(state), true)
  assert.equal(state.chats.a.pending, true)
})

test('늦게 온 답은 보낸 대화에 붙고, 지금 보는 대화는 건드리지 않는다', () => {
  const state = run(initialState('a'),
    { type: 'sent', key: 'a', message: user('온습도 알려 줘') },
    { type: 'started', key: 'b' },
    { type: 'replied', key: 'a', conversationId: 'srv-1', message: agent('거실 23도') })

  assert.equal(state.activeKey, 'b')
  assert.equal(activeChat(state).id, null)
  assert.deepEqual(activeChat(state).messages, [])
  assert.deepEqual(state.chats.a.messages.map(m => m.content), ['온습도 알려 줘', '거실 23도'])
  assert.equal(state.chats.a.id, 'srv-1')
  assert.equal(state.chats.a.pending, false)
  assert.equal(state.chats.a.unread, true)
})

test('보고 있는 대화에 답이 오면 읽지 않음 표시를 하지 않는다', () => {
  const state = run(initialState('a'),
    { type: 'sent', key: 'a', message: user('안녕') },
    { type: 'replied', key: 'a', conversationId: 'srv-1', message: agent('안녕하세요') })

  assert.equal(activeChat(state).unread, false)
  assert.equal(canSend(state), true)
})

test('대화 두 개가 동시에 응답을 기다릴 수 있다', () => {
  const state = run(initialState('a'),
    { type: 'sent', key: 'a', message: user('첫째') },
    { type: 'started', key: 'b' },
    { type: 'sent', key: 'b', message: user('둘째') })

  assert.equal(state.chats.a.pending, true)
  assert.equal(state.chats.b.pending, true)
  assert.equal(canSend(state), false) // 보고 있는 대화가 기다리는 중이다
})

test('떠난 대화는 기다리는 중이 아니면 메모리에서 지운다', () => {
  const idle = run(initialState('a'), { type: 'started', key: 'b' })
  assert.deepEqual(Object.keys(idle.chats), ['b'])

  const pending = run(initialState('a'),
    { type: 'sent', key: 'a', message: user('질문') },
    { type: 'started', key: 'b' })
  assert.deepEqual(Object.keys(pending.chats).sort(), ['a', 'b'])
})

test('다른 대화를 보는 동안 실패하면 오류를 남겨 두고, 열면 읽음이 된다', () => {
  const away = run(initialState('a'),
    { type: 'sent', key: 'a', message: user('질문') },
    { type: 'started', key: 'b' },
    { type: 'failed', key: 'a', message: error('AI 응답을 받지 못했어요') })

  assert.equal(away.chats.a.unread, true)
  assert.equal(away.chats.a.messages.at(-1).role, 'error')

  const back = run(away, { type: 'opened', key: 'a' })
  assert.equal(back.activeKey, 'a')
  assert.equal(activeChat(back).unread, false)
  assert.equal(back.chats.b, undefined)
})

test('서버에서 불러온 대화가 보는 대화가 된다', () => {
  const state = run(initialState('a'),
    { type: 'loaded', id: 'srv-9', messages: [user('옛 질문'), agent('옛 답')] })

  assert.equal(activeChat(state).id, 'srv-9')
  assert.equal(activeChat(state).messages.length, 2)
  assert.deepEqual(Object.keys(state.chats), [state.activeKey])
})

test('지금은 없는 대화에 온 답은 버린다', () => {
  const start = run(initialState('a'), { type: 'started', key: 'b' })
  const state = run(start, { type: 'replied', key: 'a', conversationId: 'srv-1', message: agent('늦은 답') })
  assert.deepEqual(state, start)
})

test('보고 있는 대화를 지우면 새 대화로 바뀐다', () => {
  const state = run(initialState('a'),
    { type: 'loaded', id: 'srv-9', messages: [user('옛 질문')] },
    { type: 'removed', id: 'srv-9', key: 'c' })

  assert.equal(state.activeKey, 'c')
  assert.deepEqual(activeChat(state).messages, [])
  assert.deepEqual(Object.keys(state.chats), ['c'])
})

test('사이드바: 아직 서버 id가 없는 대화도 목록 맨 위에 보이고, 기다리는 대화를 표시한다', () => {
  const state = run(initialState('a'),
    { type: 'sent', key: 'a', message: user('  새   질문  ') },
    { type: 'started', key: 'b' },
    { type: 'loaded', id: 'srv-2', messages: [user('옛 질문')] },
    { type: 'sent', key: 'srv-2', message: user('이어서') },
    { type: 'started', key: 'c' })
  const server = [
    { id: 'srv-1', title: '다른 대화', updated_at: '2026-12-10T00:00:00Z' },
    { id: 'srv-2', title: '옛 질문', updated_at: '2026-12-09T00:00:00Z' },
  ]

  const items = sidebarItems(state, server)

  assert.deepEqual(items.map(i => i.title), ['새 질문', '다른 대화', '옛 질문'])
  assert.deepEqual(items.map(i => i.pending), [true, false, true])
  assert.deepEqual(items.map(i => i.key), ['a', null, 'srv-2'])
  assert.deepEqual(items.map(i => i.id), [null, 'srv-1', 'srv-2'])
  assert.equal(items.some(i => i.active), false) // 보는 대화 c는 빈 새 대화라 목록에 없다
})

test('사이드바: 첫 답을 받았지만 서버 목록을 다시 받기 전인 대화도 사라지지 않는다', () => {
  const state = run(initialState('a'),
    { type: 'sent', key: 'a', message: user('새 질문') },
    { type: 'started', key: 'b' },
    { type: 'replied', key: 'a', conversationId: 'srv-1', message: agent('답') })

  const before = sidebarItems(state, [])
  assert.deepEqual(before.map(i => [i.key, i.id, i.unread]), [['a', 'srv-1', true]])

  const after = sidebarItems(state, [{ id: 'srv-1', title: '새 질문', updated_at: '2026-12-10T00:00:00Z' }])
  assert.deepEqual(after.map(i => [i.key, i.id, i.unread]), [['a', 'srv-1', true]])
})

test('사이드바: 보고 있는 대화와 읽지 않은 답을 표시한다', () => {
  const state = run(initialState('a'),
    { type: 'loaded', id: 'srv-1', messages: [user('질문')] },
    { type: 'sent', key: 'srv-1', message: user('이어서') },
    { type: 'loaded', id: 'srv-2', messages: [user('다른 질문')] },
    { type: 'replied', key: 'srv-1', conversationId: 'srv-1', message: agent('답') })
  const server = [
    { id: 'srv-1', title: '질문', updated_at: '2026-12-10T00:00:00Z' },
    { id: 'srv-2', title: '다른 질문', updated_at: '2026-12-09T00:00:00Z' },
  ]

  const [first, second] = sidebarItems(state, server)

  assert.equal(first.unread, true)
  assert.equal(first.active, false)
  assert.equal(second.active, true)
  assert.equal(second.unread, false)
})
