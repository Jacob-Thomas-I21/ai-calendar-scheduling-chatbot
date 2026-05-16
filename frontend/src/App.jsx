import { useState, useEffect, useCallback } from 'react'
import ChatWindow from './components/ChatWindow'
import useWebSocket from './useWebSocket'

export default function App() {
  const [isAuthenticated, setIsAuthenticated] = useState(false)
  const [sessionId, setSessionId] = useState(null)
  const [authLoading, setAuthLoading] = useState(true)
  const [theme, setTheme] = useState(() => localStorage.getItem('theme') || 'dark')

  // Apply theme to document
  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    localStorage.setItem('theme', theme)
  }, [theme])

  useEffect(() => {
    checkAuthStatus()
    const params = new URLSearchParams(window.location.search)
    if (params.get('auth') === 'success') {
      window.history.replaceState({}, '', '/')
      checkAuthStatus()
    }
  }, [])

  const checkAuthStatus = async () => {
    try {
      const res = await fetch('/api/auth/status', { credentials: 'include' })
      const data = await res.json()
      setIsAuthenticated(data.authenticated)
      setSessionId(data.session_id)
    } catch { setIsAuthenticated(false); setSessionId(null) }
    finally { setAuthLoading(false) }
  }

  const handleLogout = async () => {
    try { await fetch('/api/auth/logout', { method: 'POST', credentials: 'include' }) } catch {}
    setIsAuthenticated(false)
    setSessionId(null)
    window.location.reload()
  }

  const { messages, sendMessage, isConnected, connectionState, isTyping } =
    useWebSocket(isAuthenticated ? sessionId : null)

  const handleSend = useCallback((content) => {
    if (isAuthenticated) sendMessage(content)
  }, [isAuthenticated, sendMessage])

  const toggleTheme = () => setTheme(t => t === 'dark' ? 'light' : 'dark')

  return (
    <>
      <div className="app-bg" />

      <aside className="sidebar">
        <div className="sidebar-header">
          <div className="sidebar-logo">
            <div className="sidebar-logo-icon">📅</div>
            <div className="sidebar-logo-text">
              <h1>Calendar AI</h1>
              <span>Scheduling Agent</span>
            </div>
          </div>
        </div>

        <nav className="sidebar-nav">
          <div className="sidebar-section-label">Chat</div>
          <div className="sidebar-item active">
            <span className="item-icon">💬</span> Scheduling Assistant
          </div>

          <div className="sidebar-section-label">Quick Actions</div>
          <div className="sidebar-item" onClick={() => handleSend("Find available slots this week")}>
            <span className="item-icon">🔍</span> Find Slots
          </div>
          <div className="sidebar-item" onClick={() => handleSend("What's on my calendar this week?")}>
            <span className="item-icon">📋</span> View Schedule
          </div>
          <div className="sidebar-item" onClick={() => handleSend("Book a 30-minute meeting on the next available slot")}>
            <span className="item-icon">➕</span> Book Meeting
          </div>
          <div className="sidebar-item" onClick={() => handleSend("Show me all my calendars")}>
            <span className="item-icon">📆</span> My Calendars
          </div>
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-status">
            <span className={`status-dot ${isConnected ? 'online' : 'offline'}`} />
            <span>{isConnected ? 'Agent Online' : 'Disconnected'}</span>
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="app-header">
          <div className="header-left">
            <div className="header-breadcrumb">
              <span>Calendar AI</span>
              <span className="sep">/</span>
              <span style={{ color: 'var(--text-primary)', fontWeight: 500 }}>Chat</span>
            </div>
          </div>
          <div className="header-right">
            <button className="theme-toggle" onClick={toggleTheme} title="Toggle theme" id="theme-toggle-btn">
              {theme === 'dark' ? '☀️' : '🌙'}
            </button>
            {isAuthenticated ? (
              <button className="auth-btn connected" onClick={handleLogout} id="auth-btn">
                <span className="dot on" /> Connected
              </button>
            ) : (
              <a href="/api/auth/google/login" className="auth-btn" id="auth-btn">
                <span className="dot off" /> Connect Calendar
              </a>
            )}
          </div>
        </header>

        {connectionState === 'reconnecting' && (
          <div className="conn-banner warn">⟳ Reconnecting...</div>
        )}
        {connectionState === 'disconnected' && isAuthenticated && !authLoading && (
          <div className="conn-banner err">Connection lost — check your internet</div>
        )}

        <ChatWindow
          messages={messages}
          onSendMessage={handleSend}
          isConnected={isConnected}
          isTyping={isTyping}
          isAuthenticated={isAuthenticated}
        />
      </div>
    </>
  )
}
