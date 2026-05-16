import React from 'react'

/**
 * AuthButton — Google Calendar connect/disconnect button.
 *
 * Shows connection status with animated indicator dot.
 * Links to OAuth login flow or triggers logout.
 */
export default function AuthButton({ isAuthenticated, onLogout }) {
  if (isAuthenticated) {
    return (
      <button
        className="auth-button connected"
        onClick={onLogout}
        title="Disconnect Google Calendar"
      >
        <span className="auth-status-dot connected" />
        Calendar Connected
      </button>
    )
  }

  return (
    <a
      href="/api/auth/google/login"
      className="auth-button"
      title="Connect your Google Calendar"
    >
      <span className="auth-status-dot" />
      Connect Calendar
    </a>
  )
}
