import { toBlob } from 'html-to-image'

// 질문과 답 한 세트를 PNG로 만들어 보낸다. 링크와 달리 로그인·만료가 없고, 보낸 뒤에는 회수할 수 없다.
// 휴대폰은 공유 창(카카오톡 등)으로, 공유 창이 파일을 못 받는 PC는 내려받기로 보낸다.

// 캡처에서 뺄 것: 사진 아래 "저장/열기" 같은 버튼
const SKIP = ['image-actions', 'image-retry']

export async function captureToPng(node) {
  const blob = await toBlob(node, {
    pixelRatio: 2,
    backgroundColor: getComputedStyle(document.body).backgroundColor,
    filter: (el) => !(el.classList && SKIP.some(c => el.classList.contains(c))),
  })
  if (!blob) throw new Error('캡처를 만들지 못했어요')
  const d = new Date()
  const p2 = (n) => String(n).padStart(2, '0')
  const stamp = `${d.getFullYear()}${p2(d.getMonth() + 1)}${p2(d.getDate())}-${p2(d.getHours())}${p2(d.getMinutes())}` // 사용자 시각
  return new File([blob], `hahamomo-${stamp}.png`, { type: 'image/png' })
}

// 'shared' | 'downloaded' | 'cancelled'
export async function sendPng(file) {
  if (navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file], title: '하모하모' })
      return 'shared'
    } catch (err) {
      if (err?.name === 'AbortError') return 'cancelled' // 사용자가 공유 창을 닫음
      // 사용자 동작 직후가 아니라고 막히면(NotAllowedError) 내려받기로 넘어간다
    }
  }
  const a = document.createElement('a')
  a.href = URL.createObjectURL(file)
  a.download = file.name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 10_000)
  return 'downloaded'
}
