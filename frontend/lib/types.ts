/**
 * TypeScript Types for Production Voice System
 *
 * Defines all types used throughout the frontend application
 */

// ==================== Conversation Types ====================

export interface Conversation {
  id: string
  session_start: number
  session_end?: number
  duration?: number
  num_speakers: number
  num_unknown_speakers: number
  num_overlaps: number
  total_words: number
}

export interface TranscriptSegment {
  id: string
  conversation_id: string
  speaker_id: string
  text: string
  start_time: number
  end_time: number
  duration: number
  confidence: number
  is_partial: boolean
  word_count: number
  version: number
  is_final: boolean
  created_at: string
  updated_at?: string
}

export interface ConversationData {
  conversation: Conversation
  transcripts: TranscriptSegment[]
  overlaps: OverlapEvent[]
}

export interface ConversationSummary {
  id: string
  duration: number
  speakers: string[]
  speaker_stats: Record<string, SpeakerStats>
  num_segments: number
  num_overlaps: number
  total_words: number
}

// ==================== Speaker Types ====================

export interface Speaker {
  id: string
  name: string
  status: 'known' | 'unknown' | 'pending'
  created_at: string
  last_seen?: string
  metadata?: Record<string, any>
}

export interface SpeakerStats {
  speaker_id: string
  total_speaking_time: number
  word_count: number
  segment_count: number
  avg_confidence: number
  interruption_count: number
  overlap_count: number
  first_speech: number
  last_speech: number
}

export interface SpeakersResponse {
  speakers: string[]
  count: number
  unknown_speakers: number
}

// ==================== WebSocket Types ====================

export interface WebSocketMessage {
  type: string
  timestamp?: string
  session_time?: number
  [key: string]: any
}

export interface PartialTranscriptMessage extends WebSocketMessage {
  type: 'partial_transcript'
  speaker: string
  text: string
  confidence: number
  is_partial: true
}

export interface FinalTranscriptMessage extends WebSocketMessage {
  type: 'final_transcript'
  speaker: string
  text: string
  confidence: number
  start_time: number
  end_time: number
  is_partial: false
}

export interface SpeakerChangeMessage extends WebSocketMessage {
  type: 'speaker_change'
  previous_speaker: string | null
  new_speaker: string
  confidence: number
}

export interface OverlapMessage extends WebSocketMessage {
  type: 'overlap'
  speakers: string[]
  confidence: number
  start_time: number
  end_time: number
}

export interface UnknownPromotedMessage extends WebSocketMessage {
  type: 'unknown_promoted'
  old_id: string
  new_id: string
  embedding_count: number
}

export type PipelineMessage =
  | PartialTranscriptMessage
  | FinalTranscriptMessage
  | SpeakerChangeMessage
  | OverlapMessage
  | UnknownPromotedMessage

// ==================== Overlap Types ====================

export interface OverlapEvent {
  id: string
  conversation_id: string
  speakers: string[]
  start_time: number
  end_time: number
  duration: number
  confidence: number
  segment_count: number
  created_at: string
}

// ==================== Event Types ====================

export interface SystemEvent {
  id: string
  conversation_id: string
  event_type: 'speaker_change' | 'unknown_promoted' | 'relabel' | 'overlap'
  speaker_id?: string
  data: Record<string, any>
  timestamp: number
  created_at: string
}

// ==================== UI State Types ====================

export interface ChatMessage {
  id: string
  speaker: string
  speakerColor: string
  text: string
  confidence: number
  startTime: number
  endTime: number
  isPartial: boolean
  isFinal: boolean
  timestamp: string
}

export interface StreamingMessage extends ChatMessage {
  isPartial: true
}

export interface FinalMessage extends ChatMessage {
  isFinal: true
  isPartial: false
}

export interface LiveStreamState {
  isConnected: boolean
  clientId: string
  conversationId?: string
  messages: ChatMessage[]
  currentSpeaker?: string
  currentConfidence: number
  activeSpeakers: Set<string>
  unknownSpeakers: Map<string, number> // Unknown_X -> count
  overlaps: OverlapEvent[]
  stats?: ConversationSummary
}

export interface SpeakerInfo {
  id: string
  name: string
  color: string
  speakingTime: number
  wordCount: number
  confidence: number
  isActive: boolean
  isUnknown: boolean
}

export interface DashboardStats {
  totalDuration: number
  numSpeakers: number
  numSegments: number
  numOverlaps: number
  totalWords: number
  speakerStats: Record<string, SpeakerStats>
}

// ==================== API Response Types ====================

export interface ApiResponse<T> {
  success?: boolean
  data?: T
  error?: string
  message?: string
}

export interface HealthResponse {
  status: string
  pipeline: Record<string, any>
  database: {
    path: string
    ready: boolean
  }
  config: Record<string, any>
}

export interface SearchResult {
  results: TranscriptSegment[]
  count: number
}

export interface RelabelResponse {
  success: boolean
  message: string
}

// ==================== Hook Types ====================

export interface UseWebSocketOptions {
  clientId: string
  onMessage?: (message: PipelineMessage) => void
  onConnected?: () => void
  onDisconnected?: () => void
  onError?: (error: Error) => void
}

export interface UseConversationOptions {
  conversationId: string
  onLoaded?: (data: ConversationData) => void
  onError?: (error: Error) => void
}

// ==================== Utility Types ====================

export type SpeakerColor = string

export interface ColorScheme {
  [speakerId: string]: SpeakerColor
}

export interface TimeFormat {
  hours: number
  minutes: number
  seconds: number
  milliseconds: number
}
