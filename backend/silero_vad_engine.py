"""
Silero VAD Engine
High-accuracy Voice Activity Detection using Silero VAD model
Much better than WebRTC VAD for distinguishing speech from noise
"""

import numpy as np
import torch
from typing import Optional, List, Tuple, Union

class SileroVADEngine:
    def __init__(
        self,
        threshold: float = 0.5,
        min_speech_duration_ms: int = 250,
        min_silence_duration_ms: int = 100,
        speech_pad_ms: int = 30
    ):
        """
        Initialize Silero VAD engine
        
        Args:
            threshold: Speech probability threshold (0.0-1.0)
            min_speech_duration_ms: Minimum duration to consider as speech
            min_silence_duration_ms: Minimum silence to split speech segments
            speech_pad_ms: Padding around speech segments
        """
        self.threshold = threshold
        self.min_speech_duration_ms = min_speech_duration_ms
        self.min_silence_duration_ms = min_silence_duration_ms
        self.speech_pad_ms = speech_pad_ms
        
        self.model = None
        self.utils = None
        self._load_model()
    
    def _load_model(self):
        """Load Silero VAD model from torch hub"""
        try:
            print("Loading Silero VAD model...")
            model, utils = torch.hub.load(
                repo_or_dir='snakers4/silero-vad',
                model='silero_vad',
                force_reload=False,
                onnx=False
            )
            
            self.model = model.to("cpu")  # Always use CPU for VAD (lightweight)
            self.utils = utils
            
            # Extract utility functions
            (
                self.get_speech_timestamps,
                self.save_audio,
                self.read_audio,
                self.VADIterator,
                self.collect_chunks
            ) = utils
            
            print("✓ Silero VAD model loaded successfully")
            
        except Exception as e:
            print(f"Failed to load Silero VAD: {e}")
            raise RuntimeError("Could not load Silero VAD model")
    
    def detect_speech(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
        return_timestamps: bool = False
    ) -> Union[bool, Tuple[bool, List[dict]]]:
        """
        Detect if audio contains speech
        
        Args:
            audio: Audio samples as float32 numpy array [-1, 1]
            sample_rate: Audio sample rate (must be 16000)
            return_timestamps: If True, return speech timestamps
            
        Returns:
            If return_timestamps=False: bool indicating speech presence
            If return_timestamps=True: (has_speech, timestamps)
        """
        if sample_rate != 16000:
            raise ValueError("Silero VAD requires 16kHz audio")
        
        # Silero VAD requires at least 250ms of audio
        if len(audio) < sample_rate * 0.25:
            return (False, []) if return_timestamps else False
        
        # Clip audio to safe range
        audio = np.clip(audio, -1.0, 1.0)
        
        # Convert to torch tensor
        audio_tensor = torch.from_numpy(audio.astype(np.float32))
        
        try:
            with torch.no_grad():
                speech_timestamps = self.get_speech_timestamps(
                    audio_tensor,
                    self.model,
                    threshold=self.threshold,
                    sampling_rate=sample_rate,
                    min_speech_duration_ms=self.min_speech_duration_ms,
                    min_silence_duration_ms=self.min_silence_duration_ms,
                    speech_pad_ms=self.speech_pad_ms,
                    return_seconds=False
                )
            
            has_speech = len(speech_timestamps) > 0
            
            if return_timestamps:
                return has_speech, speech_timestamps
            return has_speech
            
        except Exception as e:
            print(f"VAD error: {e}")
            return (False, []) if return_timestamps else False
    
    def get_speech_probability(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000
    ) -> float:
        """
        Get speech probability for an audio chunk
        
        Returns:
            Speech probability [0.0, 1.0]
        """
        if sample_rate != 16000:
            raise ValueError("Silero VAD requires 16kHz audio")
        
        if len(audio) < 512:  # Minimum chunk size
            return 0.0
        
        # Clip audio
        audio = np.clip(audio, -1.0, 1.0)
        audio_tensor = torch.from_numpy(audio.astype(np.float32))
        
        try:
            with torch.no_grad():
                speech_prob = self.model(audio_tensor, sample_rate).item()
            return float(np.clip(speech_prob, 0.0, 1.0))
        except Exception as e:
            print(f"VAD probability error: {e}")
            return 0.0
    
    def extract_speech_segments(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000
    ) -> List[np.ndarray]:
        """
        Extract only the speech segments from audio
        
        Returns:
            List of speech audio segments
        """
        has_speech, timestamps = self.detect_speech(
            audio, sample_rate, return_timestamps=True
        )
        
        if not has_speech:
            return []
        
        segments = []
        for ts in timestamps:
            start_sample = ts['start']
            end_sample = ts['end']
            segment = audio[start_sample:end_sample]
            if len(segment) > 0:
                segments.append(segment)
        
        return segments
    
    def compute_speech_ratio(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000
    ) -> float:
        """
        Compute the ratio of speech to total duration
        
        Returns:
            Speech ratio [0.0, 1.0]
        """
        has_speech, timestamps = self.detect_speech(
            audio, sample_rate, return_timestamps=True
        )
        
        if not has_speech:
            return 0.0
        
        total_speech_samples = sum(
            ts['end'] - ts['start'] for ts in timestamps
        )
        
        total_samples = len(audio)
        if total_samples == 0:
            return 0.0
        
        return float(total_speech_samples / total_samples)
