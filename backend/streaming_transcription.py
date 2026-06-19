import os
import asyncio
import numpy as np
import torch
import torchaudio
from faster_whisper import WhisperModel
from collections import deque
from datetime import datetime
import threading
from queue import Queue
import time

class StreamingTranscriber:
    def __init__(self, sample_rate=16000, chunk_duration=2.0, overlap=0.5):
        os.environ['KMP_DUPLICATE_LIB_OK'] = 'TRUE'
        os.environ['OMP_NUM_THREADS'] = '1'
        
        self.sample_rate = sample_rate
        self.chunk_duration = chunk_duration
        self.overlap = overlap
        self.chunk_size = int(sample_rate * chunk_duration)
        self.overlap_size = int(sample_rate * overlap)
        
        self.model = WhisperModel("base.en", device="cpu", compute_type="int8", 
                                  cpu_threads=1, num_workers=1)
        
        self.audio_buffer = deque(maxlen=int(sample_rate * 30))  # 30s max
        self.last_transcription_time = 0
        self.partial_text = ""
        
    def add_audio(self, audio_chunk: np.ndarray):
        self.audio_buffer.extend(audio_chunk)
        
    def get_pending_audio(self):
        if len(self.audio_buffer) >= self.chunk_size:
            audio = np.array(list(self.audio_buffer)[:self.chunk_size])
            for _ in range(self.chunk_size - self.overlap_size):
                if self.audio_buffer:
                    self.audio_buffer.popleft()
            return audio
        return None
        
    def transcribe_chunk(self, audio: np.ndarray):
        print(f"[Transcriber] transcribe_chunk called with {len(audio)} samples ({len(audio)/16000:.2f}s)")
        if len(audio) < self.sample_rate * 1.0:  # Need at least 1 second
            print(f"[Transcriber] Audio too short ({len(audio)/self.sample_rate:.2f}s < 1.0s)")
            return None, False
            
        try:
            print(f"[Transcriber] Starting Whisper transcription...")
            segments, info = self.model.transcribe(
                audio,
                language="en",
                task="transcribe",
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=100),  # More sensitive
                condition_on_previous_text=False,
                no_speech_threshold=0.6,
                beam_size=5,
                best_of=5,
            )
            
            text_parts = []
            segment_count = 0
            
            for segment in list(segments):
                segment_count += 1
                print(f"[Transcriber] Segment {segment_count}: no_speech_prob={segment.no_speech_prob:.2f}, avg_logprob={segment.avg_logprob:.2f}")
                if segment.no_speech_prob > 0.6:
                    print(f"[Transcriber] Skipping segment (high no_speech_prob)")
                    continue
                if segment.avg_logprob < -1.5:
                    print(f"[Transcriber] Skipping segment (low avg_logprob)")
                    continue
                    
                text = segment.text.strip()
                print(f"[Transcriber] Segment text: '{text}'")
                if text and self._is_english(text):
                    text_parts.append(text)
                    
            full_text = " ".join(text_parts).strip()
            print(f"[Transcriber] Final text: '{full_text}' ({len(text_parts)} segments, {segment_count} total)")
            
            if full_text:
                is_partial = full_text[-1] not in '.!?'
                print(f"[Transcriber] Returning: text='{full_text}', is_partial={is_partial}")
                return full_text, is_partial
            else:
                print(f"[Transcriber] No text found after filtering {segment_count} segments")
                return None, False
                
        except Exception as e:
            print(f"[Transcriber] ERROR: {e}")
            import traceback
            traceback.print_exc()
            return None, False
        
    def _is_english(self, text: str) -> bool:
        english_chars = sum(c.isalpha() and ord(c) < 128 for c in text)
        return english_chars / len(text) > 0.7 if text else False
