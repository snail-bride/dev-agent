import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import Blocks from './Blocks'
import { previewShare, createShare } from '../api'
import { captureToPng, sendPng } from '../capture'
import './Share.css'

// 답 하나로 공유 링크 만들기. 링크를 만들기 전에 바깥 사람에게 보일 내용을 서버가 거른 그대로 보여 준다
// (홈랩 화면 링크, SQL은 빠진다). 만든 뒤에는 주소를 복사하거나 휴대폰 공유 창으로 보낸다.
// 모자이크 사진은 저장하지 않고 볼 때마다 blur에서 받아서, blur가 지우는 24시간 뒤에는 링크에서 빠진다.
// "캡처로 보내기"는 미리보기 카드를 PNG로 만들어 보낸다(링크 없이, 만료 없음).

const DAYS = [
  { value: 1, label: '1일' },
  { value: 7, label: '7일' },
  { value: 30, label: '30일' },
]

export default function ShareDialog({ messageId, onClose, onCreated }) {
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState(null)
  const [days, setDays] = useState(7)
  const [busy, setBusy] = useState(false)
  const [url, setUrl] = useState(null)
  const [copied, setCopied] = useState(false)
  const [capturing, setCapturing] = useState(false)
  const [captureNote, setCaptureNote] = useState(null)
  const cardRef = useRef(null)

  useEffect(() => {
    previewShare(messageId).then(setPreview).catch(err => setError(err.message))
  }, [messageId])

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const make = async () => {
    setBusy(true)
    setError(null)
    try {
      const share = await createShare(messageId, days)
      setUrl(window.location.origin + share.path)
      onCreated?.()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url)
      setCopied(true)
    } catch {
      setError('복사하지 못했어요. 주소를 길게 눌러 복사해 주세요.')
    }
  }

  const capture = async () => {
    setCapturing(true)
    setError(null)
    setCaptureNote(null)
    try {
      const result = await sendPng(await captureToPng(cardRef.current))
      if (result === 'downloaded') setCaptureNote('캡처를 내려받았어요.')
    } catch (err) {
      setError(err.message || '캡처를 만들지 못했어요')
    } finally {
      setCapturing(false)
    }
  }

  const hasImage = preview?.blocks?.some(b => b.type === 'image')

  const send = () => navigator.share({ title: '하모하모', url }).catch(() => {})

  return (
    <div className="share-backdrop" onClick={onClose}>
      <div className="share-dialog" role="dialog" aria-label="공유" onClick={e => e.stopPropagation()}>
        <div className="share-dialog-head">
          <span>공유</span>
          <button type="button" className="share-close" onClick={onClose} aria-label="닫기">×</button>
        </div>

        <p className="share-warning">
          링크를 가진 사람은 누구나 로그인 없이 볼 수 있어요. 카카오톡 같은 메신저도 미리보기를 만들려고 링크를 열어요.
          캡처는 아래 내용을 그림으로 보내요. 만료가 없고 보낸 뒤에는 회수할 수 없어요.
        </p>

        <div className="share-preview-label">받는 사람에게 보이는 내용</div>
        <div className="share-preview">
          {!preview && !error && <div className="shared-status">불러오는 중...</div>}
          {preview && (
            // 캡처는 이 카드를 그대로 그림으로 만든다(질문과 답 한 세트)
            <div ref={cardRef} className="share-capture">
              {preview.question && <div className="shared-question">{preview.question}</div>}
              <div className="message-content markdown-body"><ReactMarkdown>{preview.content}</ReactMarkdown></div>
              <Blocks blocks={preview.blocks} />
              <div className="share-capture-brand">하모하모</div>
            </div>
          )}
        </div>
        {hasImage && (
          <p className="share-warning">
            모자이크 사진은 24시간 뒤에 링크에서 사라져요. 자동 모자이크(확인 전)는 얼굴을 놓쳤을 수 있으니 위에서 한 번 더 봐 주세요.
          </p>
        )}
        <div className="share-note">홈랩 화면 링크와 계산에 쓴 SQL은 넣지 않아요.</div>

        {error && <div className="share-error">{error}</div>}
        {captureNote && <div className="share-note">{captureNote}</div>}

        {url ? (
          <div className="share-result">
            <input className="share-url" value={url} readOnly onFocus={e => e.target.select()} />
            <button type="button" className="share-primary" onClick={copy}>{copied ? '복사했어요' : '복사'}</button>
            {navigator.share && <button type="button" className="share-secondary" onClick={send}>보내기</button>}
          </div>
        ) : (
          <div className="share-actions">
            <label className="share-days">
              유효기간
              <select value={days} onChange={e => setDays(Number(e.target.value))}>
                {DAYS.map(d => <option key={d.value} value={d.value}>{d.label}</option>)}
              </select>
            </label>
            <span className="share-buttons">
              <button type="button" className="share-secondary" onClick={capture} disabled={!preview || capturing}>
                {capturing ? '캡처 중...' : '캡처로 보내기'}
              </button>
              <button type="button" className="share-primary" onClick={make} disabled={!preview || busy}>
                {busy ? '만드는 중...' : '링크 만들기'}
              </button>
            </span>
          </div>
        )}
        {url && (
          <div className="share-actions">
            <span />
            <button type="button" className="share-secondary" onClick={capture} disabled={capturing}>
              {capturing ? '캡처 중...' : '캡처로 보내기'}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
