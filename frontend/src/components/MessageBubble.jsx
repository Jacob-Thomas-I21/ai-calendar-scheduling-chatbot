import React from 'react'

export default function MessageBubble({ message }) {
  const isUser = message.role === 'user'
  const time = message.timestamp
    ? new Date(message.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : ''

  return (
    <div className={`msg ${isUser ? 'user' : 'bot'}`}>
      <div className="msg-avatar">{isUser ? '👤' : '📅'}</div>
      <div>
        <div className="msg-body">
          {message.content && message.content.split('\n').map((line, i) => (
            <React.Fragment key={i}>
              {line}
              {i < message.content.split('\n').length - 1 && <br />}
            </React.Fragment>
          ))}

          {message.type === 'auth_required' && (
            <div style={{ marginTop: 12 }}>
              <a href="/api/auth/google/login" className="auth-btn"
                style={{ display: 'inline-flex', textDecoration: 'none', background: 'var(--accent-gradient)', color: '#fff', borderColor: 'transparent' }}>
                🔗 Connect Google Calendar
              </a>
            </div>
          )}

          {message.type === 'confirmation' && message.data?.event && (
            <EventCard event={message.data.event} />
          )}
        </div>
        {time && <div className="msg-time">{time}</div>}
      </div>
    </div>
  )
}

function EventCard({ event }) {
  const fmt = (iso) => {
    if (!iso) return ''
    return new Date(iso).toLocaleString([], { weekday: 'short', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
  }

  return (
    <div className="event-confirm">
      <div className="event-confirm-title">✅ Booked Successfully</div>
      <div className="event-confirm-row"><span className="icon">📌</span>{event.summary || 'Event'}</div>
      <div className="event-confirm-row"><span className="icon">🕐</span>{fmt(event.start)} — {fmt(event.end)}</div>
      {event.link && (
        <a href={event.link} target="_blank" rel="noopener noreferrer" className="event-confirm-link">
          Open in Calendar →
        </a>
      )}
    </div>
  )
}
