'use client'

import { useEffect, useRef, useState } from 'react'

interface TranscriptBlock {
  speaker: string
  confidence: number
  text: string
  timestamp: string
  is_partial: boolean
}

interface Statistics {
  known_speakers: number
  pending_embeddings: number
  current_speaker: string | null
  current_confidence: number
  session_duration: number
  pending_enabled: boolean
}

interface SimpleLiveTranscriptProps {
  isActive: boolean
  clientId: string
  enrolledSpeakers: string[]
}

export default function SimpleLiveTranscript({ isActive, clientId, enrolledSpeakers }: SimpleLiveTranscriptProps) {
  const [blocks, setBlocks] = useState<TranscriptBlock[]>([])
  const [wsStatus, setWsStatus] = useState<'disconnected' | 'connecting' | 'connected'>('disconnected')
  const [isAnalyzing, setIsAnalyzing] = useState(false)
  const [pendingCount, setPendingCount] = useState(0)
  const [statistics, setStatistics] = useState<Statistics | null>(null)
  const [notification, setNotification] = useState<{ type: 'success' | 'info' | 'warning', message: string } | null>(null)
  
  const wsRef = useRef<WebSocket | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const mediaStreamRef = useRef<MediaStream | null>(null)
  const processorRef = useRef<ScriptProcessorNode | null>(null)
  const transcriptEndRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (isActive) {
      startWebSocketStream()
    } else {
      stopWebSocketStream()
    }

    return () => stopWebSocketStream()
  }, [isActive, clientId])

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [blocks])

  const startWebSocketStream = async () => {
    try {
      setWsStatus('connecting')
      console.log('Attempting to connect WebSocket...')
      
      // Connect WebSocket
      const ws = new WebSocket(`ws://localhost:8000/ws/stream/${clientId}`)
      wsRef.current = ws
      
      ws.onopen = () => {
        console.log('WebSocket connected successfully')
        setWsStatus('connected')
      }
      
      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data)
          console.log('Received message:', data)
          
          if (data.type === 'transcript' || data.type === 'partial_transcript') {
            const isPartial = data.type === 'partial_transcript' || data.is_partial
            
            setBlocks(prev => {
              const filtered = prev.filter(b => !b.is_partial)
              return [{
                speaker: data.speaker || 'Unknown',
                confidence: data.confidence || 0,
                text: data.text || '',
                timestamp: data.timestamp || new Date().toLocaleTimeString(),
                is_partial: isPartial
              }, ...filtered].slice(0, 50)
            })
          }
          else if (data.type === 'speaker_identified') {
            // Update current speaker info in statistics
            setStatistics(prev => prev ? {
              ...prev,
              current_speaker: data.speaker,
              current_confidence: data.confidence
            } : null)
            console.log(`Speaker identified: ${data.speaker} (${(data.confidence * 100).toFixed(0)}%)`);
          } 
          else if (data.type === 'speaker_change') {
            // Handle pending speaker
            if (data.new_speaker === 'pending') {
              setIsAnalyzing(true)
              console.log('Unknown voice detected, analyzing...')
            } else {
              setIsAnalyzing(false)
              console.log(`Speaker changed to: ${data.new_speaker}`)
            }
          }
          else if (data.type === 'new_speaker_detected') {
            // New speaker promoted from pending
            setIsAnalyzing(false)
            setNotification({
              type: 'success',
              message: `New speaker detected: ${data.speaker_id} (${data.embedding_count} samples)`
            })
            setTimeout(() => setNotification(null), 5000)
            console.log('New speaker detected:', data)
          }
          else if (data.type === 'statistics') {
            // Update statistics
            setStatistics({
              known_speakers: data.known_speakers,
              pending_embeddings: data.pending_embeddings,
              current_speaker: data.current_speaker,
              current_confidence: data.current_confidence,
              session_duration: data.session_duration,
              pending_enabled: true
            })
            setPendingCount(data.pending_embeddings || 0)
          }
          else if (data.type === 'connected') {
            console.log('Backend confirmed connection:', data.message)
            if (data.pending_system === 'enabled') {
              console.log('✓ Advanced speaker detection enabled')
            }
          }
        } catch (error) {
          console.error('Error parsing WebSocket message:', error)
        }
      }
      
      ws.onerror = (error) => {
        console.error('WebSocket error:', error)
        setWsStatus('disconnected')
      }
      
      ws.onclose = (event) => {
        console.log('WebSocket closed:', event.code, event.reason)
        setWsStatus('disconnected')
      }
      
      // Wait for connection before starting audio
      await new Promise((resolve, reject) => {
        const timeout = setTimeout(() => reject(new Error('Connection timeout')), 15000) // Increased to 15s
        ws.addEventListener('open', () => {
          clearTimeout(timeout)
          resolve(true)
        })
        ws.addEventListener('error', () => {
          clearTimeout(timeout)
          reject(new Error('Connection failed'))
        })
      })
      
      console.log('Starting audio capture...')
      
      // Start audio capture
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      mediaStreamRef.current = stream
      
      const audioContext = new AudioContext({ sampleRate: 16000 })
      audioContextRef.current = audioContext
      
      const source = audioContext.createMediaStreamSource(stream)
      const processor = audioContext.createScriptProcessor(4096, 1, 1)
      processorRef.current = processor
      
      processor.onaudioprocess = (e) => {
        if (ws.readyState === WebSocket.OPEN) {
          const audioData = e.inputBuffer.getChannelData(0)
          const buffer = new Float32Array(audioData)
          ws.send(buffer.buffer)
        }
      }
      
      source.connect(processor)
      processor.connect(audioContext.destination)
      
      console.log('Audio streaming started')
      
    } catch (error) {
      console.error('Failed to start stream:', error)
      setWsStatus('disconnected')
      alert(`Failed to start live session: ${error.message}. Make sure the backend is running on port 8000.`)
    }
  }

  const stopWebSocketStream = () => {
    if (processorRef.current) {
      processorRef.current.disconnect()
      processorRef.current = null
    }
    
    if (audioContextRef.current) {
      audioContextRef.current.close()
      audioContextRef.current = null
    }
    
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach(track => track.stop())
      mediaStreamRef.current = null
    }
    
    if (wsRef.current) {
      wsRef.current.close()
      wsRef.current = null
    }
    
    setWsStatus('disconnected')
  }

  const getSpeakerColor = (speaker: string) => {
    const index = enrolledSpeakers.indexOf(speaker)
    if (index === -1) return '#A8A29E'
    const colors = ['#6366F1', '#14B8A6', '#F97316', '#EC4899', '#F59E0B', '#3B82F6']
    return colors[index % colors.length]
  }

  return (
    <div className="live-transcript-container">
      <div className="transcript-header">
        <h3>Live Transcript</h3>
        <div className="header-right">
          {isAnalyzing && (
            <div className="analyzing-badge">
              <div className="spinner"></div>
              <span>Analyzing new voice...</span>
              {pendingCount > 0 && (
                <span className="pending-count">{pendingCount}/15</span>
              )}
            </div>
          )}
          
          <div className="ws-status">
            <span className={`status-dot ${wsStatus}`}></span>
            {wsStatus === 'connected' ? 'Connected' : wsStatus === 'connecting' ? 'Connecting...' : 'Disconnected'}
          </div>
        </div>
      </div>

      {notification && (
        <div className={`notification notification-${notification.type}`}>
          <span className="notification-icon">
            {notification.type === 'success' && '✓'}
            {notification.type === 'info' && 'ℹ'}
            {notification.type === 'warning' && '⚠'}
          </span>
          <span>{notification.message}</span>
          <button 
            className="notification-close"
            onClick={() => setNotification(null)}
          >
            ×
          </button>
        </div>
      )}

      {statistics && wsStatus === 'connected' && (
        <div className="statistics-panel">
          <div className="stat-item">
            <span className="stat-label">Known Speakers</span>
            <span className="stat-value">{statistics.known_speakers}</span>
          </div>
          <div className="stat-item">
            <span className="stat-label">Session Duration</span>
            <span className="stat-value">{Math.floor(statistics.session_duration)}s</span>
          </div>
          {statistics.current_speaker && (
            <div className="stat-item">
              <span className="stat-label">Current Speaker</span>
              <span className="stat-value">
                {statistics.current_speaker === 'pending' ? 'Analyzing...' : statistics.current_speaker}
              </span>
            </div>
          )}
          {pendingCount > 0 && (
            <div className="stat-item warning">
              <span className="stat-label">Analyzing Voice</span>
              <div className="progress-bar-container">
                <div 
                  className="progress-bar" 
                  style={{ width: `${(pendingCount / 15) * 100}%` }}
                ></div>
                <span className="progress-text">{pendingCount}/15</span>
              </div>
            </div>
          )}
        </div>
      )}

      <div className="transcript-stream">
        {blocks.length === 0 ? (
          <div className="empty-state">
            {isActive ? '🎤 Listening... Start speaking!' : 'Start session to see live transcript'}
          </div>
        ) : (
          blocks.map((block, idx) => (
            <div 
              key={idx} 
              className={`transcript-block ${block.is_partial ? 'partial' : 'finalized'}`}
              style={{ borderLeftColor: getSpeakerColor(block.speaker) }}
            >
              <div className="block-header">
                <span 
                  className="speaker-name"
                  style={{ color: getSpeakerColor(block.speaker) }}
                >
                  {block.speaker}
                </span>
                <div className="block-meta">
                  <span className="confidence">
                    {(block.confidence * 100).toFixed(0)}%
                  </span>
                  <span className="timestamp">{block.timestamp}</span>
                </div>
              </div>
              <div className="block-text">
                {block.text}
                {block.is_partial && <span className="typing-indicator">...</span>}
              </div>
            </div>
          ))
        )}
        <div ref={transcriptEndRef} />
      </div>

      <style jsx>{`
        .live-transcript-container {
          background: var(--surface);
          border: 1px solid var(--border);
          border-radius: var(--radius);
          padding: 20px;
          min-height: 400px;
          display: flex;
          flex-direction: column;
        }

        .transcript-header {
          display: flex;
          justify-content: space-between;
          align-items: center;
          margin-bottom: 16px;
          padding-bottom: 16px;
          border-bottom: 1px solid var(--border);
          gap: 16px;
          flex-wrap: wrap;
        }

        .transcript-header h3 {
          margin: 0;
          font-size: 16px;
          font-weight: 600;
          color: var(--text-primary);
        }

        .header-right {
          display: flex;
          align-items: center;
          gap: 12px;
          flex-wrap: wrap;
        }

        .analyzing-badge {
          display: flex;
          align-items: center;
          gap: 8px;
          background: #fef3c7;
          border: 1px solid #f59e0b;
          border-radius: 6px;
          padding: 6px 12px;
          font-size: 13px;
          font-weight: 500;
          color: #92400e;
        }

        .spinner {
          width: 14px;
          height: 14px;
          border: 2px solid #f59e0b;
          border-top-color: transparent;
          border-radius: 50%;
          animation: spin 1s linear infinite;
        }

        @keyframes spin {
          to { transform: rotate(360deg); }
        }

        .pending-count {
          background: #f59e0b;
          color: white;
          padding: 2px 8px;
          border-radius: 10px;
          font-size: 11px;
          font-weight: 600;
        }

        .notification {
          display: flex;
          align-items: center;
          gap: 12px;
          padding: 12px 16px;
          border-radius: 8px;
          margin-bottom: 16px;
          font-size: 14px;
          animation: slideIn 0.3s ease;
        }

        @keyframes slideIn {
          from {
            transform: translateY(-10px);
            opacity: 0;
          }
          to {
            transform: translateY(0);
            opacity: 1;
          }
        }

        .notification-success {
          background: #d1fae5;
          border: 1px solid #10b981;
          color: #065f46;
        }

        .notification-info {
          background: #dbeafe;
          border: 1px solid #3b82f6;
          color: #1e3a8a;
        }

        .notification-warning {
          background: #fef3c7;
          border: 1px solid #f59e0b;
          color: #92400e;
        }

        .notification-icon {
          font-size: 18px;
          font-weight: bold;
        }

        .notification-close {
          margin-left: auto;
          background: none;
          border: none;
          font-size: 20px;
          cursor: pointer;
          color: inherit;
          opacity: 0.6;
          transition: opacity 0.2s;
        }

        .notification-close:hover {
          opacity: 1;
        }

        .statistics-panel {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
          gap: 12px;
          margin-bottom: 16px;
          padding: 12px;
          background: var(--bg);
          border-radius: 8px;
          border: 1px solid var(--border);
        }

        .stat-item {
          display: flex;
          flex-direction: column;
          gap: 4px;
        }

        .stat-item.warning {
          grid-column: 1 / -1;
        }

        .stat-label {
          font-size: 11px;
          color: var(--text-hint);
          text-transform: uppercase;
          letter-spacing: 0.05em;
          font-weight: 600;
        }

        .stat-value {
          font-size: 16px;
          font-weight: 600;
          color: var(--text-primary);
        }

        .progress-bar-container {
          position: relative;
          width: 100%;
          height: 24px;
          background: #e5e7eb;
          border-radius: 12px;
          overflow: hidden;
          margin-top: 4px;
        }

        .progress-bar {
          height: 100%;
          background: linear-gradient(90deg, #f59e0b, #f97316);
          transition: width 0.3s ease;
          border-radius: 12px;
        }

        .progress-text {
          position: absolute;
          top: 50%;
          left: 50%;
          transform: translate(-50%, -50%);
          font-size: 12px;
          font-weight: 600;
          color: #1f2937;
        }

        .ws-status {
          display: flex;
          align-items: center;
          gap: 8px;
          font-size: 13px;
          color: var(--text-secondary);
          font-weight: 500;
        }

        .status-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: var(--gray-400);
        }

        .status-dot.connected {
          background: var(--teal);
          animation: pulse 2s infinite;
        }

        .status-dot.connecting {
          background: var(--coral);
          animation: pulse 1s infinite;
        }

        @keyframes pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.5; }
        }

        .transcript-stream {
          flex: 1;
          overflow-y: auto;
          display: flex;
          flex-direction: column;
          gap: 12px;
          min-height: 300px;
        }

        .empty-state {
          display: flex;
          align-items: center;
          justify-content: center;
          height: 100%;
          color: var(--text-hint);
          font-size: 14px;
        }

        .transcript-block {
          background: var(--bg);
          border-radius: var(--radius-sm);
          padding: 12px;
          border-left: 3px solid;
          transition: all 0.3s ease;
          box-shadow: var(--shadow-sm);
        }

        .transcript-block.partial {
          opacity: 0.7;
        }

        .transcript-block.finalized {
          opacity: 1;
        }

        .block-header {
          display: flex;
          justify-content: space-between;
          align-items: center;
          margin-bottom: 8px;
          gap: 8px;
        }

        .speaker-name {
          font-weight: 600;
          font-size: 14px;
          text-transform: uppercase;
          letter-spacing: 0.03em;
        }

        .block-meta {
          display: flex;
          align-items: center;
          gap: 8px;
          font-size: 12px;
          color: var(--text-hint);
        }

        .confidence {
          background: var(--gray-100);
          padding: 2px 8px;
          border-radius: 10px;
          font-weight: 500;
        }

        .timestamp {
          font-family: 'SF Mono', Monaco, Consolas, monospace;
        }

        .block-text {
          color: var(--text-primary);
          line-height: 1.6;
          font-size: 14px;
        }

        .typing-indicator {
          color: var(--purple);
          font-weight: bold;
          margin-left: 2px;
        }

        .transcript-stream::-webkit-scrollbar {
          width: 6px;
        }

        .transcript-stream::-webkit-scrollbar-track {
          background: var(--surface);
        }

        .transcript-stream::-webkit-scrollbar-thumb {
          background: var(--gray-200);
          border-radius: 3px;
        }

        .transcript-stream::-webkit-scrollbar-thumb:hover {
          background: var(--gray-400);
        }
      `}</style>
    </div>
  )
}
