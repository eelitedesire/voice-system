'use client'

import { useEffect, useRef, useState } from 'react'
import * as Types from '@/lib/types'
import { VoiceStreamClient, getSpeakerColor, formatTime } from '@/lib/api'
import LiveMessage from './LiveMessage'
import SpeakerPanel from './SpeakerPanel'
import AnalyticsDashboard from './AnalyticsDashboard'

interface ConversationViewProps {
  clientId: string
  enrolledSpeakers: string[]
  onConversationEnd?: (stats: Types.ConversationSummary) => void
}

export default function ConversationView({
  clientId,
  enrolledSpeakers,
  onConversationEnd,
}: ConversationViewProps) {
  const [isRecording, setIsRecording] = useState(false)
  const [messages, setMessages] = useState<Types.ChatMessage[]>([])
  const [activeSpeakers, setActiveSpeakers] = useState<Set<string>>(new Set())
  const [unknownSpeakers, setUnknownSpeakers] = useState<Map<string, number>>(new Map())
  const [overlaps, setOverlaps] = useState<Types.OverlapEvent[]>([])
  const [stats, setStats] = useState<Types.ConversationSummary | null>(null)
  const [currentSpeaker, setCurrentSpeaker] = useState<string | null>(null)
  const [currentConfidence, setCurrentConfidence] = useState(0)
  const [sessionTime, setSessionTime] = useState(0)
  const [error, setError] = useState<string | null>(null)

  const streamClient = useRef<VoiceStreamClient | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const processorRef = useRef<AudioWorkletNode | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const sessionStartRef = useRef<number>(Date.now())
  const conversationIdRef = useRef<string | null>(null)

  // ==================== Setup ====================

  useEffect(() => {
    const initializeStream = async () => {
      try {
        streamClient.current = new VoiceStreamClient(clientId)
        await streamClient.current.connect()
        setIsRecording(true)

        // Subscribe to messages
        const unsubMessage = streamClient.current.onMessage((message) => {
          handlePipelineMessage(message)
        })

        const unsubDisconnect = streamClient.current.onDisconnected(() => {
          setIsRecording(false)
        })

        const unsubError = streamClient.current.onError((error) => {
          setError(error.message)
          setIsRecording(false)
        })

        // Start audio capture
        await startAudioCapture()

        return () => {
          unsubMessage()
          unsubDisconnect()
          unsubError()
          stopAudioCapture()
          streamClient.current?.disconnect()
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to initialize stream')
        setIsRecording(false)
      }
    }

    initializeStream()
  }, [clientId])

  // Update session time
  useEffect(() => {
    const interval = setInterval(() => {
      setSessionTime(Math.floor((Date.now() - sessionStartRef.current) / 1000))
    }, 100)

    return () => clearInterval(interval)
  }, [])

  // Auto-scroll to latest message
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  // ==================== Audio Capture ====================

  const startAudioCapture = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          sampleRate: 16000,
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
        },
      })

      streamRef.current = stream

      const audioContext = new AudioContext({ sampleRate: 16000 })
      audioContextRef.current = audioContext

      // Load audio worklet
      await audioContext.audioWorklet.addModule('/audio-processor.js')

      const source = audioContext.createMediaStreamSource(stream)
      const workletNode = new AudioWorkletNode(audioContext, 'audio-stream-processor')
      processorRef.current = workletNode

      workletNode.port.onmessage = (event) => {
        if (streamClient.current?.isConnected()) {
          const audioBuffer = new Float32Array(event.data)
          streamClient.current.sendAudio(audioBuffer)
        }
      }

      source.connect(workletNode)
      workletNode.connect(audioContext.destination)
    } catch (err) {
      setError('Failed to access microphone')
    }
  }

  const stopAudioCapture = () => {
    if (processorRef.current) {
      processorRef.current.disconnect()
      processorRef.current = null
    }

    if (audioContextRef.current) {
      audioContextRef.current.close()
      audioContextRef.current = null
    }

    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop())
      streamRef.current = null
    }
  }

  // ==================== Message Handling ====================

  const handlePipelineMessage = (message: Types.PipelineMessage) => {
    switch (message.type) {
      case 'partial_transcript':
        handlePartialTranscript(message as Types.PartialTranscriptMessage)
        break

      case 'final_transcript':
        handleFinalTranscript(message as Types.FinalTranscriptMessage)
        break

      case 'speaker_change':
        handleSpeakerChange(message as Types.SpeakerChangeMessage)
        break

      case 'overlap':
        handleOverlap(message as Types.OverlapMessage)
        break

      case 'unknown_promoted':
        handleUnknownPromoted(message as Types.UnknownPromotedMessage)
        break

      default:
        console.log('Unknown message type:', message.type)
    }
  }

  const handlePartialTranscript = (msg: Types.PartialTranscriptMessage) => {
    const speaker = msg.speaker || 'Unknown'

    setMessages((prev) => {
      // Check if last message is from same speaker and partial
      const lastMessage = prev[prev.length - 1]

      if (lastMessage && lastMessage.speaker === speaker && lastMessage.isPartial) {
        // Update existing partial message
        return [
          ...prev.slice(0, -1),
          {
            ...lastMessage,
            text: lastMessage.text + ' ' + msg.text,
            confidence: msg.confidence,
          },
        ]
      }

      // Create new partial message
      return [
        ...prev,
        {
          id: `msg_${Date.now()}`,
          speaker,
          speakerColor: getSpeakerColor(speaker),
          text: msg.text,
          confidence: msg.confidence,
          startTime: msg.session_time || 0,
          endTime: msg.session_time || 0,
          isPartial: true,
          isFinal: false,
          timestamp: new Date().toLocaleTimeString(),
        },
      ]
    })

    setCurrentSpeaker(speaker)
    setCurrentConfidence(msg.confidence)
    updateActiveSpeaker(speaker)
  }

  const handleFinalTranscript = (msg: Types.FinalTranscriptMessage) => {
    const speaker = msg.speaker || 'Unknown'

    setMessages((prev) => [
      ...prev,
      {
        id: `msg_${Date.now()}`,
        speaker,
        speakerColor: getSpeakerColor(speaker),
        text: msg.text,
        confidence: msg.confidence,
        startTime: msg.start_time || 0,
        endTime: msg.end_time || 0,
        isPartial: false,
        isFinal: true,
        timestamp: new Date().toLocaleTimeString(),
      },
    ])

    updateActiveSpeaker(speaker)
  }

  const handleSpeakerChange = (msg: Types.SpeakerChangeMessage) => {
    setCurrentSpeaker(msg.new_speaker)
    setCurrentConfidence(msg.confidence)
    updateActiveSpeaker(msg.new_speaker)
  }

  const handleOverlap = (msg: Types.OverlapMessage) => {
    const overlap: Types.OverlapEvent = {
      id: `ovl_${Date.now()}`,
      conversation_id: conversationIdRef.current || '',
      speakers: msg.speakers,
      start_time: msg.start_time || 0,
      end_time: msg.end_time || 0,
      duration: (msg.end_time || 0) - (msg.start_time || 0),
      confidence: msg.confidence,
      segment_count: 0,
      created_at: new Date().toISOString(),
    }

    setOverlaps((prev) => [...prev, overlap])

    // Mark speakers as in overlap
    msg.speakers.forEach((speaker) => {
      updateActiveSpeaker(speaker)
    })
  }

  const handleUnknownPromoted = (msg: Types.UnknownPromotedMessage) => {
    // Remove from unknown speakers
    setUnknownSpeakers((prev) => {
      const next = new Map(prev)
      next.delete(msg.old_id)
      return next
    })

    // Add system message
    setMessages((prev) => [
      ...prev,
      {
        id: `sys_${Date.now()}`,
        speaker: 'System',
        speakerColor: '#999999',
        text: `${msg.old_id} promoted to ${msg.new_id}`,
        confidence: 1.0,
        startTime: 0,
        endTime: 0,
        isPartial: false,
        isFinal: true,
        timestamp: new Date().toLocaleTimeString(),
      },
    ])
  }

  const updateActiveSpeaker = (speaker: string) => {
    setActiveSpeakers((prev) => new Set([...prev, speaker]))

    if (speaker.startsWith('Unknown_')) {
      setUnknownSpeakers((prev) => {
        const next = new Map(prev)
        next.set(speaker, (next.get(speaker) || 0) + 1)
        return next
      })
    }
  }

  // ==================== UI ====================

  return (
    <div className="h-screen flex flex-col bg-gradient-to-br from-gray-900 to-gray-800 text-white">
      {/* Header */}
      <div className="flex-shrink-0 border-b border-gray-700 px-6 py-4 bg-gray-900/50 backdrop-blur">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-4">
            <div
              className={`w-3 h-3 rounded-full ${
                isRecording ? 'bg-green-500 animate-pulse' : 'bg-red-500'
              }`}
            />
            <div>
              <h1 className="text-2xl font-bold">Live Conversation</h1>
              <p className="text-sm text-gray-400">
                {formatTime(sessionTime)} • {messages.length} messages
              </p>
            </div>
          </div>

          {error && (
            <div className="text-red-400 text-sm">{error}</div>
          )}
        </div>
      </div>

      {/* Main Content */}
      <div className="flex-1 flex gap-4 overflow-hidden p-4">
        {/* Messages */}
        <div className="flex-1 flex flex-col overflow-hidden">
          <div className="flex-1 overflow-y-auto space-y-2 pr-4">
            {messages.length === 0 ? (
              <div className="flex items-center justify-center h-full text-gray-500">
                <div className="text-center">
                  <p className="text-lg mb-2">🎤 Listening...</p>
                  <p className="text-sm">Start speaking to see live transcript</p>
                </div>
              </div>
            ) : (
              <>
                {messages.map((msg) => (
                  <LiveMessage key={msg.id} message={msg} />
                ))}
                <div ref={messagesEndRef} />
              </>
            )}
          </div>
        </div>

        {/* Sidebar */}
        <div className="w-80 flex flex-col gap-4 overflow-hidden">
          {/* Speaker Panel */}
          <SpeakerPanel
            speakers={enrolledSpeakers}
            activeSpeakers={activeSpeakers}
            unknownSpeakers={unknownSpeakers}
            currentSpeaker={currentSpeaker}
            currentConfidence={currentConfidence}
          />

          {/* Analytics Dashboard */}
          {overlaps.length > 0 && (
            <div className="bg-gray-800/50 backdrop-blur rounded-lg p-4 border border-gray-700">
              <h3 className="font-semibold mb-2 text-sm">Recent Overlaps</h3>
              <div className="space-y-1 text-xs">
                {overlaps.slice(-3).map((overlap) => (
                  <div key={overlap.id} className="text-gray-400">
                    {overlap.speakers.join(' & ')} ({formatTime(overlap.duration)})
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
