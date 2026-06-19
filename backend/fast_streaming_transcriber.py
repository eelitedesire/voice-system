"""
Fast Streaming Transcriber - ChatGPT-like speed
Uses small chunks with aggressive processing for instant feedback
"""

import os
import numpy as np
from faster_whisper import WhisperModel
from collections import deque
import time
from threading import Thread, Lock
from queue import Queue, Empty

os.environ['KMP_DUPLICATE_LIB_OK'] = 'TRUE'
os.environ['OMP_NUM_THREADS'] = '2'

class FastStreamingTranscriber:
    def __init__(self, sample_rate=16000):
        """
        Initialize fast streaming transcriber
        Uses tiny model for speed, processes in background thread
        """
        self.sample_rate = sample_rate
        
        # Use tiny model for speed
        print("Loading Whisper tiny model (fast)...")
        self.model = WhisperModel(
            "tiny.en", 
            device="cpu", 
            compute_type="int8",
            cpu_threads=2,
            num_workers=1
        )
        print("✓ Fast transcriber ready")
        
        # Audio buffer - rolling window
        self.audio_buffer = deque(maxlen=int(sample_rate * 30))  # 30s max
        self.buffer_lock = Lock()
        
        # Processing queue
        self.transcription_queue = Queue(maxsize=3)  # Max 3 pending
        self.result_queue = Queue()
        
        # Background processor
        self.processing = True
        self.processor_thread = Thread(target=self._process_loop, daemon=True)
        self.processor_thread.start()
        
        # State
        self.last_result = ""
        self.last_process_time = 0
        self.min_interval = 0.8  # Process every 800ms minimum
        
    def add_audio(self, audio_chunk: np.ndarray):
        """Add audio to buffer (non-blocking)"""
        with self.buffer_lock:
            self.audio_buffer.extend(audio_chunk)
        
        # Trigger processing if enough time passed
        now = time.time()
        if now - self.last_process_time >= self.min_interval:
            self._try_queue_processing()
    
    def _try_queue_processing(self):
        """Try to queue audio for processing (non-blocking)"""
        try:
            with self.buffer_lock:
                buffer_len = len(self.audio_buffer)
                
                # Need at least 1 second
                if buffer_len < self.sample_rate * 1.0:
                    return
                
                # Take last 3 seconds (or whatever available)
                take_samples = min(buffer_len, int(self.sample_rate * 3.0))
                audio = np.array(list(self.audio_buffer)[-take_samples:])
            
            # Try to queue (non-blocking)
            if not self.transcription_queue.full():
                self.transcription_queue.put_nowait((audio.copy(), time.time()))
                self.last_process_time = time.time()
        except:
            pass
    
    def _process_loop(self):
        """Background processing loop"""
        while self.processing:
            try:
                # Get audio to process (blocking with timeout)
                audio, timestamp = self.transcription_queue.get(timeout=0.1)
                
                # Quick transcribe
                result = self._transcribe_fast(audio)
                
                if result:
                    self.result_queue.put({
                        "text": result,
                        "timestamp": timestamp,
                        "is_partial": True
                    })
                    
            except Empty:
                continue
            except Exception as e:
                print(f"[FastTranscriber] Processing error: {e}")
    
    def _transcribe_fast(self, audio: np.ndarray) -> str:
        """Fast transcription with minimal overhead"""
        try:
            segments, info = self.model.transcribe(
                audio,
                language="en",
                task="transcribe",
                vad_filter=True,
                vad_parameters=dict(
                    min_silence_duration_ms=100,
                    threshold=0.3
                ),
                beam_size=1,  # Greedy decoding (fastest)
                best_of=1,
                temperature=0.0,
                condition_on_previous_text=False,
                no_speech_threshold=0.7,
                initial_prompt=None,
                word_timestamps=False
            )
            
            # Collect all segments
            text_parts = []
            for segment in segments:
                if segment.no_speech_prob < 0.7:
                    text = segment.text.strip()
                    if text:
                        text_parts.append(text)
            
            result = " ".join(text_parts).strip()
            
            # Filter out common hallucinations
            if result and not self._is_hallucination(result):
                return result
                
        except Exception as e:
            print(f"[FastTranscriber] Transcribe error: {e}")
        
        return ""
    
    def _is_hallucination(self, text: str) -> bool:
        """Detect common Whisper hallucinations"""
        text_lower = text.lower()
        
        # Common hallucinations
        hallucinations = [
            "thank you for watching",
            "subscribe",
            "like and subscribe",
            "thanks for watching",
            "you",
            ".",
            "...",
        ]
        
        if len(text) < 3:
            return True
            
        for halluc in hallucinations:
            if text_lower == halluc:
                return True
        
        return False
    
    def get_result(self):
        """Get transcription result (non-blocking)"""
        try:
            return self.result_queue.get_nowait()
        except Empty:
            return None
    
    def stop(self):
        """Stop background processing"""
        self.processing = False
        if self.processor_thread.is_alive():
            self.processor_thread.join(timeout=1.0)
