/**
 * API Client for Production Voice System
 *
 * Handles all communication with the backend API
 */

import * as Types from './types'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api'
const WS_URL = process.env.NEXT_PUBLIC_WS_URL || 'ws://localhost:8000/ws'

// ==================== REST API Client ====================

export class VoiceSystemAPI {
  /**
   * Check server health
   */
  static async getHealth(): Promise<Types.HealthResponse> {
    const response = await fetch(`${API_URL}/health`)
    if (!response.ok) throw new Error('Health check failed')
    return response.json()
  }

  // ==================== Speaker Management ====================

  /**
   * Get list of enrolled speakers
   */
  static async getSpeakers(): Promise<Types.SpeakersResponse> {
    const response = await fetch(`${API_URL}/speakers`)
    if (!response.ok) throw new Error('Failed to get speakers')
    return response.json()
  }

  /**
   * Enroll a new speaker
   */
  static async enrollSpeaker(
    audio: Blob,
    speakerName: string
  ): Promise<Types.ApiResponse<any>> {
    const formData = new FormData()
    formData.append('audio', audio, 'recording.raw')
    formData.append('speaker_name', speakerName)

    const response = await fetch(`${API_URL}/enroll`, {
      method: 'POST',
      body: formData,
    })

    if (!response.ok) throw new Error('Enrollment failed')
    return response.json()
  }

  /**
   * Remove all speakers
   */
  static async resetSpeakers(): Promise<Types.ApiResponse<any>> {
    const response = await fetch(`${API_URL}/reset`, {
      method: 'DELETE',
    })

    if (!response.ok) throw new Error('Reset failed')
    return response.json()
  }

  // ==================== Conversation Management ====================

  /**
   * Get full conversation data with all transcripts
   */
  static async getConversation(
    conversationId: string
  ): Promise<Types.ConversationData> {
    const response = await fetch(`${API_URL}/conversation/${conversationId}`)
    if (!response.ok) throw new Error('Failed to fetch conversation')
    return response.json()
  }

  /**
   * Get conversation summary with statistics
   */
  static async getConversationStats(
    conversationId: string
  ): Promise<Types.ConversationSummary> {
    const response = await fetch(
      `${API_URL}/conversation/${conversationId}/stats`
    )
    if (!response.ok) throw new Error('Failed to fetch stats')
    return response.json()
  }

  /**
   * Get statistics for a specific speaker in a conversation
   */
  static async getSpeakerStats(
    conversationId: string,
    speakerId: string
  ): Promise<Types.SpeakerStats> {
    const response = await fetch(
      `${API_URL}/conversation/${conversationId}/speaker/${speakerId}/stats`
    )
    if (!response.ok) throw new Error('Failed to fetch speaker stats')
    return response.json()
  }

  /**
   * Search transcripts in a conversation
   */
  static async searchConversation(
    conversationId: string,
    query: string,
    limit: number = 50
  ): Promise<Types.SearchResult> {
    const params = new URLSearchParams({
      query,
      limit: limit.toString(),
    })

    const response = await fetch(
      `${API_URL}/conversation/${conversationId}/search?${params}`
    )
    if (!response.ok) throw new Error('Search failed')
    return response.json()
  }

  /**
   * Relabel an unknown speaker
   */
  static async relabelSpeaker(
    conversationId: string,
    unknownSpeakerId: string,
    knownSpeakerId: string,
    knownSpeakerName: string
  ): Promise<Types.RelabelResponse> {
    const formData = new FormData()
    formData.append('unknown_speaker_id', unknownSpeakerId)
    formData.append('known_speaker_id', knownSpeakerId)
    formData.append('known_speaker_name', knownSpeakerName)

    const response = await fetch(
      `${API_URL}/conversation/${conversationId}/relabel-unknown`,
      {
        method: 'POST',
        body: formData,
      }
    )

    if (!response.ok) throw new Error('Relabeling failed')
    return response.json()
  }
}

// ==================== WebSocket Client ====================

export class VoiceStreamClient {
  private ws: WebSocket | null = null
  private clientId: string
  private messageHandlers: Set<(message: Types.PipelineMessage) => void> = new Set()
  private connectionHandlers: Set<() => void> = new Set()
  private disconnectionHandlers: Set<() => void> = new Set()
  private errorHandlers: Set<(error: Error) => void> = new Set()

  constructor(clientId: string) {
    this.clientId = clientId
  }

  /**
   * Connect to WebSocket stream
   */
  connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      try {
        this.ws = new WebSocket(`${WS_URL}/stream/${this.clientId}`)

        this.ws.onopen = () => {
          console.log('[WebSocket] Connected')
          this.connectionHandlers.forEach((handler) => handler())
          resolve()
        }

        this.ws.onmessage = (event) => {
          try {
            const message = JSON.parse(event.data)
            this.messageHandlers.forEach((handler) => handler(message))
          } catch (error) {
            console.error('[WebSocket] Error parsing message:', error)
          }
        }

        this.ws.onerror = (event) => {
          const error = new Error('WebSocket error')
          console.error('[WebSocket] Error:', error)
          this.errorHandlers.forEach((handler) => handler(error))
          reject(error)
        }

        this.ws.onclose = () => {
          console.log('[WebSocket] Disconnected')
          this.disconnectionHandlers.forEach((handler) => handler())
        }
      } catch (error) {
        reject(error)
      }
    })
  }

  /**
   * Disconnect from WebSocket
   */
  disconnect(): void {
    if (this.ws) {
      this.ws.close()
      this.ws = null
    }
  }

  /**
   * Send audio chunk to server
   */
  sendAudio(audioBuffer: Float32Array): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(audioBuffer.buffer)
    } else {
      console.warn('[WebSocket] Not connected, unable to send audio')
    }
  }

  /**
   * Subscribe to messages
   */
  onMessage(handler: (message: Types.PipelineMessage) => void): () => void {
    this.messageHandlers.add(handler)

    // Return unsubscribe function
    return () => {
      this.messageHandlers.delete(handler)
    }
  }

  /**
   * Subscribe to connection events
   */
  onConnected(handler: () => void): () => void {
    this.connectionHandlers.add(handler)
    return () => {
      this.connectionHandlers.delete(handler)
    }
  }

  /**
   * Subscribe to disconnection events
   */
  onDisconnected(handler: () => void): () => void {
    this.disconnectionHandlers.add(handler)
    return () => {
      this.disconnectionHandlers.delete(handler)
    }
  }

  /**
   * Subscribe to error events
   */
  onError(handler: (error: Error) => void): () => void {
    this.errorHandlers.add(handler)
    return () => {
      this.errorHandlers.delete(handler)
    }
  }

  /**
   * Check if connected
   */
  isConnected(): boolean {
    return this.ws !== null && this.ws.readyState === WebSocket.OPEN
  }
}

// ==================== Utility Functions ====================

/**
 * Format timestamp as HH:MM:SS
 */
export function formatTime(seconds: number): string {
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  const secs = Math.floor(seconds % 60)

  return [hours, minutes, secs]
    .map((n) => String(n).padStart(2, '0'))
    .join(':')
}

/**
 * Get color for speaker (deterministic based on speaker ID)
 */
export function getSpeakerColor(speakerId: string): string {
  const colors = [
    '#6366F1', // Indigo
    '#14B8A6', // Teal
    '#F97316', // Orange
    '#EC4899', // Pink
    '#F59E0B', // Amber
    '#3B82F6', // Blue
    '#10B981', // Emerald
    '#8B5CF6', // Violet
    '#EF4444', // Red
    '#06B6D4', // Cyan
  ]

  // Deterministic hash based on speaker ID
  let hash = 0
  for (let i = 0; i < speakerId.length; i++) {
    const char = speakerId.charCodeAt(i)
    hash = (hash << 5) - hash + char
    hash = hash & hash // Convert to 32-bit integer
  }

  const index = Math.abs(hash) % colors.length
  return colors[index]
}

/**
 * Get initials from speaker name
 */
export function getInitials(name: string): string {
  return name
    .split(' ')
    .map((word) => word[0])
    .join('')
    .toUpperCase()
    .slice(0, 2)
}

/**
 * Convert audio blob to Float32Array
 */
export async function blobToFloat32Array(blob: Blob): Promise<Float32Array> {
  const arrayBuffer = await blob.arrayBuffer()
  return new Float32Array(arrayBuffer)
}

/**
 * Create audio blob from Float32Array
 */
export function float32ArrayToBlob(array: Float32Array): Blob {
  return new Blob([array.buffer], { type: 'application/octet-stream' })
}
