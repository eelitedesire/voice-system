"""
Real-Time Diarization Pipeline (Utterr-Inspired)
Integrates: Silero VAD + WeSpeaker/ECAPA + Pending Speaker System + Multi-Embedding Profiles
"""

import numpy as np
import time
from typing import Dict, List, Optional, Tuple, Literal
from datetime import datetime

from silero_vad_engine import SileroVADEngine
from speaker_embedding_engine import SpeakerEmbeddingEngine
from speaker_profile_manager import SpeakerProfileManager
from pending_speaker_system import PendingSpeakerSystem
from speaker_clustering import SpeakerClustering
from fast_streaming_transcriber import FastStreamingTranscriber


class RealtimeDiarizationPipeline:
    """
    Production-quality real-time speaker diarization with live transcription
    
    Architecture:
        Audio Input → Silero VAD → Embedding Extraction → Speaker Matching
        ├── Pending Speaker System (for unknown voices)
        ├── Multi-Embedding Profiles (for known speakers)
        └── Transcription (Faster-Whisper)
    """
    
    def __init__(
        self,
        # Model configuration
        embedding_model: Literal["wespeaker", "ecapa"] = "ecapa",
        device: str = "cpu",
        
        # VAD configuration
        vad_threshold: float = 0.5,
        min_speech_duration: float = 0.5,
        
        # Speaker identification
        identification_threshold: float = 0.40,  # Similarity threshold for known speaker
        embedding_update_threshold: float = 0.50,  # Threshold to update profile
        
        # Pending speaker system
        pending_enabled: bool = True,
        pending_threshold: float = 0.30,  # Below this → pending queue
        min_pending_embeddings: int = 15,
        
        # Short speech handling
        min_embedding_duration: float = 0.8,  # Minimum audio for reliable embedding
        
        # Speaker stability
        consistency_buffer_size: int = 3,  # Smooth speaker changes
        
        # Audio accumulation
        target_identification_duration: float = 1.5,  # Accumulate X seconds for ID
        
        # Transcription
        enable_transcription: bool = True
    ):
        # Initialize engines
        print("Initializing Real-Time Diarization Pipeline...")
        
        self.vad = SileroVADEngine(threshold=vad_threshold)
        self.embedding_engine = SpeakerEmbeddingEngine(
            model_type=embedding_model,
            device=device
        )
        self.profile_manager = SpeakerProfileManager()
        self.pending_system = PendingSpeakerSystem(
            min_embeddings_for_promotion=min_pending_embeddings,
            pending_similarity_threshold=pending_threshold,
            enabled=pending_enabled
        )
        self.clustering = SpeakerClustering()
        
        # Transcription
        self.enable_transcription = enable_transcription
        if enable_transcription:
            self.transcriber = FastStreamingTranscriber(sample_rate=16000)
        else:
            self.transcriber = None
        
        # Configuration
        self.identification_threshold = identification_threshold
        self.embedding_update_threshold = embedding_update_threshold
        self.min_speech_duration = min_speech_duration
        self.min_embedding_duration = min_embedding_duration
        self.consistency_buffer_size = consistency_buffer_size
        self.target_identification_duration = target_identification_duration
        
        # Runtime state
        self.audio_accumulator = []
        self.accumulated_duration = 0.0
        self.last_speaker = None
        self.last_confidence = 0.0
        self.speaker_consistency_buffer = []  # [(speaker, confidence, timestamp), ...]
        self.vad_accumulator = np.array([], dtype=np.float32)  # Buffer for VAD
        
        # Transcription state
        self.current_transcript_block = None
        self.transcript_history = []
        
        # Session tracking
        self.session_start_time = time.time()
        
        print("✓ Pipeline initialized successfully")
        print(f"  - VAD: Silero (threshold={vad_threshold})")
        print(f"  - Embeddings: {embedding_model.upper()} ({self.embedding_engine.embedding_dim}-dim)")
        print(f"  - Pending System: {'Enabled' if pending_enabled else 'Disabled'}")
        print(f"  - Transcription: {'Enabled' if enable_transcription else 'Disabled'}")
    
    def load_speaker_database(self, speaker_db: Dict[str, List[float]]):
        """
        Load existing speaker database (from legacy format)
        
        Args:
            speaker_db: Dict mapping speaker_name -> embedding (as list)
        """
        self.profile_manager.import_from_dict(speaker_db)
        print(f"Loaded {self.profile_manager.get_speaker_count()} speakers from database")
    
    def process_audio_chunk(
        self,
        audio_chunk: np.ndarray,
        sample_rate: int = 16000
    ) -> List[Dict]:
        """
        Process a chunk of audio and return diarization + transcription results
        
        Args:
            audio_chunk: Audio samples (float32, -1 to 1)
            sample_rate: Sample rate (must be 16000)
            
        Returns:
            List of result dictionaries containing transcripts, speaker changes, etc.
        """
        results = []
        
        if sample_rate != 16000:
            print(f"[Pipeline] Invalid sample rate: {sample_rate}, expected 16000")
            return results
        
        # Step 1: Always feed audio to transcriber regardless of VAD
        if self.transcriber is not None:
            self.transcriber.add_audio(audio_chunk)
            
            # Check for transcription results (non-blocking)
            result = self.transcriber.get_result()
            if result:
                current_speaker = self.last_speaker if self.last_speaker else "Unknown"
                results.append({
                    "type": "transcript",
                    "speaker": current_speaker,
                    "confidence": self.last_confidence,
                    "text": result["text"],
                    "timestamp": datetime.now().strftime("%H:%M:%S"),
                    "is_partial": result.get("is_partial", True),
                    "session_time": time.time() - self.session_start_time
                })
        
        # Step 2: Accumulate for VAD (needs ~500ms for reliable detection)
        self.vad_accumulator = np.concatenate([self.vad_accumulator, audio_chunk])
        vad_window_size = int(sample_rate * 0.5)  # 500ms window
        
        if len(self.vad_accumulator) < vad_window_size:
            # Not enough audio yet for VAD, just return any transcription results already queued
            return results
        
        # Use accumulated window for VAD check, keep remainder
        vad_window = self.vad_accumulator[:vad_window_size]
        self.vad_accumulator = self.vad_accumulator[vad_window_size:]
        
        has_speech = self.vad.detect_speech(vad_window, sample_rate)
        
        if not has_speech:
            return results
        
        # Step 3: Accumulate speech audio for speaker identification
        self.audio_accumulator.append(vad_window.copy())
        self.accumulated_duration += len(vad_window) / sample_rate
        if self.accumulated_duration >= self.target_identification_duration:
            # Concatenate accumulated audio
            combined_audio = np.concatenate(self.audio_accumulator)
            
            # Clear accumulator
            self.audio_accumulator = []
            self.accumulated_duration = 0.0
            
            # Skip if too short for reliable embedding
            if len(combined_audio) / sample_rate < self.min_embedding_duration:
                return results
            
            # Extract embedding
            embedding = self.embedding_engine.extract_embedding(
                combined_audio,
                sample_rate=sample_rate,
                min_duration=self.min_embedding_duration
            )
            
            if embedding is None:
                return results
            
            # Identify speaker
            speaker_id, confidence = self._identify_speaker(embedding)
            
            # Add to consistency buffer
            self.speaker_consistency_buffer.append((
                speaker_id, confidence, time.time()
            ))
            
            # Keep buffer size limited
            if len(self.speaker_consistency_buffer) > self.consistency_buffer_size:
                self.speaker_consistency_buffer.pop(0)
            
            # Get stable speaker (smoothed)
            stable_speaker = self._get_stable_speaker()
            
            # Check if speaker changed
            if stable_speaker and stable_speaker != self.last_speaker:
                # Speaker change detected
                speaker_change_result = {
                    "type": "speaker_change",
                    "previous_speaker": self.last_speaker,
                    "new_speaker": stable_speaker,
                    "confidence": confidence,
                    "timestamp": datetime.now().strftime("%H:%M:%S"),
                    "session_time": time.time() - self.session_start_time
                }
                
                results.append(speaker_change_result)
                
                self.last_speaker = stable_speaker
                self.last_confidence = confidence
            
            # Check for pending speaker promotion
            if self.pending_system.should_check_promotion():
                promotion_result = self._attempt_pending_promotion()
                if promotion_result:
                    results.append(promotion_result)
        
        return results
    
    def _identify_speaker(
        self,
        embedding: np.ndarray
    ) -> Tuple[Optional[str], float]:
        """
        Identify speaker from embedding
        
        Returns:
            (speaker_id, confidence) or ("pending", confidence) or (None, 0.0)
        """
        # Get all known speaker embeddings
        known_embeddings = self.profile_manager.get_all_representative_embeddings(
            use_median=True
        )
        
        if not known_embeddings:
            # No known speakers - add to pending
            if self.pending_system.is_enabled():
                self.pending_system.add_to_pending(embedding, time.time())
                return "pending", 0.0
            else:
                # Create first speaker automatically
                return None, 0.0
        
        # Compare with all known speakers
        best_speaker = None
        best_similarity = 0.0
        
        for speaker_id, speaker_emb in known_embeddings.items():
            similarity = self.embedding_engine.compute_similarity(
                embedding, speaker_emb
            )
            
            if similarity > best_similarity:
                best_similarity = similarity
                best_speaker = speaker_id
        
        # Decision logic
        if best_similarity >= self.embedding_update_threshold:
            # High confidence match - update speaker profile
            self.profile_manager.add_embedding_to_speaker(
                best_speaker, embedding, best_similarity, time.time()
            )
            return best_speaker, best_similarity
        
        elif best_similarity >= self.identification_threshold:
            # Medium confidence - identify but don't update profile
            return best_speaker, best_similarity
        
        else:
            # Low confidence - add to pending
            if self.pending_system.is_enabled():
                self.pending_system.add_to_pending(embedding, time.time())
                return "pending", best_similarity
            else:
                # Return best match even if low confidence
                return best_speaker, best_similarity
    
    def _get_stable_speaker(self) -> Optional[str]:
        """
        Get stable speaker from consistency buffer
        Prevents rapid speaker switching
        """
        if len(self.speaker_consistency_buffer) < 2:
            return self.last_speaker
        
        # Count speaker occurrences with sufficient confidence
        speaker_votes = {}
        for speaker, conf, _ in self.speaker_consistency_buffer:
            if conf >= self.identification_threshold and speaker != "pending":
                speaker_votes[speaker] = speaker_votes.get(speaker, 0) + 1
        
        if not speaker_votes:
            return self.last_speaker
        
        # Get most voted speaker
        stable_speaker = max(speaker_votes.items(), key=lambda x: x[1])[0]
        
        # Require at least 2 votes for speaker change
        if speaker_votes[stable_speaker] >= 2:
            return stable_speaker
        
        return self.last_speaker
    
    def _attempt_pending_promotion(self) -> Optional[Dict]:
        """
        Attempt to promote pending speaker to known speaker
        
        Returns:
            Result dict if promotion occurred, None otherwise
        """
        cluster_result = self.pending_system.analyze_pending_cluster()
        
        if cluster_result is None:
            return None
        
        cluster_indices, confidence = cluster_result
        
        # Promote to new speaker
        embeddings, start_time, end_time = self.pending_system.promote_to_speaker(
            cluster_indices
        )
        
        # Create new speaker profile
        new_speaker_id = f"Speaker_{self.profile_manager.get_speaker_count() + 1}"
        self.profile_manager.create_speaker(new_speaker_id)
        
        # Add all embeddings from cluster
        for emb in embeddings:
            self.profile_manager.add_embedding_to_speaker(
                new_speaker_id, emb, confidence
            )
        
        return {
            "type": "new_speaker_detected",
            "speaker_id": new_speaker_id,
            "confidence": confidence,
            "embedding_count": len(embeddings),
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "session_time": time.time() - self.session_start_time
        }
    
    def enroll_speaker(
        self,
        speaker_name: str,
        audio: np.ndarray,
        sample_rate: int = 16000,
        min_duration: float = 3.0
    ) -> Dict:
        """
        Enroll a new speaker from audio
        
        Args:
            speaker_name: Name for the speaker
            audio: Audio samples
            sample_rate: Sample rate
            min_duration: Minimum required duration
            
        Returns:
            Result dict with success status
        """
        duration = len(audio) / sample_rate
        
        if duration < min_duration:
            return {
                "success": False,
                "message": f"Audio too short ({duration:.1f}s). Need at least {min_duration}s"
            }
        
        # Check speech content
        has_speech = self.vad.detect_speech(audio, sample_rate)
        if not has_speech:
            return {
                "success": False,
                "message": "No speech detected in enrollment audio"
            }
        
        # Extract speech segments
        speech_segments = self.vad.extract_speech_segments(audio, sample_rate)
        
        if not speech_segments:
            return {
                "success": False,
                "message": "Could not extract speech segments"
            }
        
        # Extract embeddings from each segment
        embeddings = []
        for segment in speech_segments:
            if len(segment) / sample_rate >= 0.5:  # At least 0.5 seconds (was 1.0)
                emb = self.embedding_engine.extract_embedding(
                    segment, sample_rate, min_duration=0.5
                )
                if emb is not None:
                    embeddings.append(emb)
        
        if len(embeddings) < 1:
            return {
                "success": False,
                "message": f"No clear speech detected. Please speak louder and closer to the microphone."
            }
        
        # Create speaker profile
        try:
            speaker_id = self.profile_manager.create_speaker(speaker_name)
            
            # Add all embeddings
            for emb in embeddings:
                self.profile_manager.add_embedding_to_speaker(
                    speaker_id, emb, 1.0
                )
            
            return {
                "success": True,
                "message": f"Speaker '{speaker_name}' enrolled successfully",
                "speaker_id": speaker_id,
                "embedding_count": len(embeddings),
                "duration": duration
            }
            
        except ValueError as e:
            return {
                "success": False,
                "message": str(e)
            }
    
    def reset(self):
        """Reset pipeline state"""
        self.audio_accumulator = []
        self.accumulated_duration = 0.0
        self.last_speaker = None
        self.last_confidence = 0.0
        self.speaker_consistency_buffer = []
        self.vad_accumulator = np.array([], dtype=np.float32)
        self.current_transcript_block = None
        self.transcript_history = []
        self.session_start_time = time.time()
        self.pending_system.clear_pending()
    
    def get_statistics(self) -> Dict:
        """Get pipeline statistics"""
        return {
            "known_speakers": self.profile_manager.get_speaker_count(),
            "pending_embeddings": self.pending_system.get_pending_count(),
            "current_speaker": self.last_speaker,
            "current_confidence": self.last_confidence,
            "session_duration": time.time() - self.session_start_time,
            "pending_enabled": self.pending_system.is_enabled()
        }
