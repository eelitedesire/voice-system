'use client'

import * as Types from '@/lib/types'
import { getSpeakerColor } from '@/lib/api'

interface SpeakerPanelProps {
  speakers: string[]
  activeSpeakers: Set<string>
  unknownSpeakers: Map<string, number>
  currentSpeaker: string | null
  currentConfidence: number
}

export default function SpeakerPanel({
  speakers,
  activeSpeakers,
  unknownSpeakers,
  currentSpeaker,
  currentConfidence,
}: SpeakerPanelProps) {
  const confidencePercent = Math.round(currentConfidence * 100)

  return (
    <div className="bg-gray-800/50 backdrop-blur rounded-lg p-4 border border-gray-700 flex flex-col gap-4 h-full overflow-hidden">
      {/* Current Speaker */}
      <div>
        <h3 className="text-xs font-semibold text-gray-400 mb-3 uppercase tracking-wider">
          Current Speaker
        </h3>

        {currentSpeaker ? (
          <div className="bg-gray-700/30 rounded-lg p-3 border border-gray-600">
            <div className="flex items-center gap-3">
              <div
                className="w-8 h-8 rounded-full flex items-center justify-center font-bold text-sm text-white flex-shrink-0"
                style={{ backgroundColor: getSpeakerColor(currentSpeaker) }}
              >
                {currentSpeaker.slice(0, 2).toUpperCase()}
              </div>

              <div className="flex-1 min-w-0">
                <p className="font-semibold text-sm truncate">{currentSpeaker}</p>
                <p className="text-xs text-gray-400">{confidencePercent}% confidence</p>
              </div>
            </div>

            {/* Confidence bar */}
            <div className="mt-2 h-1.5 bg-gray-600 rounded-full overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-blue-500 to-blue-400 transition-all duration-300"
                style={{ width: `${confidencePercent}%` }}
              />
            </div>
          </div>
        ) : (
          <div className="text-center py-4 text-gray-500 text-sm">Waiting for speech...</div>
        )}
      </div>

      {/* Enrolled Speakers */}
      <div className="flex-1 overflow-hidden flex flex-col">
        <h3 className="text-xs font-semibold text-gray-400 mb-2 uppercase tracking-wider">
          Enrolled Speakers
        </h3>

        <div className="flex-1 overflow-y-auto space-y-2 pr-2">
          {speakers.map((speaker) => (
            <div
              key={speaker}
              className={`rounded-lg p-2 text-xs transition-all ${
                currentSpeaker === speaker
                  ? 'bg-gray-600 border border-blue-500'
                  : activeSpeakers.has(speaker)
                    ? 'bg-gray-700/50 border border-gray-600'
                    : 'bg-gray-800/30 border border-gray-700'
              }`}
            >
              <div className="flex items-center gap-2">
                <div
                  className="w-6 h-6 rounded-full flex-shrink-0"
                  style={{ backgroundColor: getSpeakerColor(speaker) }}
                />
                <span className="truncate font-medium">{speaker}</span>
                {currentSpeaker === speaker && (
                  <span className="text-blue-400 ml-auto">●</span>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Unknown Speakers */}
      {unknownSpeakers.size > 0 && (
        <div className="flex-1 overflow-hidden flex flex-col">
          <h3 className="text-xs font-semibold text-gray-400 mb-2 uppercase tracking-wider">
            Unknown Speakers
          </h3>

          <div className="flex-1 overflow-y-auto space-y-2 pr-2">
            {Array.from(unknownSpeakers.entries()).map(([unknown, count]) => (
              <div
                key={unknown}
                className={`rounded-lg p-2 text-xs transition-all ${
                  currentSpeaker === unknown
                    ? 'bg-yellow-900/30 border border-yellow-600'
                    : 'bg-gray-800/30 border border-gray-700'
                }`}
              >
                <div className="flex items-center gap-2">
                  <div
                    className="w-6 h-6 rounded-full flex-shrink-0"
                    style={{ backgroundColor: getSpeakerColor(unknown) }}
                  />
                  <span className="truncate font-medium">{unknown}</span>
                  <span className="text-gray-500 ml-auto text-xs">({count})</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
