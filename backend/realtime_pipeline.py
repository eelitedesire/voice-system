import os
import asyncio
import numpy as np
import torch
from typing import Dict, Optional, Tuple, List
from datetime import datetime
import time
from scipy.spatial.distance import cosine
from speechbrain.pretrained import EncoderClassifier
import webrtcvad
import struct

from streaming_transcription import StreamingTranscriber
from speaker_diarization import SpeakerDiarizer, SpeakerSegment
from overlap_detection import OverlapDetector

class RealtimeSpeechPipeline:
    def __init__(self, speaker_db: Dict[str, List[float]], 
                 identification_threshold: float = 0.35,
                 vad_aggressiveness: int = 2):
        
        self.speaker_db = speaker_db
        self.identification_threshold = identification_threshold
        
        self.transcriber = StreamingTranscriber(
            sample_rate=16000,
            chunk_duration=2.0,  # Increased from 0.3s to 2.0s for better transcription
            overlap=0.5
        )
        
        self.diarizer = SpeakerDiarizer(
            pause_threshold=0.7,
            min_segment_duration=0.3
        )
        
        self.overlap_detector = OverlapDetector(
            window_size=0.5,
            energy_threshold=0.02
        )
        
        self.speaker_model = EncoderClassifier.from_hparams(
            source="speechbrain/spkrec-ecapa-voxceleb",
            savedir="pretrained_models/spkrec-ecapa-voxceleb"
        )
        
        self.vad = webrtcvad.Vad(vad_aggressiveness)
        
        self.audio_accumulator = []
        self.accumulated_duration = 0.0
        self.target_identification_duration = 1.0
        
        self.session_start_time = time.time()
        self.last_speaker = None
        self.last_confidence = 0.0
        self.speaker_consistency_buffer = []
        
        self.transcript_blocks = []
        self.current_block = None
        self.vad_accumulator = np.array([], dtype=np.float32)
        
    def process_audio_chunk(self, audio_chunk: np.ndarray, sample_rate: int = 16000) -> List[Dict]:
        print(f"[Pipeline] process_audio_chunk called: {len(audio_chunk)} samples")
        results = []
        
        if sample_rate != 16000:
            print(f"[Pipeline] Wrong sample rate: {sample_rate}")
            return results
            
        # Accumulate input audio chunks
        self.vad_accumulator = np.concatenate([self.vad_accumulator, audio_chunk])
        print(f"[Pipeline] VAD accumulator: {len(self.vad_accumulator)} samples")
        
        # Only process VAD and transcription once we have at least 480 samples (30ms)
        if len(self.vad_accumulator) < 480:
            print(f"[Pipeline] Not enough samples in accumulator ({len(self.vad_accumulator)} < 480)")
            return results
            
        # Consume the accumulated audio for this processing step
        process_chunk = self.vad_accumulator
        self.vad_accumulator = np.array([], dtype=np.float32)
        
        has_speech = self._check_vad(process_chunk, sample_rate)
        print(f"[Pipeline] VAD check: has_speech={has_speech} for {len(process_chunk)} samples")
        
        if not has_speech:
            self.diarizer.mark_silence(time.time() - self.session_start_time)
            return results
            
        self.diarizer.mark_speech(time.time() - self.session_start_time)
        
        self.audio_accumulator.append(process_chunk)
        self.accumulated_duration += len(process_chunk) / sample_rate
        print(f"[Pipeline] Speech detected! Accumulated {self.accumulated_duration:.2f}s")
        
        self.transcriber.add_audio(process_chunk)
        print(f"[Pipeline] Audio added to transcriber")
        
        pending_audio = self.transcriber.get_pending_audio()
        if pending_audio is not None:
            print(f"[Transcription] Processing audio chunk of {len(pending_audio)} samples ({len(pending_audio)/16000:.2f}s)")
            transcription_result = self.transcriber.transcribe_chunk(pending_audio)
            
            if transcription_result:
                text, is_partial = transcription_result
                print(f"[Transcription] Result: '{text}' (partial={is_partial})")
            else:
                text, is_partial = None, False
                print(f"[Transcription] No text returned")
            
            if text:
                current_speaker = self.last_speaker if self.last_speaker else "Unknown"
                current_confidence = self.last_confidence
                
                timestamp = time.time() - self.session_start_time
                
                new_segment = self.diarizer.should_create_new_segment(
                    current_speaker, timestamp
                )
                
                if new_segment or self.current_block is None:
                    if self.current_block:
                        results.append(self._finalize_block())
                        
                    self.current_block = {
                        "speaker": current_speaker,
                        "confidence": current_confidence,
                        "text": text,
                        "start_timestamp": datetime.now().strftime("%H:%M:%S"),
                        "end_timestamp": datetime.now().strftime("%H:%M:%S"),
                        "is_partial": is_partial,
                        "timestamp": timestamp
                    }
                else:
                    self.current_block["text"] += " " + text
                    self.current_block["end_timestamp"] = datetime.now().strftime("%H:%M:%S")
                    self.current_block["is_partial"] = is_partial
                    
                results.append({
                    "type": "partial_transcript" if is_partial else "transcript",
                    "speaker": current_speaker,
                    "confidence": current_confidence,
                    "text": text,
                    "timestamp": datetime.now().strftime("%H:%M:%S"),
                    "is_partial": is_partial
                })
        
        if self.accumulated_duration >= self.target_identification_duration:
            print(f"[Pipeline] Running speaker identification on {self.accumulated_duration:.2f}s of audio")
            combined_audio = np.concatenate(self.audio_accumulator)
            
            speaker, confidence = self._identify_speaker(combined_audio)
            print(f"[Pipeline] Speaker ID result: {speaker} (confidence: {confidence:.3f})")
            
            is_overlap = self.overlap_detector.detect_overlap(combined_audio, sample_rate)
            
            if is_overlap:
                overlap_detected, speakers_list = self.overlap_detector.add_speaker_event(
                    speaker, time.time() - self.session_start_time
                )
                
                if overlap_detected and len(speakers_list) > 1:
                    results.append({
                        "type": "overlap",
                        "speakers": speakers_list,
                        "timestamp": datetime.now().strftime("%H:%M:%S")
                    })
            
            self.audio_accumulator = []
            self.accumulated_duration = 0.0
            
            if speaker and confidence >= self.identification_threshold:
                self.speaker_consistency_buffer.append((speaker, confidence))
                if len(self.speaker_consistency_buffer) > 3:
                    self.speaker_consistency_buffer.pop(0)
                    
                if len(self.speaker_consistency_buffer) >= 2:
                    consistent_speaker = self._get_consistent_speaker()
                    if consistent_speaker:
                        speaker = consistent_speaker
                        print(f"[Pipeline] Consistent speaker identified: {speaker}")
                
                # Send speaker update to frontend
                results.append({
                    "type": "speaker_identified",
                    "speaker": speaker,
                    "confidence": confidence,
                    "timestamp": datetime.now().strftime("%H:%M:%S")
                })
                        
        return results
        
    def _check_vad(self, audio: np.ndarray, sample_rate: int) -> bool:
        if len(audio) < 480:
            return False
            
        pcm_data = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
        
        frame_duration_ms = 30
        frame_size = int(sample_rate * frame_duration_ms / 1000)
        
        speech_frames = 0
        total_frames = 0
        
        for i in range(0, len(pcm_data) - frame_size, frame_size):
            frame = pcm_data[i:i+frame_size]
            frame_bytes = struct.pack(f"{len(frame)}h", *frame)
            try:
                if self.vad.is_speech(frame_bytes, sample_rate):
                    speech_frames += 1
                total_frames += 1
            except:
                continue
                
        speech_ratio = speech_frames / total_frames if total_frames > 0 else 0.0
        return speech_ratio > 0.3
        
    def _identify_speaker(self, audio: np.ndarray) -> Tuple[Optional[str], float]:
        print(f"[Speaker ID] Starting identification with {len(audio)} samples ({len(audio)/16000:.2f}s)")
        
        if len(self.speaker_db) == 0:
            print(f"[Speaker ID] No speakers in database")
            return None, 0.0
            
        if len(audio) < 16000 * 0.5:
            print(f"[Speaker ID] Audio too short ({len(audio)/16000:.2f}s < 0.5s)")
            return None, 0.0
            
        try:
            audio_tensor = torch.FloatTensor(audio).unsqueeze(0)
            audio_tensor = torch.clamp(audio_tensor, -1.0, 1.0)
            
            print(f"[Speaker ID] Extracting embedding...")
            with torch.no_grad():
                embedding = self.speaker_model.encode_batch(audio_tensor)
            
            embedding_np = embedding.squeeze().cpu().numpy()
            
            # Normalize embedding to unit length (must match enrollment normalization)
            embedding_norm = np.linalg.norm(embedding_np)
            if embedding_norm > 0:
                embedding_np = embedding_np / embedding_norm
            
            print(f"[Speaker ID] Comparing with {len(self.speaker_db)} enrolled speakers:")
            
            best_speaker = None
            best_similarity = 0.0
            
            for speaker_name, stored_data in self.speaker_db.items():
                # Handle both old format (list) and new format (dict with 'embedding' key)
                stored_embedding = stored_data.get('embedding', stored_data) if isinstance(stored_data, dict) else stored_data
                stored_embedding = np.array(stored_embedding).flatten()
                
                similarity = 1 - cosine(embedding_np, stored_embedding)
                print(f"[Speaker ID]   {speaker_name}: {similarity:.4f}")
                
                if similarity > best_similarity:
                    best_similarity = similarity
                    best_speaker = speaker_name
                    
            print(f"[Speaker ID] Best match: {best_speaker} ({best_similarity:.4f})")
            print(f"[Speaker ID] Threshold: {self.identification_threshold}")
            
            if best_similarity >= self.identification_threshold:
                self.last_speaker = best_speaker
                self.last_confidence = best_similarity
                print(f"[Speaker ID] ✓ Identified as: {best_speaker}")
                return best_speaker, best_similarity
            else:
                print(f"[Speaker ID] ✗ Below threshold - returning Unknown")
                return "Unknown", best_similarity
                
        except Exception as e:
            print(f"[Speaker ID] ERROR: {e}")
            import traceback
            traceback.print_exc()
            return None, 0.0
            
    def _get_consistent_speaker(self) -> Optional[str]:
        if len(self.speaker_consistency_buffer) < 2:
            return None
            
        speaker_counts = {}
        for speaker, conf in self.speaker_consistency_buffer:
            if conf >= self.identification_threshold:
                speaker_counts[speaker] = speaker_counts.get(speaker, 0) + 1
                
        if speaker_counts:
            most_common = max(speaker_counts.items(), key=lambda x: x[1])
            if most_common[1] >= 2:
                return most_common[0]
                
        return None
        
    def _finalize_block(self) -> Dict:
        if not self.current_block:
            return {}
            
        finalized = {
            "type": "transcript_block",
            **self.current_block,
            "is_partial": False
        }
        
        self.transcript_blocks.append(finalized)
        return finalized
        
    def get_transcript_history(self) -> List[Dict]:
        history = list(self.transcript_blocks)
        if self.current_block:
            history.append({
                "type": "transcript_block",
                **self.current_block
            })
        return history
        
    def reset(self):
        self.audio_accumulator = []
        self.accumulated_duration = 0.0
        self.speaker_consistency_buffer = []
        self.transcript_blocks = []
        self.current_block = None
        self.session_start_time = time.time()
        self.vad_accumulator = np.array([], dtype=np.float32)
