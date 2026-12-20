// 알림을 띄울지 정하는 순수 함수. 서비스 워커(sw.js가 importScripts로)와 테스트(node --test)가 같이 쓴다.
// 서비스 워커는 모듈이 아니라서 export 대신 globalThis에 붙인다.
//
// "지금 무엇을 보고 있나"는 주소가 아니라 화면에 묻는다. Chrome 135부터 서비스 워커의 Client.url은
// replaceState로 바꾼 주소를 무시하기 때문이다. 보이는 창마다 물어 받은 답(replies)으로 정한다.
// 답: {type: 'conversation', id} | {type: 'room', id} | {type: 'new'} | {type: 'none'}, 1초 안에 답이 없으면 null.
;(function (root) {
  const ASK_TIMEOUT_MS = 1000

  // 보이는 창 하나가 이 알림을 막는지
  function blocks(payload, reply) {
    if (!reply) return false
    if (payload.kind === 'answer') {
      // 새 대화의 첫 답을 기다리는 화면은 id를 아직 모른다. 그 답일 가능성이 높아 띄우지 않는다.
      return (reply.type === 'conversation' && reply.id === payload.tag) || reply.type === 'new'
    }
    if (payload.kind === 'room') return reply.type === 'room' && reply.id === payload.tag
    return false // 카드 결제는 늘 띄운다
  }

  function shouldShow(payload, replies) {
    return !replies.some((r) => blocks(payload, r))
  }

  // 묻다가 오류가 나면 창이 없는 것으로 본다. 알림이 안 오는 것이 더 나쁜 실패다.
  async function repliesOrEmpty(getReplies) {
    try {
      return await getReplies()
    } catch {
      return []
    }
  }

  root.hamoPush = { shouldShow, repliesOrEmpty, ASK_TIMEOUT_MS }
})(globalThis)
