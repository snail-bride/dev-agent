import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import SharedView from './components/SharedView.jsx'
import './index.css'

// /s/<토큰>은 로그인 없이 여는 공유 화면이다. 채팅 앱(App)을 그리지 않아서
// 대화 목록, 명령어 같은 로그인 API를 부르지 않는다.
const shared = window.location.pathname.match(/^\/s\/([A-Za-z0-9_-]+)\/?$/)

// 서비스 워커(web/public/sw.js): 홈 화면 설치와 알림용. 로그인한 채팅 화면에서만 등록한다.
// 공유 화면은 로그인 없이 열어서 /sw.js를 받아 오지 못한다. 개발 서버(vite)에서는 등록하지 않는다.
if (!shared && import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch((err) => console.warn('서비스 워커 등록 실패', err))
  })
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    {shared ? <SharedView token={shared[1]} /> : <App />}
  </React.StrictMode>,
)
