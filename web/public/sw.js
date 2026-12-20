// 하모하모 서비스 워커: 홈 화면 설치와 알림(Web Push)만 맡는다.
//
// fetch 핸들러는 일부러 두지 않는다. 모든 요청이 그대로 네트워크(oauth2-proxy)로 가서
// 오래된 화면이나 다른 사람의 응답이 캐시에서 나올 일이 없다. Chrome은 fetch 핸들러 없이도
// 설치(WebAPK)를 허용한다. 오프라인 화면이 필요해지면 그때 화면 파일만 캐시한다.

importScripts('/push-filter.js')

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

// 보이는 창 하나에 "지금 무엇을 보고 있나"를 묻는다. 1초 안에 답이 없으면 null(옛 화면, 멈춘 화면).
function ask(client) {
  return new Promise((resolve) => {
    const channel = new MessageChannel()
    const timer = setTimeout(() => resolve(null), self.hamoPush.ASK_TIMEOUT_MS)
    channel.port1.onmessage = (e) => {
      clearTimeout(timer)
      resolve(e.data || null)
    }
    try {
      client.postMessage({ type: 'hamo-viewing?' }, [channel.port2])
    } catch {
      clearTimeout(timer)
      resolve(null)
    }
  })
}

async function visibleReplies() {
  const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
  const visible = windows.filter((w) => w.visibilityState === 'visible')
  return Promise.all(visible.map(ask))
}

// 서버(pywebpush)가 보내는 내용: { kind, title, body, url, tag }
// url은 알림을 눌렀을 때 열 주소(/?c=<대화>, /?room=<방>, /). tag가 같으면 새 알림이 이전 알림을 덮는다.
self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    data = { body: event.data?.text() }
  }
  event.waitUntil((async () => {
    if (!self.hamoPush.shouldShow(data, await self.hamoPush.repliesOrEmpty(visibleReplies))) return
    await self.registration.showNotification(data.title || '하모하모', {
      body: data.body || '',
      icon: '/icons/icon-192.png',
      badge: '/icons/icon-192.png',
      tag: data.tag,
      renotify: Boolean(data.tag),
      data: { url: data.url || '/' },
    })
  })())
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = new URL(event.notification.data?.url || '/', self.location.origin).href
  event.waitUntil(openFromNotification(url))
})

// 하모하모 창이 이미 열려 있으면 그 창을 앞으로 가져와 알림의 주소로 옮긴다(창이 여러 개 쌓이지 않게).
// 없으면 새 창을 연다. navigate가 안 되는 창(이 워커가 아직 제어하지 않는 창)이면 새 창으로 연다.
async function openFromNotification(url) {
  const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
  const existing = windows.find((w) => w.visibilityState === 'visible') || windows[0]
  if (existing) {
    try {
      const focused = await existing.focus()
      const moved = await (focused || existing).navigate(url)
      if (moved) return moved
    } catch { /* 아래에서 새 창으로 */ }
  }
  return self.clients.openWindow(url)
}
