import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import SharedView from './components/SharedView.jsx'
import './index.css'

// /s/<토큰>은 로그인 없이 여는 공유 화면이다. 채팅 앱(App)을 그리지 않아서
// 대화 목록, 명령어 같은 로그인 API를 부르지 않는다.
const shared = window.location.pathname.match(/^\/s\/([A-Za-z0-9_-]+)\/?$/)

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    {shared ? <SharedView token={shared[1]} /> : <App />}
  </React.StrictMode>,
)
