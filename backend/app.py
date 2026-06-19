import os
import json
import re
import torch

# Set PyTorch to single-threaded mode to avoid macOS hangs
os.environ['OMP_NUM_THREADS'] = '1'
os.environ['MKL_NUM_THREADS'] = '1'
os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['VECLIB_MAXIMUM_THREADS'] = '1'
os.environ['NUMEXPR_NUM_THREADS'] = '1'
torch.set_num_threads(1)

os.environ['TORCHAUDIO_BACKEND'] = 'soundfile'
import torchaudio
import numpy as np
from fastapi import FastAPI, UploadFile, Form, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from speechbrain.pretrained import EncoderClassifier
from scipy.spatial.distance import cosine
from pathlib import Path
import tempfile
import soundfile as sf
import webrtcvad
import struct
import asyncio
from typing import Dict, List
from realtime_pipeline import RealtimeSpeechPipeline

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_FILE = "speaker_db.json"
THRESHOLD = 0.35  # Lowered from 0.50 to allow more matches
VARIANCE_THRESHOLD = 0.50  # Minimum confidence to consider speaker (not just noise)
CONFIDENCE_SMOOTHING = 3  # Require 3 consecutive chunks above threshold
VAD_AGGRESSIVENESS = 3  # More aggressive - filter more noise
MIN_SPEECH_DURATION = 2.0  # Increased from 1.0 - need 2+ seconds
MIN_ENROLLMENT_DURATION = 8.0  # Increased from 4.0 - longer enrollment = better accuracy
TARGET_CHUNK_DURATION = 3.0  # Target 3 seconds for identification chunks

# Load models
print("Loading models...")
speaker_model = EncoderClassifier.from_hparams(
    source="speechbrain/spkrec-ecapa-voxceleb",
    savedir="pretrained_models/spkrec-ecapa-voxceleb"
)
vad = webrtcvad.Vad(VAD_AGGRESSIVENESS)
whisper_model = None  # Lazy load
print("Models loaded successfully")

# Pre-warm Whisper model for faster WebSocket connections
print("Pre-loading Whisper model for streaming...")
from streaming_transcription import StreamingTranscriber
_dummy_transcriber = StreamingTranscriber()
print("Whisper model pre-loaded")

def load_db():
    if os.path.exists(DB_FILE):
        with open(DB_FILE, 'r') as f:
            return json.load(f)
    return {}

def save_db(db):
    with open(DB_FILE, 'w') as f:
        json.dump(db, f, indent=2)

def extract_embedding(audio_path, label="audio"):
    print(f"[{label}] Starting extraction...")
    # Check if raw PCM or WAV
    if audio_path.endswith('.raw'):
        print(f"[{label}] Reading raw PCM file...")
        # Raw float32 PCM at 16kHz
        with open(audio_path, 'rb') as f:
            raw_data = f.read()
        # Ensure buffer size is multiple of 4 (float32 size)
        trim = len(raw_data) % 4
        if trim:
            raw_data = raw_data[:-trim]
        signal = np.frombuffer(raw_data, dtype=np.float32).copy()
        signal = torch.FloatTensor(signal).unsqueeze(0)
        sr = 16000
    else:
        print(f"[{label}] Reading audio file with soundfile...")
        signal, sr = sf.read(audio_path)
        signal = torch.FloatTensor(np.copy(signal))
        
        if len(signal.shape) == 1:
            signal = signal.unsqueeze(0)
        else:
            signal = signal.mean(dim=1, keepdim=True).squeeze(1).unsqueeze(0)
        
        if sr != 16000:
            print(f"[{label}] Resampling from {sr}Hz to 16000Hz...")
            resampler = torchaudio.transforms.Resample(sr, 16000)
            signal = resampler(signal)
    
    print(f"[{label}] Computing audio statistics...")
    # Audio statistics
    duration = signal.shape[1] / 16000
    
    # Use numpy for stats to avoid PyTorch issues on macOS
    signal_np = signal.numpy()
    rms_level = float(np.sqrt(np.mean(signal_np ** 2)))
    signal_min = float(np.min(signal_np))
    signal_max = float(np.max(signal_np))
    
    # Clip audio to [-1, 1] to ensure consistent processing
    signal_np = np.clip(signal_np, -1.0, 1.0)
    signal = torch.from_numpy(signal_np)
    
    print(f"[{label}] Audio stats:")
    print(f"  - Duration: {duration:.2f}s ({signal.shape[1]} samples)")
    print(f"  - Sample rate: 16000 Hz")
    print(f"  - RMS level: {rms_level:.4f}")
    print(f"  - Min/Max (clipped): {signal_min:.4f} / {signal_max:.4f}")
    print(f"  - Signal shape before model: {signal.shape}")
    print(f"  - Signal dtype: {signal.dtype}")
    
    if duration < 2.0:
        print(f"  ⚠️ WARNING: Audio duration {duration:.2f}s is below recommended 2s minimum")
        print(f"     SpeechBrain ECAPA-TDNN works best with 2-4+ second audio")
    
    # Check for audio quality issues
    if rms_level < 0.001:
        print(f"  ⚠️ WARNING: RMS level very low ({rms_level:.6f}) - audio may be too quiet")
    
    print(f"[{label}] Running speaker model inference...")
    with torch.no_grad():
        embedding = speaker_model.encode_batch(signal)
    print(f"[{label}] Model inference complete")
    
    embedding_np = embedding.squeeze().cpu().numpy()
    
    # Normalize embedding to unit length
    embedding_norm = np.linalg.norm(embedding_np)
    if embedding_norm > 0:
        embedding_np = embedding_np / embedding_norm
    
    print(f"  - Embedding shape: {embedding_np.shape}")
    print(f"  - Embedding norm (normalized): {np.linalg.norm(embedding_np):.4f}")
    print(f"  - Embedding mean: {np.mean(embedding_np):.4f}")
    print(f"  - Embedding std: {np.std(embedding_np):.4f}")
    
    return embedding_np.tolist()

def has_speech(audio_data: np.ndarray, sample_rate: int = 16000) -> tuple[bool, float, int]:
    """Check if audio contains speech using WebRTC VAD
    Returns: (has_speech, speech_ratio, speech_frames)
    """
    # VAD requires 16-bit PCM at specific sample rates (8000, 16000, 32000, 48000)
    if sample_rate != 16000:
        return True, 1.0, 0  # Skip VAD if wrong sample rate
    
    # Convert float32 [-1, 1] to int16 PCM
    pcm_data = (audio_data * 32767).astype(np.int16)
    
    # VAD works on 10ms, 20ms, or 30ms frames
    frame_duration_ms = 30
    frame_size = int(sample_rate * frame_duration_ms / 1000)
    
    speech_frames = 0
    total_frames = 0
    
    for i in range(0, len(pcm_data) - frame_size, frame_size):
        frame = pcm_data[i:i+frame_size]
        frame_bytes = struct.pack(f"{len(frame)}h", *frame)
        try:
            if vad.is_speech(frame_bytes, sample_rate):
                speech_frames += 1
            total_frames += 1
        except:
            continue
    
    speech_ratio = speech_frames / total_frames if total_frames > 0 else 0.0
    has_speech_flag = speech_ratio > 0.40  # Require 40% speech frames (was 20%)
    
    return has_speech_flag, speech_ratio, speech_frames

ENGLISH_WORD_PATTERN = re.compile(r"\b[a-zA-Z]+(?:'[a-zA-Z]+)?\b")

def filter_english_words(text: str) -> str:
    """Keep only English alphabetic words from transcription output."""
    if not text:
        return ""
    return " ".join(ENGLISH_WORD_PATTERN.findall(text))

def transcribe_audio(audio_input):
    global whisper_model
    if whisper_model is None:
        print("Loading Whisper model (first time only)...")
        os.environ['KMP_DUPLICATE_LIB_OK'] = 'TRUE'
        os.environ['OMP_NUM_THREADS'] = '1'
        from faster_whisper import WhisperModel
        # base.en is English-only; default compute_type avoids Mac segfaults
        whisper_model = WhisperModel("base.en", device="cpu", compute_type="default", cpu_threads=1, num_workers=1)
        print("Whisper model loaded")
    
    segments, info = whisper_model.transcribe(
        audio_input,
        language="en",
        task="transcribe",
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=500),
        condition_on_previous_text=False,
        no_speech_threshold=0.6,
        log_prob_threshold=-1.0,
        compression_ratio_threshold=2.4,
        beam_size=5,
        hallucination_silence_threshold=2.0,
    )

    parts = []
    for segment in segments:
        if segment.no_speech_prob > 0.6 and segment.avg_logprob < -1.0:
            continue
        if segment.avg_logprob < -1.2:
            continue

        english_text = filter_english_words(segment.text.strip())
        if english_text:
            parts.append(english_text)

    text = " ".join(parts).strip()
    print(f"Transcription: '{text}' (language={info.language}, prob={info.language_probability:.2f})")
    return text

@app.post("/api/enroll")
async def enroll_speaker(audio: UploadFile, speaker_name: str = Form(...)):
    tmp_path = None
    try:
        db = load_db()
        if speaker_name not in db and len(db) >= 2:
            return {
                "success": False,
                "message": "Maximum 2 speakers allowed. Remove existing speakers to enroll new ones."
            }
        
        with tempfile.NamedTemporaryFile(delete=False, suffix=".raw") as tmp:
            content = await audio.read()
            tmp.write(content)
            tmp_path = tmp.name
        
        print(f"\n{'='*60}")
        print(f"ENROLLMENT: {speaker_name}")
        print(f"{'='*60}")
        print(f"File size: {len(content)} bytes")
        
        # Check duration
        audio_data = np.frombuffer(content[:len(content) - len(content) % 4], dtype=np.float32)
        duration = len(audio_data) / 16000
        print(f"Duration: {duration:.2f}s")
        
        if duration < MIN_ENROLLMENT_DURATION:
            return {
                "success": False,
                "message": f"Enrollment audio too short ({duration:.1f}s). Need at least {MIN_ENROLLMENT_DURATION}s for stable embeddings"
            }
        
        print(f"Extracting embedding...")
        embedding = extract_embedding(tmp_path, f"ENROLL-{speaker_name}")
        print(f"Embedding extraction complete")
        os.unlink(tmp_path)
        
        db[speaker_name] = embedding
        save_db(db)
        
        print(f"✓ {speaker_name} enrolled successfully")
        print(f"{'='*60}\n")
        
        return {
            "success": True,
            "message": f"Speaker '{speaker_name}' enrolled successfully",
            "speaker": speaker_name
        }
    except Exception as e:
        print(f"Enrollment error: {type(e).__name__}: {str(e)}")
        import traceback
        traceback.print_exc()
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/identify")
async def identify_speaker(audio: UploadFile):
    tmp_path = None
    try:
        db = load_db()
        if not db:
            return {
                "speaker": "Unknown",
                "confidence": 0.0,
                "text": "",
                "has_speech": False,
                "message": "No speakers enrolled"
            }
        
        content = await audio.read()
        if len(content) < 1000:
            return {
                "speaker": "Unknown",
                "confidence": 0.0,
                "text": "",
                "has_speech": False
            }
        
        # Convert raw bytes to numpy array for VAD
        trim = len(content) % 4
        if trim:
            content = content[:-trim]
        audio_data = np.frombuffer(content, dtype=np.float32)
        
        duration = len(audio_data) / 16000
        
        print(f"\n{'='*60}")
        print(f"IDENTIFICATION REQUEST")
        print(f"{'='*60}")
        print(f"File size: {len(content)} bytes")
        print(f"Duration: {duration:.2f}s")
        
        # VAD check - skip processing if no speech detected
        has_speech_flag, speech_ratio, speech_frames = has_speech(audio_data, sample_rate=16000)
        print(f"VAD: speech_ratio={speech_ratio:.2%} ({speech_frames} frames), has_speech={has_speech_flag}")
        
        if not has_speech_flag:
            print(f"✗ No speech detected (ratio {speech_ratio:.2%} < 20%)")
            print(f"{'='*60}\n")
            return {
                "speaker": None,
                "confidence": 0.0,
                "text": "",
                "has_speech": False
            }
        
        # Check minimum duration
        if duration < MIN_SPEECH_DURATION:
            print(f"⚠ Audio too short ({duration:.2f}s < {MIN_SPEECH_DURATION}s)")
            print(f"  Embeddings may be unreliable - consider accumulating more audio")
            print(f"  Attempting identification anyway...")
        
        with tempfile.NamedTemporaryFile(delete=False, suffix=".raw") as tmp:
            tmp.write(content)
            tmp_path = tmp.name
        
        # Speaker identification
        embedding = extract_embedding(tmp_path, "IDENTIFY")
        
        best_match = None
        best_similarity = 0.0
        all_similarities = {}
        
        print(f"\nComparing with enrolled speakers:")
        for speaker_name, stored_data in db.items():
            # Handle both old format (list) and new format (dict with 'embedding' key)
            stored_embedding = stored_data.get('embedding', stored_data) if isinstance(stored_data, dict) else stored_data
            stored_embedding = np.array(stored_embedding).flatten()
            
            similarity = 1 - cosine(embedding, stored_embedding)
            all_similarities[speaker_name] = similarity
            print(f"  {speaker_name}: {similarity:.4f}")
            if similarity > best_similarity:
                best_similarity = similarity
                best_match = speaker_name
        
        print(f"\nBest match: {best_match} ({best_similarity:.4f})")
        print(f"Threshold: {THRESHOLD}")
        
        speaker = best_match if best_similarity >= THRESHOLD else "Unknown"
        
        if speaker == "Unknown":
            print(f"✗ Below threshold - returning Unknown")
        else:
            print(f"✓ Identified as {speaker} (confidence {best_similarity:.2%})")
        
        text = "[Transcription disabled]"
        
        os.unlink(tmp_path)
        
        print(f"{'='*60}\n")
        
        return {
            "speaker": speaker,
            "confidence": float(best_similarity),
            "text": text,
            "has_speech": True,
            "all_similarities": all_similarities,
            "audio_duration": duration,
            "speech_ratio": speech_ratio
        }
    except Exception as e:
        print(f"Identification error: {type(e).__name__}: {str(e)}")
        import traceback
        traceback.print_exc()
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/")
async def root():
    return {"status": "ok", "message": "Voice Recognition API"}

@app.get("/api/health")
async def health():
    db = load_db()
    return {
        "status": "ok",
        "speakers_enrolled": len(db),
        "websocket_available": True
    }

@app.get("/api/speakers")
async def get_speakers():
    db = load_db()
    return {"speakers": list(db.keys()), "count": len(db)}

@app.delete("/api/reset")
async def reset_speakers():
    if os.path.exists(DB_FILE):
        os.unlink(DB_FILE)
    return {"success": True, "message": "All speakers removed"}

# WebSocket connection manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.pipelines: Dict[str, RealtimeSpeechPipeline] = {}
        
    async def connect(self, websocket: WebSocket, client_id: str):
        await websocket.accept()
        self.active_connections[client_id] = websocket
        
        db = load_db()
        self.pipelines[client_id] = RealtimeSpeechPipeline(
            speaker_db=db,
            identification_threshold=THRESHOLD,
            vad_aggressiveness=2
        )
        
    def disconnect(self, client_id: str):
        if client_id in self.active_connections:
            del self.active_connections[client_id]
        if client_id in self.pipelines:
            del self.pipelines[client_id]
            
    async def send_message(self, message: dict, client_id: str):
        if client_id in self.active_connections:
            await self.active_connections[client_id].send_json(message)
            
manager = ConnectionManager()

@app.websocket("/ws/stream/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    try:
        await manager.connect(websocket, client_id)
        print(f"[WS] Client {client_id} connected")
        
        await websocket.send_json({
            "type": "connected",
            "message": "WebSocket connected successfully",
            "client_id": client_id
        })
    except Exception as e:
        print(f"[WS] Connection error: {e}")
        import traceback
        traceback.print_exc()
        return
    
    chunk_count = 0
    try:
        while True:
            data = await websocket.receive_bytes()
            chunk_count += 1
            audio_chunk = np.frombuffer(data, dtype=np.float32)
            print(f"[WS] Received chunk {chunk_count}: {len(audio_chunk)} samples ({len(data)} bytes)")
            
            if client_id in manager.pipelines:
                pipeline = manager.pipelines[client_id]
                results = pipeline.process_audio_chunk(audio_chunk, sample_rate=16000)
                print(f"[WS] Pipeline returned {len(results)} results")
                
                if results:
                    for result in results:
                        print(f"[WS] Sending result: {result.get('type', 'unknown')}")
                        await manager.send_message(result, client_id)
                    
    except WebSocketDisconnect:
        print(f"[WS] Client {client_id} disconnected (received {chunk_count} chunks)")
        manager.disconnect(client_id)
    except Exception as e:
        print(f"[WS] Error: {e}")
        import traceback
        traceback.print_exc()
        manager.disconnect(client_id)

@app.get("/api/stream/status/{client_id}")
async def get_stream_status(client_id: str):
    if client_id in manager.pipelines:
        pipeline = manager.pipelines[client_id]
        return {
            "active": True,
            "transcript_blocks": len(pipeline.transcript_blocks),
            "current_speaker": pipeline.last_speaker
        }
    return {"active": False}

@app.post("/api/stream/reset/{client_id}")
async def reset_stream(client_id: str):
    if client_id in manager.pipelines:
        manager.pipelines[client_id].reset()
        return {"success": True, "message": "Stream reset"}
    return {"success": False, "message": "No active stream"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
