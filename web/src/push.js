// 알림(Web Push)과 "지금 무엇을 보고 있나". 순수 함수는 push.test.js가 확인한다.
import { getPushConfig, savePushSubscription } from './api.js'

// 가족 채팅에서 "쓰는 중"으로 보는 시간: 창에 포커스가 있고 최근 이만큼 안에 입력이 있었다
export const ACTIVE_MS = 60000

const SAFE_ID = /^[A-Za-z0-9_-]{1,64}$/

// 알림을 눌러 연 주소: /?c=<대화 id>는 그 AI 대화, /?room=<방 id>는 그 사람 방
export function openTarget(search) {
  const q = new URLSearchParams(search)
  const c = q.get('c')
  if (c && SAFE_ID.test(c)) return { type: 'conversation', id: c }
  const room = q.get('room')
  if (room && SAFE_ID.test(room)) return { type: 'room', id: room }
  return null
}

// 서비스 워커가 물으면 답하는 값. new는 id가 없고 첫 답을 기다리는 새 대화일 때만이다.
export function viewing({ chatId, pending, roomId }) {
  if (roomId) return { type: 'room', id: roomId }
  if (chatId) return { type: 'conversation', id: chatId }
  return pending ? { type: 'new' } : { type: 'none' }
}

export function isActive({ hasFocus, lastInputAt, now }) {
  return Boolean(hasFocus) && lastInputAt !== null && lastInputAt !== undefined && now - lastInputAt <= ACTIVE_MS
}

// 보는 곳이 바뀌면 replaceState로 맞출 주소. 새로 고침 때 같은 화면을 다시 여는 용도로만 쓴다.
export function urlFor(view) {
  if (view.type === 'conversation') return `/?c=${encodeURIComponent(view.id)}`
  if (view.type === 'room') return `/?room=${encodeURIComponent(view.id)}`
  return '/'
}

export function urlBase64ToUint8Array(base64) {
  const padded = (base64 + '='.repeat((4 - (base64.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/')
  return Uint8Array.from(atob(padded), (ch) => ch.charCodeAt(0))
}

// 구독을 만든 VAPID 공개 키(subscription.options.applicationServerKey)가 지금 서버 키와 같은지
export function sameKey(buffer, base64) {
  if (!buffer || !base64) return false
  const a = new Uint8Array(buffer)
  const b = urlBase64ToUint8Array(base64)
  return a.length === b.length && a.every((v, i) => v === b[i])
}

export const pushSupported = () =>
  typeof navigator !== 'undefined' && 'serviceWorker' in navigator && typeof window !== 'undefined' &&
  'PushManager' in window && 'Notification' in window

// 이 기기의 구독 endpoint(없으면 null). /agent에 같이 보내 답 완료 알림을 이 기기로만 받는다.
export async function currentEndpoint() {
  if (!pushSupported()) return null
  try {
    const reg = await navigator.serviceWorker.getRegistration()
    const sub = await reg?.pushManager.getSubscription()
    return sub?.endpoint ?? null
  } catch {
    return null
  }
}

// 구독을 지금 서버 키로 맞추고(다르면 지우고 새로) 서버에 등록한다(같은 endpoint면 주인이 지금 로그인한 사람으로 바뀐다).
async function registerWith(reg, config) {
  let sub = await reg.pushManager.getSubscription()
  if (sub && !sameKey(sub.options?.applicationServerKey, config.public_key)) {
    await sub.unsubscribe()
    sub = null
  }
  if (!sub) {
    sub = await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(config.public_key),
    })
  }
  const json = sub.toJSON()
  await savePushSubscription({ endpoint: json.endpoint, keys: json.keys })
  return json.endpoint
}

// [이 기기에서 알림 켜기]: 권한을 묻고 구독해 서버에 등록한다. 등록한 endpoint를 돌려준다.
export async function enablePush() {
  if (!pushSupported()) throw new Error('이 브라우저는 알림을 받을 수 없어요')
  const config = await getPushConfig()
  if (!config.enabled) throw new Error('지금은 알림을 쓸 수 없어요')
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') throw new Error('브라우저 설정에서 알림을 허용해 주세요')
  const reg = await navigator.serviceWorker.getRegistration()
  if (!reg) throw new Error('알림을 준비하지 못했어요. 새로고침한 뒤 다시 눌러 주세요')
  return registerWith(reg, config)
}

// 앱이 뜰 때와 알림 설정을 열 때: 이미 켠 기기면 서버에 다시 등록한다(다른 계정으로 로그인, 서버가 구독을 잃음,
// VAPID 키가 바뀜을 화면 조작 없이 바로잡는다). 등록에 성공하면 endpoint, 켜지 않은 기기거나 실패하면 null.
export async function syncPush() {
  if (!pushSupported() || Notification.permission !== 'granted') return null
  try {
    const reg = await navigator.serviceWorker.getRegistration()
    if (!reg || !(await reg.pushManager.getSubscription())) return null
    const config = await getPushConfig()
    if (!config.enabled) return null
    return await registerWith(reg, config)
  } catch {
    return null
  }
}
