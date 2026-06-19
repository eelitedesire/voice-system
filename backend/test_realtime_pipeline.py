import pytest
import numpy as np
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + '/..')

from streaming_transcription import StreamingTranscriber
from speaker_diarization import SpeakerDiarizer
from overlap_detection import OverlapDetector
from realtime_pipeline import RealtimeSpeechPipeline

class TestStreamingTranscription:
    def test_audio_buffer(self):
        transcriber = StreamingTranscriber(sample_rate=16000, chunk_duration=0.5)
        audio = np.random.randn(8000).astype(np.float32)
        transcriber.add_audio(audio)
        assert len(transcriber.audio_buffer) == 8000
        
    def test_pending_audio_extraction(self):
        transcriber = StreamingTranscriber(sample_rate=16000, chunk_duration=0.5)
        audio = np.random.randn(8000).astype(np.float32)
        transcriber.add_audio(audio)
        pending = transcriber.get_pending_audio()
        assert pending is not None
        assert len(pending) == 8000
        
    def test_english_filtering(self):
        transcriber = StreamingTranscriber()
        assert transcriber._is_english("Hello world")
        assert transcriber._is_english("Test 123 okay")
        assert not transcriber._is_english("你好世界")

class TestSpeakerDiarization:
    def test_new_segment_creation(self):
        diarizer = SpeakerDiarizer(pause_threshold=0.7)
        assert diarizer.should_create_new_segment("Speaker1", 0.0)
        assert not diarizer.should_create_new_segment("Speaker1", 0.5)
        
    def test_speaker_change_detection(self):
        diarizer = SpeakerDiarizer()
        diarizer.current_speaker = "Speaker1"
        diarizer.last_speech_time = 0.0
        assert diarizer.should_create_new_segment("Speaker2", 0.5)
        
    def test_pause_detection(self):
        diarizer = SpeakerDiarizer(pause_threshold=0.7)
        diarizer.current_speaker = "Speaker1"
        diarizer.last_speech_time = 0.0
        assert diarizer.should_create_new_segment("Speaker1", 1.0)

class TestOverlapDetection:
    def test_overlap_detection_low_energy(self):
        detector = OverlapDetector()
        audio = np.random.randn(8000).astype(np.float32) * 0.001
        is_overlap = detector.detect_overlap(audio)
        assert not is_overlap
        
    def test_speaker_event_tracking(self):
        detector = OverlapDetector(window_size=0.5)
        detector.add_speaker_event("Speaker1", 0.0)
        detector.add_speaker_event("Speaker2", 0.2)
        is_overlap, speakers = detector.add_speaker_event("Speaker1", 0.3)
        assert is_overlap
        assert len(speakers) == 2
        
    def test_spectral_variance(self):
        detector = OverlapDetector()
        audio = np.random.randn(1024).astype(np.float32)
        variance = detector._compute_spectral_variance(audio)
        assert variance >= 0.0

class TestRealtimePipeline:
    def test_vad_filtering(self):
        pipeline = RealtimeSpeechPipeline({}, identification_threshold=0.5)
        silence = np.zeros(8000, dtype=np.float32)
        has_speech = pipeline._check_vad(silence, 16000)
        assert not has_speech
        
    def test_speaker_consistency(self):
        pipeline = RealtimeSpeechPipeline({}, identification_threshold=0.5)
        pipeline.speaker_consistency_buffer = [
            ("Speaker1", 0.8),
            ("Speaker1", 0.9),
            ("Speaker2", 0.6)
        ]
        consistent = pipeline._get_consistent_speaker()
        assert consistent == "Speaker1"
        
    def test_audio_accumulation(self):
        pipeline = RealtimeSpeechPipeline({}, identification_threshold=0.5)
        chunk = np.random.randn(4096).astype(np.float32)
        pipeline.audio_accumulator.append(chunk)
        pipeline.accumulated_duration = 4096 / 16000
        assert pipeline.accumulated_duration > 0.25

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
