'use client'

import * as Types from '@/lib/types'
import { formatTime } from '@/lib/api'

interface LiveMessageProps {
  message: Types.ChatMessage
}

export default function LiveMessage({ message }: LiveMessageProps) {
  const isSystem = message.speaker === 'System'
  const isPartial = message.isPartial
  const confidencePercent = Math.round(message.confidence * 100)

  return (
    <div
      className={`flex gap-3 animate-in fade-in slide-in-from-bottom ${
        isPartial ? 'opacity-75' : 'opacity-100'
      }`}
    >
      {/* Avatar */}
      {!isSystem && (
        <div
          className="w-10 h-10 rounded-full flex items-center justify-center flex-shrink-0 font-semibold text-sm text-white"
          style={{ backgroundColor: message.speakerColor }}
        >
          {message.speaker.slice(0, 2).toUpperCase()}
        </div>
      )}

      {/* Message Content */}
      <div className="flex-1 flex flex-col gap-1">
        {/* Header */}
        <div className="flex items-center gap-2">
          <span className="font-semibold text-sm">{message.speaker}</span>

          {!isSystem && (
            <>
              <span
                className={`text-xs px-2 py-0.5 rounded-full ${
                  confidencePercent >= 90
                    ? 'bg-green-900/50 text-green-300'
                    : confidencePercent >= 80
                      ? 'bg-yellow-900/50 text-yellow-300'
                      : 'bg-orange-900/50 text-orange-300'
                }`}
              >
                {confidencePercent}%
              </span>

              {isPartial && (
                <span className="text-xs text-blue-400 animate-pulse">
                  ●● ● (streaming)
                </span>
              )}
            </>
          )}

          <span className="text-xs text-gray-500 ml-auto">{message.timestamp}</span>
        </div>

        {/* Message Text */}
        <div className={`text-sm leading-relaxed ${isSystem ? 'text-gray-400 italic' : 'text-gray-100'}`}>
          {message.text}

          {isPartial && (
            <span className="ml-1 text-blue-400 animate-pulse">▌</span>
          )}
        </div>

        {/* Duration (for final messages) */}
        {!isPartial && message.endTime > message.startTime && (
          <div className="text-xs text-gray-500">
            {formatTime(message.startTime)} → {formatTime(message.endTime)}
          </div>
        )}
      </div>
    </div>
  )
}
