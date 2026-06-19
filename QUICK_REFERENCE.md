# Voice System - Quick Reference Guide

## How Speaker Differentiation Works

### 🎤 Voice Embeddings Explained

Think of voice embeddings as "voice fingerprints":

```
Alice's Voice → [0.12, -0.34, 0.56, ..., 0.78]  (192 numbers)
Bob's Voice   → [-0.45, 0.23, -0.12, ..., 0.34]  (192 numbers)
```

Similar voices = Similar numbers
Different voices = Different numbers

### 📊 Speaker Identification Process

```
┌─────────────────────────────────────────────────────────┐
│ Step 1: Audio Recording (1.5 seconds)                   │
│ "Hello, how are you?"                                    │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ Step 2: Extract Embedding                               │
│ [0.12, -0.34, 0.56, ..., 0.78]                          │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ Step 3: Compare with Known Speakers                     │
│                                                          │
│ Compare to Alice: Similarity = 0.87 ✓ MATCH!           │
│ Compare to Bob:   Similarity = 0.32                     │
│ Compare to Carol: Similarity = 0.28                     │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ Step 4: Result                                          │
│ Speaker: Alice (87% confidence)                         │
└─────────────────────────────────────────────────────────┘
```

### 🎯 Similarity Thresholds

```
Similarity Score    Action
─────────────────────────────────────────────────
≥ 0.50 (50%)       ✓ Strong match - Update profile
0.40 - 0.49        ✓ Good match - Identify only
< 0.40 (40%)       ? Unknown - Add to pending queue
```

### 🔄 Pending Speaker System Flow

```
┌──────────────────────────────────────────────┐
│ Unknown Voice Detected (Similarity < 40%)    │
└──────────────────────────────────────────────┘
                    ↓
        ┌───────────────────────┐
        │  Pending Queue        │
        │  [emb1, emb2, ...]    │
        └───────────────────────┘
                    ↓
        Collect 15 embeddings
                    ↓
        ┌───────────────────────┐
        │  Clustering Analysis  │
        │  Are they similar?    │
        └───────────────────────┘
                    ↓
            ┌───────┴────────┐
            │                │
        YES │                │ NO
            ▼                ▼
    ┌─────────────┐   ┌──────────────┐
    │ Promote to  │   │ Keep waiting │
    │ Speaker_3   │   │ for more     │
    └─────────────┘   └──────────────┘
```

## System Components at a Glance

### 🎧 Silero VAD (Voice Activity Detection)
**What it does**: Distinguishes speech from silence/noise
**Why it matters**: Prevents processing empty audio, finds speech segments

### 🧠 Embedding Engine (ECAPA-TDNN / WeSpeaker)
**What it does**: Converts voice audio → numerical vector
**Why it matters**: Creates the "fingerprint" for each voice

### 👥 Speaker Profile Manager
**What it does**: Stores multiple embeddings per speaker
**Why it matters**: Better accuracy through averaging multiple samples

### ⏳ Pending Speaker System
**What it does**: Queues unknown voices, waits for consistency
**Why it matters**: Avoids false positives, accurately detects new speakers

### 📝 Fast Streaming Transcriber
**What it does**: Speech-to-text in real-time
**Why it matters**: Shows what people are saying

## Real-Time Processing Timeline

```
Time: 0.0s
├─ Audio chunk received (256ms)
│  └─ Added to VAD buffer
│
Time: 0.5s
├─ VAD buffer full (500ms)
│  └─ Speech detected? YES
│     └─ Add to speech accumulator
│
Time: 1.5s
├─ Speech accumulator full
│  └─ Extract embedding
│     └─ Compare with speakers
│        └─ Match found: Alice
│           └─ Send "speaker_change" message
│
Time: 0.8s (parallel)
├─ Transcription triggered
│  └─ Background thread processes
│     └─ "Hello how are you"
│        └─ Send "transcript" message
│
Frontend receives both messages
└─ Update UI: "Alice: Hello how are you"
```

## Key Metrics

### Enrollment
- **Minimum audio**: 4 seconds
- **Segments extracted**: 1-5 (depending on pauses)
- **Embeddings stored**: All segments (up to 50)

### Real-Time Identification
- **Audio accumulated**: 1.5 seconds
- **Processing time**: ~100ms
- **Total latency**: ~1.6 seconds

### Transcription
- **Model**: Whisper tiny.en
- **Processing interval**: 800ms
- **Chunk size**: 3 seconds
- **Latency**: 0.8-1.5 seconds

## Common Patterns

### Pattern: High Accuracy Identification
```
✓ Enroll speaker with 5+ seconds of clear speech
✓ Let system collect 5-10 samples during conversation
✓ Profile improves over time (up to 50 samples)
✓ Median embedding handles voice variations
```

### Pattern: Quick New Speaker Detection
```
1. Unknown person speaks
2. System shows "Analyzing new voice... X/15"
3. After 15 samples (~20-30 seconds of speech)
4. Clustering runs automatically
5. "Speaker_N" created and identified
```

### Pattern: Smooth Speaker Changes
```
- Consistency buffer keeps last 3 identifications
- Requires ≥2 votes to change speaker
- Prevents rapid switching from noise
- Stable speaker display in UI
```

## Data Storage

### In Memory (Runtime)
```
SpeakerProfile:
  ├─ embeddings: [emb1, emb2, ..., emb50]
  ├─ confidence_scores: [0.9, 0.85, ...]
  └─ timestamps: [t1, t2, ...]
```

### On Disk (speaker_db.json)
```json
{
  "Alice": {
    "embedding": [0.12, -0.34, ...],  // Only median
    "embedding_count": 25,             // How many were used
    "average_confidence": 0.89
  }
}
```

## Troubleshooting Quick Guide

| Problem | Likely Cause | Solution |
|---------|-------------|----------|
| "No speech detected" | Too quiet / short | Speak louder, record 4+ seconds |
| Speaker keeps switching | Noisy environment | Increase thresholds (0.45 → 0.50) |
| Unknown voices not detected | Not enough samples | Wait for 15+ embeddings |
| Transcription slow | CPU overload | Use tiny.en model, int8 compute |
| False speaker matches | Threshold too low | Increase to 0.45 or 0.50 |

## Configuration Cheat Sheet

### For High Accuracy (slower)
```python
embedding_model = "wespeaker"  # More accurate
identification_threshold = 0.50  # Stricter
min_pending_embeddings = 20  # More samples
```

### For Fast Response (less accurate)
```python
embedding_model = "ecapa"  # Faster
identification_threshold = 0.35  # Looser
min_pending_embeddings = 10  # Fewer samples
```

### For Noisy Environments
```python
vad_threshold = 0.6  # More selective
identification_threshold = 0.45  # Stricter matching
consistency_buffer_size = 5  # More smoothing
```

## API Quick Examples

### Enroll a Speaker
```bash
curl -X POST http://localhost:8000/api/enroll \
  -F "audio=@alice.raw" \
  -F "speaker_name=Alice"
```

### Check Health
```bash
curl http://localhost:8000/api/health
```

### WebSocket Connection (JavaScript)
```javascript
const ws = new WebSocket('ws://localhost:8000/ws/stream/user123');

ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  if (data.type === 'transcript') {
    console.log(`${data.speaker}: ${data.text}`);
  }
};

// Send audio
ws.send(audioBuffer);
```

## Performance Expectations

### Typical Session
- **5 speakers enrolled**: ~10MB memory
- **30 min session**: ~90MB audio buffered
- **CPU usage**: 20-40% (dual core)
- **Latency**: 2-3 seconds speech → display

### Scaling Limits
- **Max speakers**: 10 (configurable)
- **Max concurrent clients**: 50-100 (depends on CPU)
- **Audio quality**: 16kHz required (no resampling)

---

*Last updated: 2026-06-16*
