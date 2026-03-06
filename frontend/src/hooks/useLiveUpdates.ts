import React from 'react'
import { wsURL } from '../api'

export type LiveStatus = 'offline' | 'connecting' | 'live'

export function useLiveUpdates() {
  const [liveStatus, setLiveStatus] = React.useState<LiveStatus>('connecting')
  const [lastUpdate, setLastUpdate] = React.useState<string>('')

  React.useEffect(() => {
    let ws: WebSocket | null = null
    let stopped = false
    let pingTimer: number | null = null
    let reconnectTimer: number | null = null
    let backoffMs = 1000

    const clearPing = () => {
      if (pingTimer !== null) {
        window.clearInterval(pingTimer)
        pingTimer = null
      }
    }

    const scheduleReconnect = () => {
      if (stopped || reconnectTimer !== null) return
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null
        if (!stopped) connect()
      }, backoffMs)
      backoffMs = Math.min(backoffMs * 2, 15000)
    }

    const connect = () => {
      setLiveStatus('connecting')
      ws = new WebSocket(wsURL())

      ws.onopen = () => {
        if (stopped) return
        backoffMs = 1000
        setLiveStatus('live')
        clearPing()
        pingTimer = window.setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) ws.send('ping')
        }, 25000)
      }

      ws.onclose = () => {
        if (stopped) return
        setLiveStatus('offline')
        clearPing()
        scheduleReconnect()
      }

      ws.onerror = () => {
        if (stopped) return
        setLiveStatus('offline')
        clearPing()
        if (ws && ws.readyState !== WebSocket.CLOSED && ws.readyState !== WebSocket.CLOSING) {
          ws.close()
        }
        scheduleReconnect()
      }

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data)
          if (msg?.type === 'batch_ingested') {
            setLastUpdate(new Date().toISOString())
          }
        } catch {
          // Ignore malformed frames.
        }
      }
    }

    const connectTimer = window.setTimeout(connect, 0)

    return () => {
      stopped = true
      window.clearTimeout(connectTimer)
      clearPing()
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer)
        reconnectTimer = null
      }
      if (ws) ws.close()
    }
  }, [])

  return { liveStatus, lastUpdate }
}
