import { useEffect, useRef, useState } from 'react'

import { send } from '../../lib/api'

export type ZonePing = { tracking: boolean; inside?: boolean | null; distance_m?: number; radius?: number; out_minutes?: number; interval_s?: number; reason?: string }

const DEFAULT_INTERVAL_S = 300

/**
 * Hudud nazorati: smena ochiq va joylashuv ma'lum bo'lsa, serverga vaqti-vaqti bilan joylashuv yuboradi.
 * Hududga kirish/chiqish o'zgarganda darhol yuboriladi, aks holda har `interval_s` soniyada.
 * Sahifa ochiq turgandagina ishlaydi (brauzer fonda joylashuv bermaydi).
 */
export function useZonePing(pos: { lat: number; lng: number; accuracy: number } | null, inside: boolean | undefined, active: boolean) {
  const [last, setLast] = useState<{ at: number; data: ZonePing } | null>(null)
  const posRef = useRef(pos)
  posRef.current = pos
  const busy = useRef(false)
  const [intervalS, setIntervalS] = useState(DEFAULT_INTERVAL_S)

  const sendNow = useRef(async () => {
    const p = posRef.current
    if (!p || busy.current) return
    busy.current = true
    try {
      const data = await send<ZonePing>('POST', '/api/v1/attendance/zone/ping', { lat: p.lat, lng: p.lng, accuracy: p.accuracy })
      setLast({ at: Date.now(), data })
      if (data.interval_s) setIntervalS(data.interval_s)
    } catch {
      // tarmoq uzilsa keyingi urinishda qayta yuboriladi
    } finally {
      busy.current = false
    }
  })

  const ready = active && !!pos
  // Holat o'zgarganda (kirdi/chiqdi) darhol
  useEffect(() => {
    if (ready && inside !== undefined) void sendNow.current()
  }, [ready, inside])

  // Muntazam yuborish
  useEffect(() => {
    if (!ready) return
    const id = window.setInterval(() => void sendNow.current(), intervalS * 1000)
    return () => window.clearInterval(id)
  }, [ready, intervalS])

  return last
}
