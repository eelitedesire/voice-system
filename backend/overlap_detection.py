import numpy as np
from typing import List, Optional, Tuple
from dataclasses import dataclass

@dataclass
class OverlapEvent:
    start_time: float
    end_time: float
    speakers: List[str]
    confidence: float

class OverlapDetector:
    def __init__(self, window_size=0.5, energy_threshold=0.02):
        self.window_size = window_size
        self.energy_threshold = energy_threshold
        self.overlap_events: List[OverlapEvent] = []
        self.recent_speakers = []
        self.detection_window = []
        
    def detect_overlap(self, audio: np.ndarray, sample_rate: int = 16000) -> bool:
        if len(audio) < sample_rate * 0.1:
            return False
            
        num_windows = 4
        window_length = len(audio) // num_windows
        
        energies = []
        for i in range(num_windows):
            window = audio[i * window_length:(i + 1) * window_length]
            energy = np.sqrt(np.mean(window ** 2))
            energies.append(energy)
            
        high_energy_windows = sum(1 for e in energies if e > self.energy_threshold)
        
        spectral_variance = self._compute_spectral_variance(audio)
        
        is_overlap = (high_energy_windows >= 3 and spectral_variance > 0.5)
        
        return is_overlap
        
    def _compute_spectral_variance(self, audio: np.ndarray) -> float:
        if len(audio) < 256:
            return 0.0
            
        try:
            fft = np.fft.rfft(audio)
            magnitudes = np.abs(fft)
            
            if len(magnitudes) < 2:
                return 0.0
                
            variance = np.var(magnitudes)
            normalized_variance = variance / (np.mean(magnitudes) + 1e-8)
            
            return float(normalized_variance)
        except:
            return 0.0
            
    def add_speaker_event(self, speaker: str, timestamp: float):
        self.detection_window.append((speaker, timestamp))
        
        cutoff_time = timestamp - self.window_size
        self.detection_window = [(s, t) for s, t in self.detection_window if t > cutoff_time]
        
        unique_speakers = set(s for s, _ in self.detection_window)
        
        if len(unique_speakers) > 1:
            speakers_in_window = list(unique_speakers)
            return True, speakers_in_window
            
        return False, []
        
    def register_overlap(self, start_time: float, end_time: float, 
                        speakers: List[str], confidence: float = 0.8):
        event = OverlapEvent(
            start_time=start_time,
            end_time=end_time,
            speakers=speakers,
            confidence=confidence
        )
        self.overlap_events.append(event)
        
    def get_recent_overlaps(self, window_seconds: float = 5.0) -> List[OverlapEvent]:
        if not self.overlap_events:
            return []
            
        latest_time = self.overlap_events[-1].end_time
        cutoff_time = latest_time - window_seconds
        
        return [e for e in self.overlap_events if e.end_time > cutoff_time]
