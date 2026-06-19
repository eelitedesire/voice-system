'use client'

import * as Types from '@/lib/types'
import { formatTime } from '@/lib/api'

interface AnalyticsDashboardProps {
  stats?: Types.ConversationSummary
  isLoading?: boolean
}

export default function AnalyticsDashboard({ stats, isLoading }: AnalyticsDashboardProps) {
  if (!stats) {
    return (
      <div className="bg-gradient-to-br from-gray-900/50 to-gray-800/50 backdrop-blur rounded-lg p-6 border border-gray-700">
        <h2 className="text-lg font-bold mb-6">Conversation Analytics</h2>
        <p className="text-gray-400 text-center py-8">
          {isLoading ? 'Loading statistics...' : 'Analytics will appear here'}
        </p>
      </div>
    )
  }

  // Calculate totals
  const totalSpeakers = stats.speakers.length
  const totalSegments = stats.num_segments
  const totalOverlaps = stats.num_overlaps
  const avgConfidence =
    totalSpeakers > 0
      ? Math.round(
          (Object.values(stats.speaker_stats).reduce(
            (sum, s) => sum + s.avg_confidence,
            0
          ) /
            totalSpeakers) *
            100
        )
      : 0

  // Find top speaker
  const topSpeaker = Object.entries(stats.speaker_stats).sort(
    ([, a], [, b]) => b.total_speaking_time - a.total_speaking_time
  )[0]

  return (
    <div className="space-y-4">
      {/* Overview Cards */}
      <div className="grid grid-cols-2 gap-3">
        {/* Duration */}
        <div className="bg-gradient-to-br from-blue-900/30 to-blue-800/20 backdrop-blur rounded-lg p-4 border border-blue-700/30">
          <p className="text-xs text-blue-300 mb-1">Duration</p>
          <p className="text-2xl font-bold">{formatTime(stats.duration)}</p>
        </div>

        {/* Speakers */}
        <div className="bg-gradient-to-br from-purple-900/30 to-purple-800/20 backdrop-blur rounded-lg p-4 border border-purple-700/30">
          <p className="text-xs text-purple-300 mb-1">Speakers</p>
          <p className="text-2xl font-bold">{totalSpeakers}</p>
        </div>

        {/* Segments */}
        <div className="bg-gradient-to-br from-green-900/30 to-green-800/20 backdrop-blur rounded-lg p-4 border border-green-700/30">
          <p className="text-xs text-green-300 mb-1">Segments</p>
          <p className="text-2xl font-bold">{totalSegments}</p>
        </div>

        {/* Overlaps */}
        <div className="bg-gradient-to-br from-orange-900/30 to-orange-800/20 backdrop-blur rounded-lg p-4 border border-orange-700/30">
          <p className="text-xs text-orange-300 mb-1">Overlaps</p>
          <p className="text-2xl font-bold">{totalOverlaps}</p>
        </div>
      </div>

      {/* Top Speaker */}
      {topSpeaker && (
        <div className="bg-gray-800/30 backdrop-blur rounded-lg p-4 border border-gray-700">
          <h3 className="text-xs font-semibold text-gray-400 mb-3 uppercase">
            Most Active Speaker
          </h3>
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <span className="font-semibold">{topSpeaker[0]}</span>
              <span className="text-xs text-gray-500 ml-auto">
                {formatTime(topSpeaker[1].total_speaking_time)}
              </span>
            </div>
            <div className="h-2 bg-gray-700 rounded-full overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-yellow-500 to-yellow-400"
                style={{
                  width: `${
                    (topSpeaker[1].total_speaking_time / stats.duration) * 100
                  }%`,
                }}
              />
            </div>
          </div>
        </div>
      )}

      {/* Speaker Stats Grid */}
      {Object.entries(stats.speaker_stats).length > 0 && (
        <div className="bg-gray-800/30 backdrop-blur rounded-lg p-4 border border-gray-700">
          <h3 className="text-xs font-semibold text-gray-400 mb-3 uppercase">
            Speaker Statistics
          </h3>

          <div className="space-y-3 max-h-48 overflow-y-auto">
            {Object.entries(stats.speaker_stats).map(([speakerId, stat]) => (
              <div key={speakerId} className="text-xs">
                <div className="flex items-center justify-between mb-1">
                  <span className="font-medium truncate">{speakerId}</span>
                  <span className="text-gray-500">{formatTime(stat.total_speaking_time)}</span>
                </div>

                <div className="grid grid-cols-2 gap-1 text-gray-400 text-xs">
                  <div>Words: {stat.word_count}</div>
                  <div>Confidence: {Math.round(stat.avg_confidence * 100)}%</div>
                  <div>Segments: {stat.segment_count}</div>
                  <div>Interruptions: {stat.interruption_count}</div>
                </div>

                <div className="h-1.5 bg-gray-700 rounded-full overflow-hidden mt-1.5">
                  <div
                    className="h-full bg-gradient-to-r from-blue-500 to-blue-400"
                    style={{ width: `${(stat.total_speaking_time / stats.duration) * 100}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Quick Metrics */}
      <div className="bg-gray-800/30 backdrop-blur rounded-lg p-4 border border-gray-700 text-xs space-y-2">
        <div className="flex justify-between">
          <span className="text-gray-400">Total Words</span>
          <span className="font-semibold">{stats.total_words}</span>
        </div>
        <div className="flex justify-between">
          <span className="text-gray-400">Avg Confidence</span>
          <span className="font-semibold">{avgConfidence}%</span>
        </div>
        <div className="flex justify-between">
          <span className="text-gray-400">Avg Segment Length</span>
          <span className="font-semibold">
            {formatTime(stats.duration / Math.max(1, stats.num_segments))}
          </span>
        </div>
      </div>
    </div>
  )
}
