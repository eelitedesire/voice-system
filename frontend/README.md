# Production Voice System - Frontend

Modern React/Next.js frontend for real-time speech diarization with WhatsApp-style chat interface.

## Project Structure

```
frontend/
├── src/
│   ├── app/
│   │   ├── layout.tsx          # Root layout
│   │   ├── page.tsx            # Main page (enrollment + live view)
│   │   └── globals.css         # Global styles
│   │
│   ├── components/
│   │   ├── ConversationView.tsx     # Main chat interface (Phase 3)
│   │   ├── LiveMessage.tsx          # Message bubble component (Phase 3)
│   │   ├── SpeakerPanel.tsx         # Speaker sidebar (Phase 3)
│   │   ├── AnalyticsDashboard.tsx   # Statistics panel (Phase 3)
│   │   └── LiveTranscriptPanel.tsx  # Keep from Phase 1
│   │
│   └── lib/
│       ├── types.ts            # TypeScript type definitions
│       └── api.ts              # API client and WebSocket handler
│
├── public/
│   ├── audio-processor.js      # Audio worklet processor
│   └── favicon.ico
│
├── package.json
├── tsconfig.json
├── next.config.js
└── tailwind.config.ts
```

## Key Features

### Real-Time Chat Interface ✨
- **WhatsApp-style messaging** - Each speaker gets a separate message bubble
- **Streaming transcripts** - Partial text updates in real-time
- **Animated indicators** - Shows when speech is being processed
- **Color-coded speakers** - Consistent colors per speaker

### Speaker Management 👥
- **Enrolled speaker tracking** - Shows all active speakers
- **Unknown speaker detection** - Automatically creates Unknown_1, Unknown_2, ...
- **Current speaker highlight** - Visual indicator of who's speaking
- **Confidence display** - Shows identification confidence for each message

### Live Analytics 📊
- **Real-time statistics** - Speaking time, word count, confidence
- **Conversation metrics** - Duration, segments, overlaps
- **Top speaker ranking** - Shows who's talking most
- **Overlap tracking** - Records when multiple people speak simultaneously

### Conversation Timeline 📝
- **Full transcript history** - Scroll through entire conversation
- **Speaker attribution** - Every segment attributed to correct speaker
- **Timestamps** - Know exactly when each segment occurred
- **Search support** - Find specific words or speakers

## Getting Started

### Install Dependencies
```bash
npm install
```

### Environment Variables
Create `.env.local`:
```
NEXT_PUBLIC_API_URL=http://localhost:8000/api
NEXT_PUBLIC_WS_URL=ws://localhost:8000/ws
```

### Development Server
```bash
npm run dev
# Open http://localhost:3000
```

### Production Build
```bash
npm run build
npm start
```

## Components

### ConversationView (Phase 3)
Main chat interface component. Features:
- Real-time message streaming
- WebSocket audio capture
- Live speaker tracking
- Overlap detection UI
- Analytics sidebar

### LiveMessage
Individual message bubble with:
- Speaker avatar and name
- Confidence score indicator
- Streaming animation
- Timestamp
- Duration for final messages

### SpeakerPanel
Sidebar component showing:
- Current active speaker
- All enrolled speakers
- Unknown speakers with counts
- Visual status indicators

### AnalyticsDashboard
Statistics panel displaying:
- Conversation overview (duration, speakers, segments)
- Speaker statistics (speaking time, words, confidence)
- Top speaker highlighting
- Quick metrics

### LiveTranscriptPanel (Phase 1)
Legacy component kept for compatibility:
- Simple transcript display
- Basic speaker tracking
- Overlap alerts

## API Integration

### REST API
```typescript
// Get conversation history
const conv = await VoiceSystemAPI.getConversation(conversationId)

// Search transcripts
const results = await VoiceSystemAPI.searchConversation(conversationId, query)

// Get speaker stats
const stats = await VoiceSystemAPI.getSpeakerStats(conversationId, speakerId)

// Relabel unknown speaker
await VoiceSystemAPI.relabelSpeaker(conversationId, unknownId, knowspeakerId, name)
```

### WebSocket
```typescript
const client = new VoiceStreamClient(clientId)
await client.connect()

client.onMessage((msg) => {
  if (msg.type === 'partial_transcript') {
    // Update UI with streaming text
  }
  if (msg.type === 'speaker_change') {
    // Update current speaker
  }
  if (msg.type === 'overlap') {
    // Show overlap alert
  }
})

client.sendAudio(audioBuffer)
```

## Styling

### Tailwind CSS
Uses Tailwind for responsive, modern design:
- Dark theme (gray-900 background)
- Gradient overlays
- Smooth animations
- Mobile-responsive layout

### Color System
- **Primary**: Blue (#6366F1)
- **Success**: Green (#10B981)
- **Warning**: Orange (#F97316)
- **Error**: Red (#EF4444)
- **Speaker colors**: Deterministic based on speaker ID

## TypeScript Types

Complete type definitions in `lib/types.ts`:
- `Conversation` - Session data
- `TranscriptSegment` - Attributed speech
- `Speaker` - Speaker profile
- `SpeakerStats` - Speaker analytics
- `ChatMessage` - UI message representation
- `WebSocketMessage` - Pipeline events
- And many more...

## Performance

- **Fast rendering** - React memo optimization
- **Efficient updates** - Only re-render changed messages
- **Lazy loading** - Load conversation history on demand
- **WebSocket optimization** - Batched audio frames
- **Memory management** - Limit stored messages (last 100)

## Browser Support

- Chrome/Edge 90+
- Firefox 88+
- Safari 14+
- Mobile browsers (iOS Safari, Chrome Mobile)

## Development Tips

### Hot Reload
```bash
npm run dev
# Changes auto-reload without server restart
```

### Debug WebSocket
```typescript
// In browser console
window.DEBUG_WS = true
// Shows all WebSocket messages
```

### Inspect Types
```bash
# Check TypeScript compilation
npm run build
```

## Common Issues

### WebSocket Connection Failed
- Check backend is running (`http://localhost:8000/api/health`)
- Verify API URL in `.env.local`
- Check browser console for CORS errors

### No Audio Capture
- Ensure microphone permission granted
- Check audio device works (test in system settings)
- Check browser audio permissions

### Slow Message Updates
- Check network latency (WebSocket tab in DevTools)
- Verify CPU usage (might be throttling)
- Try reducing analytics update frequency

## Production Deployment

### Docker
```dockerfile
FROM node:18-alpine
WORKDIR /app
COPY . .
RUN npm install && npm run build
CMD ["npm", "start"]
EXPOSE 3000
```

### Vercel
```bash
vercel deploy --prod
# Auto-deploys from git on every push
```

### Performance
- Enable CDN caching
- Set `NEXT_PUBLIC_API_URL` to production API
- Use `npm run build` for optimized output
- Monitor Web Vitals in production

## Support

For issues or questions:
- Check `../PHASE3_SUMMARY.md` for feature documentation
- Review `../IMPLEMENTATION_ROADMAP.md` for architecture
- See backend `README.md` for API documentation
- Check component docstrings for usage examples

---

**Phase 3 Status:** ✅ Complete

Chat interface, live analytics, and speaker management fully implemented and ready for production use.
