import React, { useRef, useEffect, useState } from 'react'
import MessageBubble from './MessageBubble'
import SlotPicker from './SlotPicker'

export default function ChatWindow({ messages, onSendMessage, isConnected, isTyping, isAuthenticated }) {
  const [input, setInput] = useState('')
  const [selectedSlot, setSelectedSlot] = useState(null)
  const messagesRef = useRef(null)
  const inputRef = useRef(null)

  // Scroll only the chat container — not the whole page
  useEffect(() => {
    if (messagesRef.current) {
      messagesRef.current.scrollTop = messagesRef.current.scrollHeight
    }
  }, [messages, isTyping])

  useEffect(() => { inputRef.current?.focus() }, [])

  const send = () => {
    const text = input.trim()
    if (!text || !isConnected) return
    onSendMessage(text)
    setInput('')
    setSelectedSlot(null)
    if (inputRef.current) inputRef.current.style.height = 'auto'
  }

  const onKey = (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }

  const onChange = (e) => {
    setInput(e.target.value)
    const ta = e.target
    ta.style.height = 'auto'
    ta.style.height = Math.min(ta.scrollHeight, 120) + 'px'
  }

  const pickSlot = (slot) => {
    setSelectedSlot(slot)
    const dateStr = slot.day ? `${slot.day}, ${slot.date}` : slot.date
    onSendMessage(`I'd like to book the ${slot.time} slot on ${dateStr}`)
  }

  const suggestions = [
    "Book a meeting on Monday",
    "What's on my calendar?",
    "Find a 30-min slot this week",
    "Show my calendars",
  ]

  return (
    <div className="chat-window">
      <div className="chat-messages" ref={messagesRef}>
        {messages.length === 0 && !isTyping && (
          <div className="empty-state">
            <div className="empty-icon">📅</div>
            <div className="empty-title">
              {isAuthenticated ? 'Ready to schedule' : 'Connect your calendar'}
            </div>
            <div className="empty-desc">
              {isAuthenticated
                ? 'Ask me to find available slots, check your schedule, or book appointments — all through natural conversation.'
                : 'Connect your Google Calendar to get started. I\'ll help you find time and book meetings effortlessly.'
              }
            </div>
            {isAuthenticated && (
              <div className="empty-chips">
                {suggestions.map((s) => (
                  <button key={s} className="empty-chip" onClick={() => onSendMessage(s)}>
                    {s}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {messages.map((msg) => (
          <React.Fragment key={msg.id}>
            <MessageBubble message={msg} />
            {msg.type === 'slots' && msg.data?.slots?.length > 0 && (
              <div className="msg bot" style={{ maxWidth: '80%' }}>
                <div className="msg-avatar" style={{ visibility: 'hidden' }}>📅</div>
                <SlotPicker slots={msg.data.slots} onSlotSelect={pickSlot} selectedSlot={selectedSlot} />
              </div>
            )}
          </React.Fragment>
        ))}

        {isTyping && (
          <div className="typing">
            <div className="msg-avatar" style={{
              background: 'var(--accent-gradient)', width: 30, height: 30,
              borderRadius: 8, display: 'flex', alignItems: 'center',
              justifyContent: 'center', fontSize: 13, flexShrink: 0,
            }}>📅</div>
            <div className="typing-bubbles">
              <span /><span /><span />
            </div>
          </div>
        )}
      </div>

      <div className="chat-input-area">
        <div className="chat-input-box">
          <textarea
            ref={inputRef}
            placeholder={isConnected ? 'Ask me to schedule something...' : 'Connecting...'}
            value={input}
            onChange={onChange}
            onKeyDown={onKey}
            disabled={!isConnected}
            rows={1}
            id="chat-input"
          />
          <button className="send-btn" onClick={send} disabled={!input.trim() || !isConnected} id="chat-send-btn">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <line x1="22" y1="2" x2="11" y2="13" />
              <polygon points="22 2 15 22 11 13 2 9 22 2" />
            </svg>
          </button>
        </div>
        <div className="input-hint">Press Enter to send · Shift+Enter for new line</div>
      </div>
    </div>
  )
}
