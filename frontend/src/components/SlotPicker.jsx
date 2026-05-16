import React, { useMemo } from 'react'

export default function SlotPicker({ slots, onSlotSelect, selectedSlot }) {
  const grouped = useMemo(() => {
    if (!slots?.length) return {}
    const g = {}
    for (const s of slots) {
      const k = s.date || 'Unknown'
      if (!g[k]) g[k] = { day: s.day || '', date: k, slots: [] }
      g[k].slots.push(s)
    }
    return g
  }, [slots])

  const keys = Object.keys(grouped)
  if (!keys.length) return null

  const fmtDate = (d, day) => {
    try {
      const dt = new Date(d + 'T00:00:00')
      return `${day}, ${dt.toLocaleDateString([], { month: 'short', day: 'numeric' })}`
    } catch { return d }
  }

  return (
    <div className="slots-container">
      {keys.map((k) => {
        const g = grouped[k]
        return (
          <div key={k}>
            <div className="slots-date">{fmtDate(g.date, g.day)}</div>
            <div className="slots-grid">
              {g.slots.map((s, i) => {
                const picked = selectedSlot?.start === s.start && selectedSlot?.end === s.end
                return (
                  <button
                    key={`${s.start}-${i}`}
                    className={`slot-chip ${picked ? 'picked' : ''}`}
                    onClick={() => onSlotSelect(s)}
                  >
                    {s.time}
                  </button>
                )
              })}
            </div>
          </div>
        )
      })}
    </div>
  )
}
