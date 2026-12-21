import { test } from 'node:test'
import assert from 'node:assert/strict'
import '../public/push-filter.js'

const { shouldShow, ASK_TIMEOUT_MS } = globalThis.hamoPush

const answer = { kind: 'answer', tag: 'c1' }
const room = { kind: 'room', tag: 'r1' }
const card = { kind: 'card', tag: 'card-1' }

test('답 완료: 그 대화를 보고 있거나 첫 답을 기다리는 새 대화면 띄우지 않는다', () => {
  assert.equal(shouldShow(answer, [{ type: 'conversation', id: 'c1' }]), false)
  assert.equal(shouldShow(answer, [{ type: 'new' }]), false)
  assert.equal(shouldShow(answer, [{ type: 'conversation', id: 'c2' }]), true)
  assert.equal(shouldShow(answer, [{ type: 'none' }]), true)
  assert.equal(shouldShow(answer, [{ type: 'room', id: 'c1' }]), true)
})

test('답이 없는 창(1초 안에 답 없음)과 창이 없을 때는 띄운다', () => {
  assert.equal(shouldShow(answer, [null]), true)
  assert.equal(shouldShow(answer, []), true)
  assert.equal(shouldShow(room, [null, { type: 'none' }]), true)
})

test('가족 채팅: 그 방을 보고 있는 창이 하나라도 있으면 띄우지 않는다', () => {
  assert.equal(shouldShow(room, [{ type: 'none' }, { type: 'room', id: 'r1' }]), false)
  assert.equal(shouldShow(room, [{ type: 'room', id: 'r2' }]), true)
  assert.equal(shouldShow(room, [{ type: 'new' }]), true)
})

test('카드 결제는 늘 띄운다', () => {
  assert.equal(shouldShow(card, [{ type: 'conversation', id: 'card-1' }, { type: 'new' }]), true)
})

test('묻기 시간 제한은 1초', () => {
  assert.equal(ASK_TIMEOUT_MS, 1000)
})

test('보이는 창에 묻다가 오류가 나면 창이 없는 것으로 본다(알림을 띄운다)', async () => {
  const { repliesOrEmpty } = globalThis.hamoPush
  assert.deepEqual(await repliesOrEmpty(async () => { throw new Error('x') }), [])
  assert.deepEqual(await repliesOrEmpty(async () => [{ type: 'none' }]), [{ type: 'none' }])
})
