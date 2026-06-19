"""
Updated app.py with Utterr-Inspired Diarization Pipeline
Maintains backward compatibility with existing API
"""

import os
import json
import torch

# Set PyTorch to single-threaded mode
os.environ['OMP_NUM_THREADS'] = '1'
os.environ['MKL_NUM_THREADS'] = '1'
torch.set_num_threads(1)

import numpy as np
from fastapi import FastAPI, UploadFile, Form, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
import tempfile
import soundfile as sf
from typing import Dict
from datetime import datetime

# NEW: Import upgraded pipeline
from realtime_diarization_pipeline import RealtimeDiarizationPipeline
from speaker_profile_manager import SpeakerProfileManager

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configuration
DB_FILE = "speaker_db.json"
ENROLLMENT_MIN_DURATION = 4.0
IDENTIFICATION_MIN_DURATION = 1.0

# Model preference (change to "wespeaker" for better accuracy)
EMBEDDING_MODEL = "ecapa"  # "ecapa" or "wespeaker"
DEVICE = "cpu"

# Thresholds
IDENTIFICATION_THRESHOLD = 0.40   # Similarity for known speaker
EMBEDDING_UPDATE_THRESHOLD = 0.50  # Similarity to update profile
PENDING_THRESHOLD = 0.30          # Below this → pending queue

print("="*70)
print("VOICE RECOGNITION API - UTTERR-INSPIRED DIARIZATION")
print("="*70)
print(f"Embedding Model: {EMBEDDING_MODEL.upper()}")
print(f"Pending System: Enabled")
print(f"Identification Threshold: {IDENTIFICATION_THRESHOLD}")
print("="*70)

def load_db() -> Dict:
    """Load speaker database"""
    if os.path.exists(DB_FILE):
        with open(DB_FILE, 'r') as f:
            return json.load(f)
    return {}

def save_db(db: Dict):
    """Save speaker database"""
    with open(DB_FILE, 'w') as f:
        json.dump(db, f, indent=2)

@app.post("/api/enroll")
async def enroll_speaker(audio: UploadFile, speaker_name: str = Form(...)):
    """
    Enroll a new speaker (UPDATED with multi-embedding support)
    """
    tmp_path = None
    try:
        # Check speaker limit
        db = load_db()
        if speaker_name not in db and len(db) >= 10:
            return {
                "success": False,
                "message": "Maximum 10 speakers allowed. Remove existing speakers to enroll new ones."
            }
        
        # Read audio file
        with tempfile.NamedTemporaryFile(delete=False, suffix=".raw") as tmp:
            content = await audio.read()
            tmp.write(content)
            tmp_path = tmp.name
        
        print(f"\n{'='*60}")
        print(f"ENROLLMENT: {speaker_name}")
        print(f"{'='*60}")
        
        # Convert to numpy array
        trim = len(content) % 4
        if trim:
            content = content[:-trim]
        audio_data = np.frombuffer(content, dtype=np.float32)
        duration = len(audio_data) / 16000
        
        print(f"Duration: {duration:.2f}s")
        
        # Check minimum duration
        if duration < ENROLLMENT_MIN_DURATION:
            return {
                "success": False,
                "message": f"Audio too short ({duration:.1f}s). Need at least {ENROLLMENT_MIN_DURATION}s"
            }
        
        # NEW: Use RealtimeDiarizationPipeline for enrollment
        pipeline = RealtimeDiarizationPipeline(
            embedding_model=EMBEDDING_MODEL,
            device=DEVICE,
            enable_transcription=False,
            vad_threshold=0.3  # Lower threshold for more sensitive speech detection
        )
        
        # Enroll speaker (extracts multiple embeddings)
        result = pipeline.enroll_speaker(
            speaker_name=speaker_name,
            audio=audio_data,
            sample_rate=16000,
            min_duration=ENROLLMENT_MIN_DURATION
        )
        
        if not result["success"]:
            print(f"✗ Enrollment failed: {result['message']}")
            return result
        
        # Save to database (backward compatible format)
        # Use median embedding for storage
        profile_manager = pipeline.profile_manager
        export_data = profile_manager.export_to_dict()
        
        # Merge with existing database
        db.update(export_data)
        save_db(db)
        
        print(f"✓ {speaker_name} enrolled with {result['embedding_count']} embeddings")
        print(f"{'='*60}\n")
        
        os.unlink(tmp_path)
        
        return {
            "success": True,
            "message": f"Speaker '{speaker_name}' enrolled successfully",
            "speaker": speaker_name,
            "embedding_count": result["embedding_count"],
            "duration": result["duration"]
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
    """
    Identify speaker from audio (UPDATED with new pipeline)
    """
    tmp_path = None
    try:
        # Load database
        db = load_db()
        if not db:
            return {
                "speaker": "Unknown",
                "confidence": 0.0,
                "text": "",
                "has_speech": False,
                "message": "No speakers enrolled"
            }
        
        # Read audio
        content = await audio.read()
        if len(content) < 1000:
            return {
                "speaker": "Unknown",
                "confidence": 0.0,
                "text": "",
                "has_speech": False
            }
        
        # Convert to numpy
        trim = len(content) % 4
        if trim:
            content = content[:-trim]
        audio_data = np.frombuffer(content, dtype=np.float32)
        duration = len(audio_data) / 16000
        
        print(f"\n{'='*60}")
        print(f"IDENTIFICATION REQUEST")
        print(f"{'='*60}")
        print(f"Duration: {duration:.2f}s")
        
        # NEW: Use RealtimeDiarizationPipeline
        pipeline = RealtimeDiarizationPipeline(
            embedding_model=EMBEDDING_MODEL,
            device=DEVICE,
            enable_transcription=False,
            identification_threshold=IDENTIFICATION_THRESHOLD
        )
        
        # Load speaker profiles
        pipeline.load_speaker_database(db)
        
        # Process audio
        results = pipeline.process_audio_chunk(audio_data, sample_rate=16000)
        
        # Extract speaker information
        speaker = "Unknown"
        confidence = 0.0
        
        if results:
            for result in results:
                if result.get("type") == "speaker_change":
                    speaker = result.get("new_speaker", "Unknown")
                    confidence = result.get("confidence", 0.0)
                    break
        
        # If no results, try direct identification
        if speaker == "Unknown" and duration >= IDENTIFICATION_MIN_DURATION:
            # Extract embedding directly
            embedding = pipeline.embedding_engine.extract_embedding(
                audio_data, sample_rate=16000
            )
            
            if embedding is not None:
                # Get all speaker embeddings
                speaker_embs = pipeline.profile_manager.get_all_representative_embeddings()
                
                best_sim = 0.0
                best_speaker = None
                
                for spk_id, spk_emb in speaker_embs.items():
                    sim = pipeline.embedding_engine.compute_similarity(
                        embedding, spk_emb
                    )
                    if sim > best_sim:
                        best_sim = sim
                        best_speaker = spk_id
                
                if best_sim >= IDENTIFICATION_THRESHOLD:
                    speaker = best_speaker
                    confidence = best_sim
        
        print(f"Result: {speaker} (confidence: {confidence:.2%})")
        print(f"{'='*60}\n")
        
        return {
            "speaker": speaker if speaker != "pending" else "Unknown",
            "confidence": float(confidence),
            "text": "[Transcription disabled]",
            "has_speech": True,
            "audio_duration": duration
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
    return {"status": "ok", "message": "Voice Recognition API (Utterr-Enhanced)"}

@app.get("/api/health")
async def health():
    db = load_db()
    return {
        "status": "ok",
        "speakers_enrolled": len(db),
        "websocket_available": True,
        "embedding_model": EMBEDDING_MODEL,
        "pending_system": "enabled"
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

# WebSocket Connection Manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.pipelines: Dict[str, RealtimeDiarizationPipeline] = {}
    
    async def connect(self, websocket: WebSocket, client_id: str):
        await websocket.accept()
        self.active_connections[client_id] = websocket
        
        # NEW: Create RealtimeDiarizationPipeline
        db = load_db()
        
        pipeline = RealtimeDiarizationPipeline(
            embedding_model=EMBEDDING_MODEL,
            device=DEVICE,
            vad_threshold=0.5,
            identification_threshold=IDENTIFICATION_THRESHOLD,
            embedding_update_threshold=EMBEDDING_UPDATE_THRESHOLD,
            pending_enabled=True,
            pending_threshold=PENDING_THRESHOLD,
            min_pending_embeddings=15,
            enable_transcription=True  # Re-enabled with int8 compute type
        )
        
        # Load existing speakers
        if db:
            pipeline.load_speaker_database(db)
        
        self.pipelines[client_id] = pipeline
        
        print(f"[WS] Client {client_id} connected")
        print(f"     Loaded {len(db)} speakers")
    
    def disconnect(self, client_id: str):
        if client_id in self.active_connections:
            del self.active_connections[client_id]
        if client_id in self.pipelines:
            del self.pipelines[client_id]
    
    async def send_message(self, message: dict, client_id: str):
        if client_id in self.active_connections:
            try:
                await self.active_connections[client_id].send_json(message)
            except Exception as e:
                print(f"[WS] Send error for {client_id}: {e}")
                self.disconnect(client_id)

manager = ConnectionManager()

@app.websocket("/ws/stream/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    """
    WebSocket endpoint for real-time streaming (UPDATED)
    """
    try:
        await manager.connect(websocket, client_id)
        
        await websocket.send_json({
            "type": "connected",
            "message": "WebSocket connected (Utterr-Enhanced Pipeline)",
            "client_id": client_id,
            "pending_system": "enabled"
        })
    except Exception as e:
        print(f"[WS] Connection error: {e}")
        return
    
    chunk_count = 0
    try:
        while True:
            data = await websocket.receive_bytes()
            chunk_count += 1
            
            # Convert to numpy array
            audio_chunk = np.frombuffer(data, dtype=np.float32)
            
            if client_id in manager.pipelines:
                pipeline = manager.pipelines[client_id]
                
                # Process with new pipeline (non-blocking)
                try:
                    results = pipeline.process_audio_chunk(audio_chunk, sample_rate=16000)
                    
                    # Send all results
                    if results:
                        for result in results:
                            try:
                                await manager.send_message(result, client_id)
                            except:
                                pass  # Ignore send errors
                except Exception as e:
                    print(f"[WS] Processing error: {e}")
                
                # Periodically send statistics
                if chunk_count % 100 == 0:
                    try:
                        stats = pipeline.get_statistics()
                        await manager.send_message({
                            "type": "statistics",
                            **stats
                        }, client_id)
                    except:
                        pass
    
    except WebSocketDisconnect:
        print(f"[WS] Client {client_id} disconnected (processed {chunk_count} chunks)")
        manager.disconnect(client_id)
    except Exception as e:
        print(f"[WS] Error: {e}")
        import traceback
        traceback.print_exc()
        manager.disconnect(client_id)

@app.get("/api/stream/status/{client_id}")
async def get_stream_status(client_id: str):
    """Get streaming session status"""
    if client_id in manager.pipelines:
        pipeline = manager.pipelines[client_id]
        stats = pipeline.get_statistics()
        return {
            "active": True,
            **stats
        }
    return {"active": False}

@app.post("/api/stream/reset/{client_id}")
async def reset_stream(client_id: str):
    """Reset streaming session"""
    if client_id in manager.pipelines:
        manager.pipelines[client_id].reset()
        return {"success": True, "message": "Stream reset"}
    return {"success": False, "message": "No active stream"}

if __name__ == "__main__":
    import uvicorn
    print("\n" + "="*70)
    print("Starting server with Utterr-Inspired Diarization Pipeline")
    print("="*70 + "\n")
    uvicorn.run(app, host="0.0.0.0", port=8000)
