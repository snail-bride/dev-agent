import { useState, useEffect } from 'react'
import { getPushConfig, getPushPrefs, putPushPrefs } from '../api'
import { enablePush, pushSupported, syncPush } from '../push'

// 사이드바 맨 아래 "🔔 알림". 이 기기 알림 켜기(권한 + 구독 등록)와 종류별 켜기/끄기.
// 종류별 설정은 사람 단위라 다른 기기에도 같이 적용된다. 이 기기 켜기는 기기마다 한 번씩 한다.
const KINDS = [
  { key: 'answer', label: '답 완료', hint: '질문한 기기로만 와요' },
  { key: 'room', label: '가족 채팅', hint: '그 방을 보고 있으면 안 와요' },
  { key: 'card', label: '카드 결제', hint: '내 결제는 안 와요' },
]

export default function NotifySettings() {
  const [open, setOpen] = useState(false)
  const [config, setConfig] = useState(null)      // {enabled, public_key} | null(불러오는 중)
  const [prefs, setPrefs] = useState(null)
  const [deviceOn, setDeviceOn] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  useEffect(() => {
    if (!open || config) return
    getPushConfig()
      .then(async (c) => {
        setConfig(c)
        if (!c.enabled) return
        setPrefs(await getPushPrefs())
        // "켜짐"은 서버에 다시 등록까지 성공했을 때만(서버가 구독을 잃었거나 주인이 바뀌었어도 여기서 바로잡힌다)
        setDeviceOn(Boolean(await syncPush()))
      })
      .catch((err) => setMessage(err.message))
  }, [open, config])

  const turnOn = async () => {
    setBusy(true)
    setMessage('')
    try {
      await enablePush()
      setDeviceOn(true)
    } catch (err) {
      setMessage(err.message)
    } finally {
      setBusy(false)
    }
  }

  const toggle = async (key) => {
    const next = !prefs[key]
    setPrefs({ ...prefs, [key]: next })
    try {
      setPrefs(await putPushPrefs({ [key]: next }))
    } catch (err) {
      setPrefs({ ...prefs, [key]: !next })
      setMessage(err.message)
    }
  }

  return (
    <section className="notify-settings">
      <button type="button" className="notify-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        🔔 알림 <span className="notify-caret">{open ? '▾' : '▸'}</span>
      </button>
      {open && (
        <div className="notify-body">
          {config === null && !message && <div className="notify-note">불러오는 중…</div>}
          {config && !config.enabled && <div className="notify-note">지금은 알림을 쓸 수 없어요</div>}
          {config?.enabled && (<>
            {!pushSupported() ? (
              <div className="notify-note">이 브라우저는 알림을 받을 수 없어요</div>
            ) : deviceOn ? (
              <div className="notify-note">이 기기 알림 켜짐</div>
            ) : (
              <button type="button" className="notify-enable" disabled={busy} onClick={turnOn}>
                {busy ? '켜는 중…' : '이 기기에서 알림 켜기'}
              </button>
            )}
            {prefs && KINDS.map((k) => (
              <label key={k.key} className="notify-kind" title={k.hint}>
                <input type="checkbox" checked={prefs[k.key]} onChange={() => toggle(k.key)} />
                <span>{k.label}</span>
                <span className="notify-hint">{k.hint}</span>
              </label>
            ))}
          </>)}
          {message && <div className="notify-note notify-error">{message}</div>}
        </div>
      )}
    </section>
  )
}
