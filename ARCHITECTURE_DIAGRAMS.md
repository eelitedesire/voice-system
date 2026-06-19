# Voice System - Visual Architecture

## Complete System Architecture

```
╔══════════════════════════════════════════════════════════════════════════════╗
║                              FRONTEND LAYER                                   ║
║                         (Next.js + TypeScript)                               ║
╚══════════════════════════════════════════════════════════════════════════════╝
                                      │
                    ┌─────────────────┴──────────────────┐
                    │                                     │
        ┌───────────▼──────────┐              ┌──────────▼──────────┐
        │  HTTP Requests       │              │  WebSocket Stream   │
        │  /api/enroll         │              │  /ws/stream/{id}    │
        │  /api/identify       │              │  (Real-time audio)  │
        │  /api/speakers       │              └──────────┬──────────┘
        └───────────┬──────────┘                         │
                    │                                     │
╔═══════════════════▼═════════════════════════════════════▼═════════════════════╗
║                              BACKEND LAYER                                     ║
║                            (FastAPI + Python)                                  ║
║                                                                               ║
║  ┌─────────────────────────────────────────────────────────────────────┐    ║
║  │                      app_new.py (Main Server)                        │    ║
║  │  - Routes: /api/*, /ws/*                                            │    ║
║  │  - Connection Manager: Handles WebSocket clients                    │    ║
║  │  - Speaker DB: Load/Save speaker_db.json                            │    ║
║  └────────────────────────────┬────────────────────────────────────────┘    ║
║                                │                                              ║
║  ┌────────────────────────────▼────────────────────────────────────────┐    ║
║  │            RealtimeDiarizationPipeline (Orchestrator)                │    ║
║  │                                                                       │    ║
║  │  State:                          Methods:                            │    ║
║  │  • audio_accumulator            • process_audio_chunk()              │    ║
║  │  • vad_accumulator              • enroll_speaker()                   │    ║
║  │  • speaker_consistency_buffer   • _identify_speaker()                │    ║
║  │  • last_speaker                 • _get_stable_speaker()              │    ║
║  │  • session_start_time           • reset()                            │    ║
║  └───┬───────┬───────────┬───────────┬──────────┬────────────────────┘    ║
║      │       │           │           │          │                           ║
║ ┌────▼────┐ │           │           │          │                           ║
║ │ Silero  │ │           │           │          │                           ║
║ │   VAD   │ │           │           │          │                           ║
║ │         │ │           │           │          │                           ║
║ │ Detect  │ │           │           │          │                           ║
║ │ Speech  │ │           │           │          │                           ║
║ └────┬────┘ │           │           │          │                           ║
║      │      │           │           │          │                           ║
║      └──────┼───────────┼───────────┼──────────┤                           ║
║             │           │           │          │                           ║
║    ┌────────▼────────┐  │           │          │                           ║
║    │   Embedding     │  │           │          │                           ║
║    │     Engine      │  │           │          │                           ║
║    │                 │  │           │          │                           ║
║    │  • ECAPA-TDNN   │  │           │          │                           ║
║    │  • WeSpeaker    │  │           │          │                           ║
║    │                 │  │           │          │                           ║
║    │  extract_emb()  │  │           │          │                           ║
║    │  compute_sim()  │  │           │          │                           ║
║    └────────┬────────┘  │           │          │                           ║
║             │            │           │          │                           ║
║             └────────────┼───────────┼──────────┤                           ║
║                          │           │          │                           ║
║                 ┌────────▼────────┐  │          │                           ║
║                 │    Profile      │  │          │                           ║
║                 │    Manager      │  │          │                           ║
║                 │                 │  │          │                           ║
║                 │  • Create       │  │          │                           ║
║                 │  • Add embedds  │  │          │                           ║
║                 │  • Get median   │  │          │                           ║
║                 │  • Export/Load  │  │          │                           ║
║                 └────────┬────────┘  │          │                           ║
║                          │            │          │                           ║
║                          └────────────┼──────────┤                           ║
║                                       │          │                           ║
║                            ┌──────────▼───────┐  │                           ║
║                            │    Pending       │  │                           ║
║                            │     System       │  │                           ║
║                            │                  │  │                           ║
║                            │  • Queue unknowns│  │                           ║
║                            │  • Cluster (15+) │  │                           ║
║                            │  • Promote       │  │                           ║
║                            └──────────┬───────┘  │                           ║
║                                       │          │                           ║
║                                       └──────────┼───────────────────────────║
║                                                  │                           ║
║                                       ┌──────────▼───────┐                   ║
║                                       │  Transcriber     │                   ║
║                                       │  (Background)    │                   ║
║                                       │                  │                   ║
║                                       │  • Faster-Whisper│                   ║
║                                       │  • tiny.en model │                   ║
║                                       │  • Thread-based  │                   ║
║                                       └──────────────────┘                   ║
╚══════════════════════════════════════════════════════════════════════════════╝
                                      │
                    ┌─────────────────┴──────────────────┐
                    │                                     │
        ┌───────────▼──────────┐              ┌──────────▼──────────┐
        │   speaker_db.json    │              │   Pretrained Models │
        │   (Persistent)       │              │   • Silero VAD      │
        │                      │              │   • ECAPA / WeSpeaker│
        │   {                  │              │   • Whisper tiny.en │
        │     "Alice": {...},  │              └─────────────────────┘
        │     "Bob": {...}     │
        │   }                  │
        └──────────────────────┘
```

## Audio Processing Flow (Detailed)

```
┌──────────────────────────────────────────────────────────────────────────┐
│ FRONTEND: Microphone → AudioContext → Float32Array                       │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 │ 256ms chunks
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ WEBSOCKET: Send binary data                                              │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 │
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ BACKEND: Receive audio chunk                                             │
└────────────────────────────────┬─────────────────────────────────────────┘
                                 │
                    ┌────────────┴────────────┐
                    │                         │
                    ▼                         ▼
    ┌───────────────────────────┐  ┌──────────────────────────┐
    │  TRANSCRIPTION PATH       │  │  DIARIZATION PATH         │
    │  (Parallel)               │  │  (Main)                   │
    │                           │  │                           │
    │  1. Add to audio buffer   │  │  1. Add to VAD accumulator│
    │     (rolling 30s)         │  │     (500ms window)        │
    │                           │  │                           │
    │  2. Every 800ms:          │  │  2. When window full:     │
    │     - Take last 3s        │  │     - Run Silero VAD      │
    │     - Queue for process   │  │     - Speech detected?    │
    │                           │  │                           │
    │  3. Background thread:    │  │  3. If YES:               │
    │     - Run Whisper         │  │     - Add to speech       │
    │     - Filter hallucinate  │  │       accumulator         │
    │     - Put in result queue │  │                           │
    │                           │  │  4. When 1.5s accumulated:│
    │  4. Get result:           │  │     - Extract embedding   │
    │     {                     │  │                           │
    │       text: "...",        │  │  5. Compare with speakers:│
    │       is_partial: true    │  │     - Compute similarities│
    │     }                     │  │     - Find best match     │
    │                           │  │     - Apply thresholds    │
    │  5. Merge with speaker    │  │                           │
    │                           │  │  6. Decision tree:        │
    └───────────┬───────────────┘  │     ┌─ ≥0.50: Update      │
                │                  │     │  profile            │
                │                  │     ├─ 0.40-0.50: ID only │
                │                  │     └─ <0.40: Pending     │
                │                  │                           │
                │                  │  7. Consistency buffer:   │
                │                  │     - Add to last 3       │
                │                  │     - Check for change    │
                │                  │     - Smooth transitions  │
                │                  │                           │
                │                  │  8. Pending check (15+):  │
                │                  │     - Run clustering      │
                │                  │     - Promote if cohesive │
                └──────────────────┴───────────┬───────────────┘
                                               │
                        ┌──────────────────────┴─────────────────────┐
                        │                                             │
                        ▼                                             ▼
          ┌─────────────────────────┐              ┌──────────────────────────┐
          │  Send transcript message│              │  Send speaker_change or  │
          │  {                      │              │  new_speaker_detected    │
          │    type: "transcript",  │              │  {                       │
          │    speaker: "Alice",    │              │    type: "speaker_change"│
          │    text: "...",         │              │    new_speaker: "Bob",   │
          │    confidence: 0.85     │              │    confidence: 0.78      │
          │  }                      │              │  }                       │
          └─────────────────────────┘              └──────────────────────────┘
                        │                                             │
                        └──────────────────┬──────────────────────────┘
                                           │
                                           ▼
                        ┌──────────────────────────────────────┐
                        │  WEBSOCKET: Send JSON to frontend    │
                        └───────────────────┬──────────────────┘
                                           │
                                           ▼
                        ┌──────────────────────────────────────┐
                        │  FRONTEND: Update UI                 │
                        │  - Add transcript block              │
                        │  - Update current speaker            │
                        │  - Show notifications                │
                        │  - Update statistics                 │
                        └──────────────────────────────────────┘
```

## Speaker Identification Decision Tree

```
                        ┌─────────────────────┐
                        │  Extract Embedding  │
                        │  from Audio         │
                        └──────────┬──────────┘
                                   │
                        ┌──────────▼──────────┐
                        │  Known Speakers     │
                        │  Exist?             │
                        └──────────┬──────────┘
                                   │
                    ┌──────────────┴──────────────┐
                    │ NO                          │ YES
                    ▼                             ▼
        ┌────────────────────┐      ┌─────────────────────────┐
        │  Pending System    │      │  Compare with ALL       │
        │  Enabled?          │      │  Known Speakers         │
        └────────┬───────────┘      │  (Cosine Similarity)    │
                 │                  └────────────┬────────────┘
        ┌────────┴────────┐                      │
        │ YES             │ NO        ┌──────────▼──────────┐
        ▼                 ▼           │  Find Best Match    │
  ┌──────────┐    ┌──────────────┐   │  max(similarity)    │
  │ Add to   │    │ Create       │   └──────────┬──────────┘
  │ Pending  │    │ Speaker_1    │              │
  │ Queue    │    │ Auto         │   ┌──────────▼──────────┐
  └──────────┘    └──────────────┘   │  Similarity Value   │
                                      └──────────┬──────────┘
                                                 │
                        ┌────────────────────────┼────────────────────────┐
                        │                        │                        │
                        ▼                        ▼                        ▼
                ┌───────────────┐      ┌────────────────┐      ┌─────────────────┐
                │  Similarity   │      │  Similarity    │      │  Similarity     │
                │  ≥ 0.50       │      │  0.40 - 0.49   │      │  < 0.40         │
                └───────┬───────┘      └────────┬───────┘      └────────┬────────┘
                        │                       │                       │
                        ▼                       ▼                       ▼
                ┌───────────────┐      ┌────────────────┐      ┌─────────────────┐
                │ HIGH          │      │ MEDIUM         │      │ LOW             │
                │ CONFIDENCE    │      │ CONFIDENCE     │      │ CONFIDENCE      │
                │               │      │                │      │                 │
                │ ✓ Identify    │      │ ✓ Identify     │      │ ? Unknown       │
                │ ✓ Update      │      │ ✗ Don't Update │      │                 │
                │   Profile     │      │   Profile      │      │ → Pending Queue │
                └───────────────┘      └────────────────┘      └─────────────────┘
```

## Pending Speaker Promotion Flow

```
┌────────────────────────────────────────────────────────────────────┐
│                      PENDING QUEUE                                 │
│  [emb1, emb2, emb3, ..., emb14, emb15]                            │
└────────────────────────────────┬───────────────────────────────────┘
                                 │ Count ≥ 15
                                 ▼
                   ┌──────────────────────────┐
                   │  Run Agglomerative       │
                   │  Clustering              │
                   │  • Metric: Cosine        │
                   │  • Linkage: Average      │
                   │  • Threshold: 0.6        │
                   └──────────┬───────────────┘
                              │
                   ┌──────────▼───────────┐
                   │  Find Largest        │
                   │  Cluster             │
                   └──────────┬───────────┘
                              │
            ┌─────────────────┴─────────────────┐
            │                                   │
            ▼                                   ▼
   ┌─────────────────┐              ┌──────────────────┐
   │ Cluster Size    │              │ Cluster Size     │
   │ ≥ 15            │              │ < 15             │
   └────────┬────────┘              └────────┬─────────┘
            │                                │
            ▼                                ▼
   ┌─────────────────┐              ┌──────────────────┐
   │ Compute Cluster │              │ Keep Waiting     │
   │ Cohesion        │              │ More Embeddings  │
   │ (Avg Similarity)│              └──────────────────┘
   └────────┬────────┘
            │
   ┌────────▼────────┐
   │ Cohesion > 0.6? │
   └────────┬────────┘
            │
      ┌─────┴─────┐
      │ YES       │ NO
      ▼           ▼
┌──────────┐  ┌──────────────┐
│ PROMOTE  │  │ Keep Waiting │
│          │  └──────────────┘
│ 1. Create│
│    new   │
│    Speaker_N
│          │
│ 2. Add   │
│    all   │
│    cluster
│    embeddings
│          │
│ 3. Clear │
│    pending
│    queue │
│          │
│ 4. Notify│
│    frontend
└──────────┘
```

## Multi-Embedding Profile Structure

```
┌─────────────────────────────────────────────────────────────────┐
│                    Speaker Profile: "Alice"                      │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  Embeddings (List):                                             │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  [0.12, -0.34, 0.56, ..., 0.78]  ← Sample 1 (t=10.5s)   │  │
│  │  [0.11, -0.35, 0.57, ..., 0.79]  ← Sample 2 (t=25.2s)   │  │
│  │  [0.13, -0.33, 0.55, ..., 0.77]  ← Sample 3 (t=42.8s)   │  │
│  │  ...                                                      │  │
│  │  [0.12, -0.34, 0.56, ..., 0.78]  ← Sample 50 (t=520.1s) │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                  │
│  Confidence Scores:                                             │
│  [1.0, 0.85, 0.92, 0.88, ..., 0.91]                            │
│                                                                  │
│  Timestamps:                                                    │
│  [1686934847.5, 1686934862.2, ...]                             │
│                                                                  │
│  ┌────────────────────────────────────────────────────────┐    │
│  │  Representative Embedding (Computed):                   │    │
│  │                                                         │    │
│  │  Median across all dimensions:                         │    │
│  │  dim[0]: median([0.12, 0.11, 0.13, ...]) = 0.12       │    │
│  │  dim[1]: median([-0.34, -0.35, -0.33, ...]) = -0.34   │    │
│  │  ...                                                    │    │
│  │  dim[191]: median([0.78, 0.79, 0.77, ...]) = 0.78     │    │
│  │                                                         │    │
│  │  Result: [0.12, -0.34, ..., 0.78]  ← Used for matching│    │
│  └────────────────────────────────────────────────────────┘    │
│                                                                  │
│  Metadata:                                                      │
│  • Created: 2026-06-16T20:20:47                                │
│  • Updated: 2026-06-16T20:45:13                                │
│  • Sample Count: 50                                             │
│  • Avg Confidence: 0.89                                         │
└─────────────────────────────────────────────────────────────────┘
```

## Consistency Buffer (Speaker Smoothing)

```
Time: t=0s          t=1.5s        t=3.0s        t=4.5s
      │             │             │             │
      ▼             ▼             ▼             ▼
   ┌──────┐      ┌──────┐      ┌──────┐      ┌──────┐
   │Alice │      │Alice │      │ Bob  │      │ Bob  │
   │ 0.85 │      │ 0.87 │      │ 0.42 │      │ 0.78 │
   └──────┘      └──────┘      └──────┘      └──────┘

Consistency Buffer Evolution:

t=1.5s: [Alice]
        └─ Show: Alice

t=3.0s: [Alice, Alice]
        └─ Show: Alice

t=4.5s: [Alice, Alice, Bob]
        └─ Show: Alice (Alice=2 votes, Bob=1 vote)

t=6.0s: [Alice, Bob, Bob]
        └─ Show: Bob (Bob=2 votes) ← CHANGE SPEAKER!

Result: Speaker change delayed by ~1.5s for stability
```

---

*Visual documentation generated: 2026-06-16*
