import numpy as np
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
from collections import deque

@dataclass
class SpeakerSegment:
    speaker_id: str
    speaker_name: str
    confidence: float
    text: str
    start_time: float
    end_time: float
    timestamp: str
    is_partial: bool = False
    
class SpeakerDiarizer:
    def __init__(self, pause_threshold=0.7, min_segment_duration=0.3):
        self.pause_threshold = pause_threshold
        self.min_segment_duration = min_segment_duration
        self.current_speaker = None
        self.current_segment_start = None
        self.last_speech_time = None
        self.segments: List[SpeakerSegment] = []
        self.silence_start = None
        
    def should_create_new_segment(self, speaker: str, current_time: float) -> bool:
        if self.current_speaker is None:
            return True
            
        if speaker != self.current_speaker:
            return True
            
        if self.last_speech_time and (current_time - self.last_speech_time) > self.pause_threshold:
            return True
            
        return False
        
    def add_speech_event(self, speaker: str, confidence: float, text: str, 
                         timestamp: float, is_partial: bool = False) -> Optional[SpeakerSegment]:
        current_time = timestamp
        
        if self.should_create_new_segment(speaker, current_time):
            segment = None
            
            if self.current_speaker and self.current_segment_start:
                segment = self._finalize_segment()
                
            self.current_speaker = speaker
            self.current_segment_start = current_time
            
            return segment
            
        self.last_speech_time = current_time
        return None
        
    def _finalize_segment(self) -> Optional[SpeakerSegment]:
        if not self.current_speaker or not self.current_segment_start:
            return None
            
        duration = self.last_speech_time - self.current_segment_start if self.last_speech_time else 0
        
        if duration < self.min_segment_duration:
            return None
            
        segment = SpeakerSegment(
            speaker_id=self.current_speaker,
            speaker_name=self.current_speaker,
            confidence=0.0,
            text="",
            start_time=self.current_segment_start,
            end_time=self.last_speech_time or self.current_segment_start,
            timestamp=datetime.fromtimestamp(self.current_segment_start).strftime("%H:%M:%S")
        )
        
        self.segments.append(segment)
        return segment
        
    def mark_silence(self, timestamp: float):
        if self.silence_start is None:
            self.silence_start = timestamp
            
    def mark_speech(self, timestamp: float):
        self.silence_start = None
        self.last_speech_time = timestamp
        
    def get_active_segment(self) -> Optional[Dict]:
        if not self.current_speaker:
            return None
            
        return {
            "speaker": self.current_speaker,
            "start_time": self.current_segment_start,
            "duration": (self.last_speech_time - self.current_segment_start) if self.last_speech_time else 0
        }
