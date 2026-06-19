'use client'

import { useState, useRef, useEffect } from 'react'
import SimpleLiveTranscript from '../components/SimpleLiveTranscript'

const API_URL = 'http://localhost:8000'

interface Speaker {
  id: string
  name: string
}

export default function Home() {
  const [activeTab, setActiveTab] = useState<'enroll' | 'realtime'>('enroll')
  const [speakers, setSpeakers] = useState<Speaker[]>([])
  const [enrolledSpeakers, setEnrolledSpeakers] = useState<string[]>([])
  const [recording, setRecording] = useState<string | null>(null)
  const [recordingTime, setRecordingTime] = useState<number>(0)
  const [realtimeActive, setRealtimeActive] = useState(false)
  const [clientId] = useState(() => `client_${Date.now()}`)
  const [message, setMessage] = useState<{ type: 'error' | 'success' | 'info', text: string } | null>(null)
  
  const audioChunksRef = useRef<Float32Array[]>([])
  const audioContextRef = useRef<AudioContext | null>(null)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const timerIntervalRef = useRef<NodeJS.Timeout | null>(null)

  useEffect(() => {
    fetchSpeakers()
  }, [])

  const fetchSpeakers = async () => {
    try {
      const res = await fetch(`${API_URL}/api/speakers`)
      const data = await res.json()
      setEnrolledSpeakers(data.speakers)
    } catch (error) {
      console.error('Error fetching speakers:', error)
    }
  }

  const addSpeaker = () => {
    if (speakers.length >= 2) {
      setMessage({ type: 'error', text: 'Maximum 2 speakers allowed' })
      return
    }
    const newSpeaker: Speaker = {
      id: `speaker_${Date.now()}`,
      name: ''
    }
    setSpeakers([...speakers, newSpeaker])
  }

  const checkBackendConnection = async () => {
    try {
      const res = await fetch(`${API_URL}/api/speakers`)
      return res.ok
    } catch (error) {
      return false
    }
  }

  const updateSpeakerName = (id: string, name: string) => {
    setSpeakers(speakers.map(s => s.id === id ? { ...s, name } : s))
  }

  const removeSpeaker = (id: string) => {
    setSpeakers(speakers.filter(s => s.id !== id))
  }

  const startRecording = async (speakerId: string) => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      
      const audioContext = new AudioContext({ sampleRate: 16000 })
      audioContextRef.current = audioContext
      const source = audioContext.createMediaStreamSource(stream)
      const processor = audioContext.createScriptProcessor(4096, 1, 1)
      
      audioChunksRef.current = []
      
      processor.onaudioprocess = (e) => {
        const inputData = e.inputBuffer.getChannelData(0)
        audioChunksRef.current.push(new Float32Array(inputData))
      }
      
      source.connect(processor)
      processor.connect(audioContext.destination)
      
      mediaRecorderRef.current = { stream, stop: () => {} } as any
      setRecording(speakerId)
      setRecordingTime(0)
      
      timerIntervalRef.current = setInterval(() => {
        setRecordingTime(prev => prev + 1)
      }, 1000)
    } catch (error) {
      setMessage({ type: 'error', text: 'Microphone access denied' })
    }
  }

  const enrollSpeaker = async (speakerId: string) => {
    const speaker = speakers.find(s => s.id === speakerId)
    if (!speaker || !speaker.name.trim()) {
      setMessage({ type: 'error', text: 'Please enter a speaker name' })
      return
    }

    if (timerIntervalRef.current) {
      clearInterval(timerIntervalRef.current)
      timerIntervalRef.current = null
    }

    if (audioContextRef.current) {
      audioContextRef.current.close()
      audioContextRef.current = null
    }
    
    mediaRecorderRef.current?.stream.getTracks().forEach(track => track.stop())
    setRecording(null)
    const duration = recordingTime
    setRecordingTime(0)
    
    const chunks = audioChunksRef.current
    audioChunksRef.current = []
    
    if (chunks.length === 0) {
      setMessage({ type: 'error', text: 'No audio recorded' })
      return
    }

    // Check duration (need 8+ seconds)
    if (duration < 8) {
      setMessage({ type: 'error', text: `Recording too short (${duration}s). Need at least 8 seconds for accurate voice profile.` })
      return
    }
    
    const totalLength = chunks.reduce((acc, chunk) => acc + chunk.length, 0)
    const combined = new Float32Array(totalLength)
    let offset = 0
    for (const chunk of chunks) {
      combined.set(chunk, offset)
      offset += chunk.length
    }

    console.log(`Enrollment: ${speaker.name}, ${duration}s, ${totalLength} samples (${(totalLength/16000).toFixed(1)}s audio)`)
    
    const blob = new Blob([combined.buffer], { type: 'application/octet-stream' })
    const formData = new FormData()
    formData.append('audio', blob, 'recording.raw')
    formData.append('speaker_name', speaker.name)

    setMessage({ type: 'info', text: `Processing ${speaker.name} (${duration}s)...` })

    try {
      const res = await fetch(`${API_URL}/api/enroll`, {
        method: 'POST',
        body: formData,
      })
      const data = await res.json()
      
      if (data.success) {
        const embeddingInfo = data.embedding_count ? ` with ${data.embedding_count} voice samples` : ''
        setMessage({ type: 'success', text: `${speaker.name} enrolled successfully${embeddingInfo}` })
        await fetchSpeakers()
      } else {
        setMessage({ type: 'error', text: data.message || 'Enrollment failed' })
      }
    } catch (error) {
      console.error('Enrollment error:', error)
      setMessage({ type: 'error', text: 'Network error during enrollment' })
    }
  }

  const startRealtimeSession = async () => {
    const connected = await checkBackendConnection()
    if (!connected) {
      setMessage({ type: 'error', text: 'Backend not responding. Please start the backend server.' })
      return
    }
    setRealtimeActive(true)
  }

  const stopRealtimeSession = () => {
    setRealtimeActive(false)
  }

  const resetSpeakers = async () => {
    if (!confirm('Remove all enrolled speakers?')) return
    
    try {
      await fetch(`${API_URL}/api/reset`, { method: 'DELETE' })
      setEnrolledSpeakers([])
      setSpeakers([])
      setMessage({ type: 'info', text: 'All speakers removed' })
    } catch (error) {
      setMessage({ type: 'error', text: 'Failed to reset speakers' })
    }
  }

  const getSpeakerColor = (index: number) => {
    const colors = ['#6366F1', '#14B8A6', '#F97316', '#EC4899', '#F59E0B', '#3B82F6']
    return colors[index % colors.length]
  }

  const canStartSession = enrolledSpeakers.length >= 2

  return (
    <div className="container">
      <div className="top-bar">
        <div className="logo">
          <svg viewBox="0 0 40 40" fill="none" xmlns="http://www.w3.org/2000/svg">
            <rect width="40" height="40" rx="8" fill="#6366F1"/>
            <path d="M13 18C13 15.2386 15.2386 13 18 13C20.7614 13 23 15.2386 23 18V22C23 24.7614 20.7614 27 18 27C15.2386 27 13 24.7614 13 22V18Z" fill="white"/>
            <path d="M23 18C23 15.2386 25.2386 13 28 13C30.7614 13 33 15.2386 33 18V22C33 24.7614 30.7614 27 28 27C25.2386 27 23 24.7614 23 22V18Z" fill="white" opacity="0.6"/>
          </svg>
        </div>
        <div style={{ flex: 1 }}>
          <div className="app-title">VoiceID</div>
          <div className="app-sub">Speaker Diarization</div>
        </div>
      </div>
      
      <div className="tabs">
        <button 
          className={`tab ${activeTab === 'enroll' ? 'active' : ''}`}
          onClick={() => setActiveTab('enroll')}
        >
          Enrollment
        </button>
        <button 
          className={`tab ${activeTab === 'realtime' ? 'active' : ''}`}
          onClick={() => setActiveTab('realtime')}
          disabled={!canStartSession}
        >
          Live Session
        </button>
      </div>

      {message && (
        <div className={`info-box ${message.type}`}>
          {message.text}
        </div>
      )}

      {activeTab === 'enroll' && (
        <div>
          <p className="enroll-intro">
            Add speakers and record at least 8 seconds of clear speech for each to create their voice profile.
          </p>
          
          <div>
            {speakers.map((speaker, index) => {
              const isEnrolled = enrolledSpeakers.includes(speaker.name)
              const isRecording = recording === speaker.id
              
              return (
                <div 
                  key={speaker.id} 
                  className={`speaker-card ${
                    isEnrolled ? 'enrolled' : ''
                  } ${isRecording ? 'recording' : ''}`}
                >
                  <div className="speaker-header">
                    <div 
                      className="speaker-avatar" 
                      style={{ 
                        background: getSpeakerColor(index) + '20', 
                        color: getSpeakerColor(index) 
                      }}
                    >
                      {speaker.name ? speaker.name[0].toUpperCase() : '?'}
                    </div>
                    <div className="speaker-info">
                      <input
                        type="text"
                        className="speaker-name-input"
                        placeholder="Enter speaker name"
                        value={speaker.name}
                        onChange={(e) => updateSpeakerName(speaker.id, e.target.value)}
                        disabled={isEnrolled}
                      />
                      <div className="speaker-desc">Voice Profile</div>
                    </div>
                    <span className="status-badge">
                      {isEnrolled ? '✓ Ready' : isRecording ? 'Recording...' : 'Not Enrolled'}
                    </span>
                  </div>
                  
                  {isRecording && (
                    <div className="recording-timer">
                      ⏱ {recordingTime}s {recordingTime < 8 ? `(need ${8 - recordingTime}s more)` : '✓'}
                    </div>
                  )}
                  
                  <div style={{ display: 'flex', gap: '8px' }}>
                    {isRecording ? (
                      <button 
                        className="btn recording"
                        onClick={() => enrollSpeaker(speaker.id)}
                        style={{ flex: 1 }}
                      >
                        ⏹ Stop & Save
                      </button>
                    ) : (
                      <button 
                        className="btn"
                        onClick={() => startRecording(speaker.id)}
                        disabled={recording !== null || !speaker.name.trim()}
                        style={{ flex: 1 }}
                      >
                        🎤 Record Voice
                      </button>
                    )}
                    {!isEnrolled && (
                      <button
                        className="btn-remove"
                        onClick={() => removeSpeaker(speaker.id)}
                        title="Remove speaker"
                      >
                        ×
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>

          <button 
            className="add-speaker-btn"
            onClick={addSpeaker}
            disabled={speakers.length >= 2}
          >
            + Add Speaker
          </button>

          {canStartSession && (
            <div className="ready-box">
              ✓ All speakers enrolled. Switch to Live Session to begin.
            </div>
          )}

          {enrolledSpeakers.length > 0 && (
            <button 
              className="btn btn-danger"
              onClick={resetSpeakers}
            >
              🗑 Reset All Speakers
            </button>
          )}
        </div>
      )}

      {activeTab === 'realtime' && (
        <div>
          {!canStartSession && (
            <div className="info-box error">
              ⚠️ Please enroll at least 2 speakers before starting
            </div>
          )}

          <div className="controls">
            {!realtimeActive ? (
              <button 
                className="btn btn-primary"
                onClick={startRealtimeSession}
                disabled={!canStartSession}
                style={{ flex: 1 }}
              >
                🎤 Start Live Session
              </button>
            ) : (
              <>
                <div className="recording-indicator">
                  <div className="pulse"></div>
                  Live Streaming
                </div>
                <button 
                  className="btn btn-danger"
                  onClick={stopRealtimeSession}
                >
                  ⏹ Stop
                </button>
              </>
            )}
          </div>

          <SimpleLiveTranscript isActive={realtimeActive} clientId={clientId} enrolledSpeakers={enrolledSpeakers} />
        </div>
      )}
    </div>
  )
}
