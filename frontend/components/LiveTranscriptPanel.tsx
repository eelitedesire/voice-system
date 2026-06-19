'use client'

import { useEffect, useRef, useState } from 'react'

interface TranscriptBlock {
  speaker: string
  confidence: number
  text: string
  start_timestamp: string
  end_timestamp: string
  is_partial: boolean
  type?: string
}

interface LiveTranscriptPanelProps {
  isActive: boolean
  clientId: string
}

export default function LiveTranscriptPanel({ isActive, clientId }: LiveTranscriptPanelProps) {
  const [blocks, setBlocks] = useState<TranscriptBlock[]>([])
  const [overlaps, setOverlaps] = useState<any[]>([])
  const wsRef = useRef<WebSocket | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const processorRef = useRef<AudioWorkletNode | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const transcriptEndRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (isActive) {
      connectWebSocket()
      startAudioStreaming()
    } else {
      cleanup()
    }

    return () => cleanup()
  }, [isActive, clientId])

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [blocks])

  const connectWebSocket = () => {
    try {
      const ws = new WebSocket(`ws://localhost:8000/ws/stream/${clientId}`)
    
      ws.onopen = () => {
        console.log('WebSocket connected successfully')
      }
    
    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data)
        console.log('Received message:', data)
        
        if (data.type === 'transcript_update') {
        setBlocks(prev => {
          const updated = [...prev]
          
          if (updated.length > 0 && 
              updated[0].speaker === data.speaker && 
              updated[0].is_partial) {
            updated[0] = {
              speaker: data.speaker,
              confidence: data.confidence,
              text: updated[0].text + ' ' + data.text,
              start_timestamp: updated[0].start_timestamp,
              end_timestamp: data.timestamp,
              is_partial: data.is_partial
            }
          } else {
            updated.unshift({
              speaker: data.speaker,
              confidence: data.confidence,
              text: data.text,
              start_timestamp: data.timestamp,
              end_timestamp: data.timestamp,
              is_partial: data.is_partial
            })
          }
          
          return updated.slice(0, 50)
        })
      } else if (data.type === 'transcript_block') {
        setBlocks(prev => {
          const filtered = prev.filter(b => b.is_partial)
          return [{
            speaker: data.speaker,
            confidence: data.confidence,
            text: data.text,
            start_timestamp: data.start_timestamp,
            end_timestamp: data.end_timestamp,
            is_partial: false
          }, ...filtered].slice(0, 50)
        })
      } else if (data.type === 'overlap') {
        setOverlaps(prev => [...prev, data].slice(-10))
      }
    } catch (error) {
      console.error('Error parsing WebSocket message:', error)
    }
    }
    
    ws.onerror = (error) => {
      console.error('WebSocket error:', error)
    }
    
    ws.onclose = (event) => {
      console.log('WebSocket closed:', event.code, event.reason)
    }
    
    wsRef.current = ws
    } catch (error) {
      console.error('Failed to create WebSocket:', error)
    }
  }

  const startAudioStreaming = async () => {
    try {
      console.log('Requesting microphone access...')
      const stream = await navigator.mediaDevices.getUserMedia({ 
        audio: {
          sampleRate: 16000,
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true
        } 
      })
      
      console.log('Microphone access granted')
      streamRef.current = stream
      
      const audioContext = new AudioContext({ sampleRate: 16000 })
      audioContextRef.current = audioContext
      
      console.log('Loading AudioWorklet processor...')
      await audioContext.audioWorklet.addModule('/audio-processor.js')
      
      console.log('Creating audio pipeline...')
      const source = audioContext.createMediaStreamSource(stream)
      const workletNode = new AudioWorkletNode(audioContext, 'audio-stream-processor')
      processorRef.current = workletNode
      
      workletNode.port.onmessage = (event) => {
        if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
          const buffer = new Float32Array(event.data)
          wsRef.current.send(buffer.buffer)
        }
      }
      
      source.connect(workletNode)
      workletNode.connect(audioContext.destination)
      
      console.log('Audio streaming started successfully')
    } catch (error) {
      console.error('Error starting audio streaming:', error)
    }
  }

  const cleanup = () => {
    if (wsRef.current) {
      wsRef.current.close()
      wsRef.current = null
    }
    
    if (processorRef.current) {
      processorRef.current.disconnect()
      processorRef.current = null
    }
    
    if (audioContextRef.current) {
      audioContextRef.current.close()
      audioContextRef.current = null
    }
    
    if (streamRef.current) {
      streamRef.current.getTracks().forEach(track => track.stop())
      streamRef.current = null
    }
  }

  const getSpeakerColor = (speaker: string) => {
    if (speaker === 'Therapist') return '#1d9bf0'
    if (speaker === 'Client') return '#00ba7c'
    return '#71767b'
  }

  return (
    <div className="live-transcript-container">
      <div className="transcript-header">
        <h3>Live Transcript</h3>
        <div className="status-indicator">
          {isActive && (
            <>
              <div className="pulse-dot"></div>
              <span>Streaming</span>
            </>
          )}
        </div>
      </div>

      {overlaps.length > 0 && (
        <div className="overlap-alert">
          ⚠️ Overlapping speech detected: {overlaps[overlaps.length - 1].speakers.join(' & ')}
        </div>
      )}

      <div className="transcript-stream">
        {blocks.length === 0 ? (
          <div className="empty-state">
            {isActive ? 'Listening...' : 'Start recording to see live transcript'}
          </div>
        ) : (
          blocks.map((block, idx) => (
            <div 
              key={idx} 
              className={`transcript-block ${block.is_partial ? 'partial' : 'finalized'}`}
              style={{ borderLeftColor: getSpeakerColor(block.speaker) }}
            >
              <div className="block-header">
                <div className="speaker-info">
                  <span 
                    className="speaker-name"
                    style={{ color: getSpeakerColor(block.speaker) }}
                  >
                    {block.speaker}
                  </span>
                  <span className="confidence">
                    {(block.confidence * 100).toFixed(0)}%
                  </span>
                </div>
                <div className="timestamp-range">
                  {block.start_timestamp}
                  {block.end_timestamp !== block.start_timestamp && 
                    ` - ${block.end_timestamp}`
                  }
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
          background: #16181c;
          border-radius: 16px;
          padding: 20px;
          height: 600px;
          display: flex;
          flex-direction: column;
        }

        .transcript-header {
          display: flex;
          justify-content: space-between;
          align-items: center;
          margin-bottom: 20px;
          padding-bottom: 15px;
          border-bottom: 1px solid #2f3336;
        }

        .transcript-header h3 {
          margin: 0;
          font-size: 20px;
          font-weight: 700;
        }

        .status-indicator {
          display: flex;
          align-items: center;
          gap: 8px;
          font-size: 14px;
          color: #71767b;
        }

        .pulse-dot {
          width: 8px;
          height: 8px;
          background: #f91880;
          border-radius: 50%;
          animation: pulse 2s infinite;
        }

        @keyframes pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.5; }
        }

        .overlap-alert {
          background: #ffe7ba;
          color: #663c00;
          padding: 10px 15px;
          border-radius: 8px;
          margin-bottom: 15px;
          font-size: 14px;
          font-weight: 500;
        }

        .transcript-stream {
          flex: 1;
          overflow-y: auto;
          display: flex;
          flex-direction: column;
          gap: 15px;
        }

        .empty-state {
          display: flex;
          align-items: center;
          justify-content: center;
          height: 100%;
          color: #71767b;
          font-size: 16px;
        }

        .transcript-block {
          background: #1c1f23;
          border-radius: 12px;
          padding: 15px;
          border-left: 4px solid;
          transition: all 0.3s ease;
        }

        .transcript-block.partial {
          opacity: 0.8;
          background: #1a1d21;
        }

        .transcript-block.finalized {
          opacity: 1;
        }

        .block-header {
          display: flex;
          justify-content: space-between;
          align-items: center;
          margin-bottom: 10px;
        }

        .speaker-info {
          display: flex;
          align-items: center;
          gap: 10px;
        }

        .speaker-name {
          font-weight: 700;
          font-size: 15px;
        }

        .confidence {
          background: #2f3336;
          padding: 2px 8px;
          border-radius: 12px;
          font-size: 12px;
          color: #71767b;
        }

        .timestamp-range {
          font-size: 13px;
          color: #71767b;
        }

        .block-text {
          color: #e7e9ea;
          line-height: 1.5;
          font-size: 15px;
        }

        .typing-indicator {
          color: #1d9bf0;
          font-weight: bold;
        }

        .transcript-stream::-webkit-scrollbar {
          width: 8px;
        }

        .transcript-stream::-webkit-scrollbar-track {
          background: #16181c;
        }

        .transcript-stream::-webkit-scrollbar-thumb {
          background: #2f3336;
          border-radius: 4px;
        }

        .transcript-stream::-webkit-scrollbar-thumb:hover {
          background: #3d4144;
        }
      `}</style>
    </div>
  )
}
