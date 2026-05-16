import { useState, useEffect, useCallback, useRef } from 'react'

/**
 * WebSocket hook with auto-reconnect and exponential backoff.
 *
 * Manages the full WebSocket lifecycle: connect, receive, send, disconnect.
 * Automatically reconnects on connection loss with exponential backoff.
 *
 * @param {string} sessionId - Session ID for the WebSocket URL
 * @returns {Object} { messages, sendMessage, isConnected, connectionState }
 */
export default function useWebSocket(sessionId) {
  const [messages, setMessages] = useState([])
  const [isConnected, setIsConnected] = useState(false)
  const [connectionState, setConnectionState] = useState('disconnected') // disconnected | connecting | connected | reconnecting
  const [isTyping, setIsTyping] = useState(false)

  const wsRef = useRef(null)
  const reconnectAttemptRef = useRef(0)
  const reconnectTimeoutRef = useRef(null)
  const maxReconnectAttempts = 5

  const connect = useCallback(() => {
    if (!sessionId) return

    setConnectionState('connecting')

    // Build WebSocket URL
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const host = window.location.host
    const wsUrl = `${protocol}//${host}/ws/chat/${sessionId}`

    try {
      const ws = new WebSocket(wsUrl)
      wsRef.current = ws

      ws.onopen = () => {
        setIsConnected(true)
        setConnectionState('connected')
        reconnectAttemptRef.current = 0
      }

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data)

          if (data.type === 'typing') {
            setIsTyping(true)
            return
          }

          setIsTyping(false)

          // Add message to list
          setMessages((prev) => [
            ...prev,
            {
              id: Date.now() + Math.random(),
              type: data.type,
              role: 'assistant',
              content: data.message,
              data: data.data,
              timestamp: new Date(),
            },
          ])
        } catch (err) {
          console.error('Failed to parse WebSocket message:', err)
        }
      }

      ws.onclose = (event) => {
        setIsConnected(false)
        setIsTyping(false)
        wsRef.current = null

        // Don't reconnect if closed intentionally (code 1000)
        if (event.code === 1000) {
          setConnectionState('disconnected')
          return
        }

        // Auto-reconnect with exponential backoff
        if (reconnectAttemptRef.current < maxReconnectAttempts) {
          setConnectionState('reconnecting')
          const delay = Math.min(1000 * Math.pow(2, reconnectAttemptRef.current), 16000)
          reconnectAttemptRef.current += 1

          reconnectTimeoutRef.current = setTimeout(() => {
            connect()
          }, delay)
        } else {
          setConnectionState('disconnected')
        }
      }

      ws.onerror = () => {
        // onclose will fire after this
      }
    } catch (err) {
      console.error('WebSocket connection failed:', err)
      setConnectionState('disconnected')
    }
  }, [sessionId])

  // Connect when sessionId changes
  useEffect(() => {
    if (sessionId) {
      connect()
    }

    return () => {
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current)
      }
      if (wsRef.current) {
        wsRef.current.close(1000)
      }
    }
  }, [sessionId, connect])

  const sendMessage = useCallback(
    (content) => {
      if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
        console.warn('WebSocket not connected')
        return false
      }

      // Add user message to local state immediately
      setMessages((prev) => [
        ...prev,
        {
          id: Date.now() + Math.random(),
          type: 'text',
          role: 'user',
          content: content,
          data: null,
          timestamp: new Date(),
        },
      ])

      // Send to server
      wsRef.current.send(
        JSON.stringify({
          type: 'message',
          content: content,
        })
      )

      return true
    },
    []
  )

  return {
    messages,
    sendMessage,
    isConnected,
    connectionState,
    isTyping,
  }
}
