"""
Production Voice System v3 - With Persistent Database

Integrates:
- CorePipeline (real-time speaker diarization)
- StreamingTranscriber v2 (high-accuracy transcription)
- ConversationDB (persistent history)
- TranscriptAttributor (speaker attribution)

Features:
- Real-time streaming with <500ms latency
- Persistent conversation history
- Speaker analytics and statistics
- Unknown speaker auto-tracking and relabeling
- Full transcript search and retrieval
"""

import os
import json
import torch
import numpy as np
import tempfile
import asyncio
import logging
import uuid
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime
import time

# PyTorch setup
os.environ['OMP_NUM_THREADS'] = '1'
os.environ['MKL_NUM_THREADS'] = '1'
os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['VECLIB_MAXIMUM_THREADS'] = '1'
os.environ['NUMEXPR_NUM_THREADS'] = '1'
torch.set_num_threads(1)
os.environ['TORCHAUDIO_BACKEND'] = 'soundfile'

from fastapi import FastAPI, UploadFile, Form, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
import torchaudio

# Import pipeline and database
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.core_pipeline import CorePipeline
from db.conversation_db import ConversationDB
from db.transcript_attribution import TranscriptAttributor

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# FastAPI app
app = FastAPI(title="Production Voice System v3")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configuration
CONFIG = {
    'vad_threshold': 0.5,
    'identification_threshold': 0.40,
    'high_confidence_threshold': 0.85,
    'embedding_update_threshold': 0.50,
    'unknown_promotion_threshold': 20,
    'audio_accumulation_ms': 500,
    'transcription_model': 'tiny.en',
    'device': 'cpu',
    'db_path': 'conversation_history.db',
    'speaker_db_path': 'speaker_db_v2.json'
}

# Global state
db: Optional[ConversationDB] = None
core_pipeline: Optional[CorePipeline] = None


def init_systems():
    """Initialize pipeline and database"""
    global db, core_pipeline

    logger.info("Initializing Production Voice System v3...")

    # Initialize database
    db = ConversationDB(CONFIG['db_path'])
    logger.info("✓ Database initialized")

    # Initialize pipeline
    core_pipeline = CorePipeline(
        vad_threshold=CONFIG['vad_threshold'],
        vad_window_ms=100,
        identification_threshold=CONFIG['identification_threshold'],
        high_confidence_threshold=CONFIG['high_confidence_threshold'],
        embedding_update_threshold=CONFIG['embedding_update_threshold'],
        unknown_max_simultaneous=10,
        unknown_promotion_threshold=CONFIG['unknown_promotion_threshold'],
        audio_accumulation_ms=CONFIG['audio_accumulation_ms'],
        transcription_model=CONFIG['transcription_model'],
        enable_transcription=True,
        device=CONFIG['device']
    )
    logger.info("✓ Pipeline initialized")

    # Load existing speaker database
    if os.path.exists(CONFIG['speaker_db_path']):
        try:
            with open(CONFIG['speaker_db_path'], 'r') as f:
                speaker_db = json.load(f)
            core_pipeline.load_speaker_database(speaker_db)
            logger.info(f"✓ Loaded {core_pipeline.profile_manager.get_speaker_count()} speakers")
        except Exception as e:
            logger.error(f"Error loading speaker database: {e}")

    logger.info("✓ Production Voice System v3 ready")


def save_speaker_db():
    """Save speaker profiles to JSON"""
    try:
        if core_pipeline:
            db_export = core_pipeline.profile_manager.export_to_dict()
            with open(CONFIG['speaker_db_path'], 'w') as f:
                json.dump(db_export, f, indent=2)
    except Exception as e:
        logger.error(f"Error saving speaker database: {e}")


@app.on_event("startup")
async def startup_event():
    """Initialize on server startup"""
    init_systems()


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown"""
    save_speaker_db()
    logger.info("Server shutdown - speaker database saved")


# ==================== API ENDPOINTS ====================

@app.get("/")
async def root():
    """Health check endpoint"""
    return {
        "status": "ok",
        "version": "3.0-production",
        "message": "Production Voice System with Persistent Database",
        "features": [
            "Multi-speaker real-time diarization",
            "High-accuracy transcription (base.en)",
            "Unknown speaker auto-tracking",
            "Persistent conversation history",
            "Speaker analytics and statistics",
            "Transcript search",
            "Speaker relabeling",
            "<500ms latency"
        ]
    }


@app.get("/api/health")
async def health():
    """Detailed health check"""
    if not core_pipeline or not db:
        return {"status": "error", "message": "Systems not initialized"}

    stats = core_pipeline.get_statistics()

    return {
        "status": "ok",
        "pipeline": stats,
        "database": {
            "path": CONFIG['db_path'],
            "ready": True
        },
        "config": CONFIG
    }


# ==================== SPEAKER MANAGEMENT ====================

@app.get("/api/speakers")
async def get_speakers():
    """Get list of enrolled speakers"""
    if not core_pipeline:
        return {"speakers": [], "count": 0}

    speaker_ids = core_pipeline.profile_manager.get_all_speaker_ids()

    return {
        "speakers": speaker_ids,
        "count": len(speaker_ids),
        "unknown_speakers": len(core_pipeline.unknown_speakers)
    }


@app.post("/api/enroll")
async def enroll_speaker(audio: UploadFile, speaker_name: str = Form(...)):
    """
    Enroll a new speaker

    Requires:
    - audio: RAW float32 at 16kHz
    - speaker_name: Name for the speaker
    """
    if not core_pipeline or not db:
        raise HTTPException(status_code=500, detail="System not initialized")

    tmp_path = None
    try:
        content = await audio.read()

        if len(content) < 1000:
            return {"success": False, "message": "Audio file too small"}

        with tempfile.NamedTemporaryFile(delete=False, suffix=".raw") as tmp:
            tmp.write(content)
            tmp_path = tmp.name

        # Convert bytes to audio
        audio_data = np.frombuffer(
            content[:len(content) - len(content) % 4],
            dtype=np.float32
        )

        logger.info(f"Enrolling speaker: {speaker_name}")

        # Enroll
        result = core_pipeline.enroll_speaker(
            speaker_name=speaker_name,
            audio=audio_data,
            sample_rate=16000,
            min_duration=3.0
        )

        # Save database
        if result['success']:
            save_speaker_db()
            # Also add to conversation DB
            db.add_speaker(speaker_name, speaker_name, 'known')

        return result

    except Exception as e:
        logger.error(f"Enrollment error: {e}", exc_info=True)
        return {"success": False, "message": f"Enrollment failed: {str(e)}"}

    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


@app.delete("/api/reset")
async def reset_speakers():
    """Remove all speakers"""
    if not core_pipeline:
        return {"success": False, "message": "System not initialized"}

    core_pipeline.profile_manager.clear_all()
    core_pipeline.unknown_speakers.clear()

    if os.path.exists(CONFIG['speaker_db_path']):
        os.unlink(CONFIG['speaker_db_path'])

    return {"success": True, "message": "All speakers removed"}


# ==================== CONVERSATION ENDPOINTS ====================

@app.get("/api/conversations")
async def list_conversations(limit: int = 20):
    """List recent conversations"""
    if not db:
        return {"conversations": [], "count": 0}

    try:
        # Query recent conversations
        # (In full implementation, would have pagination)
        return {
            "conversations": [],  # TODO: implement query
            "count": 0
        }
    except Exception as e:
        logger.error(f"Error listing conversations: {e}")
        return {"error": str(e)}


@app.get("/api/conversation/{conversation_id}")
async def get_conversation(conversation_id: str):
    """Get full conversation transcript and metadata"""
    if not db:
        return {"error": "Database not available"}

    try:
        conv = db.get_conversation(conversation_id)
        if not conv:
            return {"error": "Conversation not found"}

        return conv

    except Exception as e:
        logger.error(f"Error retrieving conversation: {e}")
        return {"error": str(e)}


@app.get("/api/conversation/{conversation_id}/stats")
async def get_conversation_stats(conversation_id: str):
    """Get statistics for a conversation"""
    if not db:
        return {"error": "Database not available"}

    try:
        summary = db.get_conversation_summary(conversation_id)
        if not summary:
            return {"error": "Conversation not found"}

        return summary

    except Exception as e:
        logger.error(f"Error retrieving stats: {e}")
        return {"error": str(e)}


@app.get("/api/conversation/{conversation_id}/speaker/{speaker_id}/stats")
async def get_speaker_stats(conversation_id: str, speaker_id: str):
    """Get statistics for a specific speaker in a conversation"""
    if not db:
        return {"error": "Database not available"}

    try:
        stats = db.get_speaker_stats(conversation_id, speaker_id)
        if not stats:
            return {"error": "Statistics not found"}

        return stats

    except Exception as e:
        logger.error(f"Error retrieving speaker stats: {e}")
        return {"error": str(e)}


@app.get("/api/conversation/{conversation_id}/search")
async def search_conversation(conversation_id: str, query: str, limit: int = 50):
    """Search transcripts in a conversation"""
    if not db:
        return {"results": []}

    try:
        results = db.search_transcripts(query, conversation_id=conversation_id, limit=limit)
        return {"results": results, "count": len(results)}

    except Exception as e:
        logger.error(f"Error searching transcripts: {e}")
        return {"error": str(e)}


@app.post("/api/conversation/{conversation_id}/relabel-unknown")
async def relabel_unknown_speaker(
    conversation_id: str,
    unknown_speaker_id: str = Form(...),
    known_speaker_id: str = Form(...),
    known_speaker_name: str = Form(...)
):
    """
    Manually relabel unknown speaker as known
    (Updates all historical segments)
    """
    if not db:
        return {"success": False, "message": "Database not available"}

    try:
        success = db.relabel_speaker(
            conversation_id,
            unknown_speaker_id,
            known_speaker_id,
            known_speaker_name
        )

        return {
            "success": success,
            "message": "Speaker relabeled" if success else "Relabeling failed"
        }

    except Exception as e:
        logger.error(f"Error relabeling speaker: {e}")
        return {"success": False, "message": str(e)}


# ==================== WEBSOCKET STREAMING ====================

class WebSocketConnectionManager:
    """Manage WebSocket connections for real-time streaming"""

    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.pipelines: Dict[str, CorePipeline] = {}
        self.attributors: Dict[str, TranscriptAttributor] = {}
        self.conversation_ids: Dict[str, str] = {}  # client_id -> conversation_id

    async def connect(self, websocket: WebSocket, client_id: str):
        """Accept WebSocket connection and create session"""
        await websocket.accept()
        self.active_connections[client_id] = websocket

        # Create pipeline for this session
        pipeline = CorePipeline(
            vad_threshold=CONFIG['vad_threshold'],
            vad_window_ms=100,
            identification_threshold=CONFIG['identification_threshold'],
            high_confidence_threshold=CONFIG['high_confidence_threshold'],
            embedding_update_threshold=CONFIG['embedding_update_threshold'],
            unknown_max_simultaneous=10,
            unknown_promotion_threshold=CONFIG['unknown_promotion_threshold'],
            audio_accumulation_ms=CONFIG['audio_accumulation_ms'],
            transcription_model=CONFIG['transcription_model'],
            enable_transcription=True,
            device=CONFIG['device']
        )

        # Load existing speakers
        if core_pipeline:
            speaker_ids = core_pipeline.profile_manager.get_all_speaker_ids()
            for speaker_id in speaker_ids:
                profile = core_pipeline.profile_manager.get_speaker_profile(speaker_id)
                if profile and profile.embeddings:
                    # Copy embeddings to new pipeline
                    for emb in profile.embeddings:
                        pipeline.profile_manager.add_embedding_to_speaker(
                            speaker_id, emb, profile.get_average_confidence()
                        )

        self.pipelines[client_id] = pipeline

        # Create transcript attributor
        self.attributors[client_id] = TranscriptAttributor(db)

        # Start conversation in database
        conversation_id = db.start_conversation()
        self.conversation_ids[client_id] = conversation_id

        logger.info(f"Client {client_id} connected - conversation {conversation_id}")

    def disconnect(self, client_id: str):
        """Disconnect WebSocket and end session"""
        # End conversation
        if client_id in self.conversation_ids:
            conv_id = self.conversation_ids[client_id]
            if client_id in self.attributors:
                self.attributors[client_id].end_conversation(conv_id)
            db.end_conversation(conv_id)

        # Clean up
        if client_id in self.active_connections:
            del self.active_connections[client_id]
        if client_id in self.pipelines:
            del self.pipelines[client_id]
        if client_id in self.attributors:
            del self.attributors[client_id]
        if client_id in self.conversation_ids:
            del self.conversation_ids[client_id]

        logger.info(f"Client {client_id} disconnected")

    async def send_message(self, message: dict, client_id: str):
        """Send message to client"""
        if client_id in self.active_connections:
            try:
                await self.active_connections[client_id].send_json(message)
            except Exception as e:
                logger.error(f"Error sending message: {e}")


manager = WebSocketConnectionManager()


@app.websocket("/ws/stream/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    """
    WebSocket endpoint for real-time audio streaming

    Expects:
    - Binary frames with float32 audio at 16kHz
    - Chunk duration: 100ms-1s recommended

    Sends:
    - JSON messages with transcripts, speaker changes, overlaps, analytics
    """
    try:
        await manager.connect(websocket, client_id)

        await websocket.send_json({
            "type": "connected",
            "client_id": client_id,
            "message": "Connected to production voice system",
            "conversation_id": manager.conversation_ids.get(client_id)
        })

    except Exception as e:
        logger.error(f"Connection error: {e}")
        return

    chunk_count = 0

    try:
        while True:
            # Receive audio chunk
            data = await websocket.receive_bytes()
            chunk_count += 1

            audio_chunk = np.frombuffer(data, dtype=np.float32)
            logger.debug(f"Chunk {chunk_count}: {len(audio_chunk)} samples")

            if client_id not in manager.pipelines:
                break

            # Process audio
            pipeline = manager.pipelines[client_id]
            attributor = manager.attributors[client_id]
            conversation_id = manager.conversation_ids[client_id]

            results = pipeline.process_audio_chunk(audio_chunk, sample_rate=16000)

            # Route results to database and frontend
            for result in results:
                result_type = result.get('type')

                # Route to database
                if result_type == 'partial_transcript':
                    attributor.on_partial_transcript(
                        conversation_id,
                        result['speaker'],
                        result['text'],
                        result['session_time'],
                        result['confidence']
                    )

                elif result_type == 'speaker_change':
                    attributor.on_speaker_change(
                        conversation_id,
                        result.get('previous_speaker'),
                        result['new_speaker'],
                        result['session_time'],
                        result['confidence']
                    )

                elif result_type == 'overlap':
                    attributor.on_overlap(
                        conversation_id,
                        result['speakers'],
                        result.get('start_time', 0),
                        result.get('end_time', 0),
                        result['confidence'],
                        result.get('segment_count', 0)
                    )

                elif result_type == 'unknown_promoted':
                    attributor.on_unknown_promotion(
                        conversation_id,
                        result['old_id'],
                        result['new_id'],
                        result['new_id'],
                        result.get('session_time', 0),
                        result.get('embedding_count', 0)
                    )

                # Send to frontend
                await manager.send_message(result, client_id)

    except WebSocketDisconnect:
        logger.info(f"Client {client_id} disconnected after {chunk_count} chunks")
        manager.disconnect(client_id)

    except Exception as e:
        logger.error(f"WebSocket error: {e}", exc_info=True)
        manager.disconnect(client_id)


@app.get("/api/stream/stats/{client_id}")
async def get_stream_stats(client_id: str):
    """Get statistics for active stream"""
    if client_id not in manager.pipelines:
        return {"active": False}

    pipeline = manager.pipelines[client_id]
    conversation_id = manager.conversation_ids.get(client_id)

    stats = pipeline.get_statistics()

    if conversation_id:
        conv_stats = db.get_conversation_summary(conversation_id)
        stats['conversation'] = conv_stats

    return {"active": True, "stats": stats}


if __name__ == "__main__":
    import uvicorn

    logger.info("Starting Production Voice System v3")
    logger.info(f"Configuration: {CONFIG}")

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        log_level="info"
    )
