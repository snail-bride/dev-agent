import { test } from 'node:test'
import assert from 'node:assert/strict'
import { openTarget, viewing, isActive, urlFor, ACTIVE_MS, urlBase64ToUint8Array } from './push.js'

test('openTarget: 주소의 ?c=, ?room=', () => {
  assert.deepEqual(openTarget('?c=abc_-1'), { type: 'conversation', id: 'abc_-1' })
  assert.deepEqual(openTarget('?room=r1'), { type: 'room', id: 'r1' })
  assert.equal(openTarget(''), null)
  assert.equal(openTarget('?c='), null)
  assert.equal(openTarget('?c=../x'), null)
})

test('viewing: 방이 먼저, id 있는 대화, 기다리는 새 대화, 빈 새 대화', () => {
  assert.deepEqual(viewing({ chatId: 'c1', pending: false, roomId: 'r1' }), { type: 'room', id: 'r1' })
  assert.deepEqual(viewing({ chatId: 'c1', pending: true, roomId: null }), { type: 'conversation', id: 'c1' })
  assert.deepEqual(viewing({ chatId: null, pending: true, roomId: null }), { type: 'new' })
  assert.deepEqual(viewing({ chatId: null, pending: false, roomId: null }), { type: 'none' })
})

test('isActive: 포커스가 있고 60초 안에 입력이 있었을 때만', () => {
  assert.equal(ACTIVE_MS, 60000)
  assert.equal(isActive({ hasFocus: false, lastInputAt: 1000, now: 1000 }), false)
  assert.equal(isActive({ hasFocus: true, lastInputAt: 0, now: 59000 }), true)
  assert.equal(isActive({ hasFocus: true, lastInputAt: 0, now: 61000 }), false)
  assert.equal(isActive({ hasFocus: true, lastInputAt: null, now: 1 }), false)
})

test('urlFor: 새로 고침 때 같은 화면을 여는 주소', () => {
  assert.equal(urlFor({ type: 'conversation', id: 'c 1' }), '/?c=c%201')
  assert.equal(urlFor({ type: 'room', id: 'r1' }), '/?room=r1')
  assert.equal(urlFor({ type: 'new' }), '/')
  assert.equal(urlFor({ type: 'none' }), '/')
})

test('urlBase64ToUint8Array: VAPID 공개 키를 바이트로', () => {
  assert.deepEqual([...urlBase64ToUint8Array('AQID_-8')], [1, 2, 3, 255, 239])
})

test('sameKey: 구독을 만든 VAPID 키가 지금 서버 키와 같은지', async () => {
  const { sameKey } = await import('./push.js')
  const bytes = Uint8Array.from([1, 2, 3, 255, 239])
  assert.equal(sameKey(bytes.buffer, 'AQID_-8'), true)
  assert.equal(sameKey(bytes.buffer, 'AQIE_-8'), false)
  assert.equal(sameKey(null, 'AQID_-8'), false)
})
