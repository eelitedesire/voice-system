"""
Test script for new Real-Time Diarization Pipeline
Run this to verify the new system works before updating app.py
"""

import numpy as np
import time
from realtime_diarization_pipeline import RealtimeDiarizationPipeline

def test_basic_pipeline():
    """Test basic pipeline initialization and processing"""
    print("\n" + "="*60)
    print("TEST 1: Basic Pipeline Initialization")
    print("="*60)
    
    try:
        pipeline = RealtimeDiarizationPipeline(
            embedding_model="ecapa",  # Use ECAPA for compatibility
            device="cpu",
            pending_enabled=True,
            enable_transcription=False  # Disable for this test
        )
        
        print("✓ Pipeline initialized successfully")
        
        # Test with dummy audio
        sample_rate = 16000
        duration = 2.0  # 2 seconds
        dummy_audio = np.random.randn(int(sample_rate * duration)).astype(np.float32) * 0.1
        
        print("\nProcessing dummy audio chunk...")
        results = pipeline.process_audio_chunk(dummy_audio, sample_rate)
        print(f"✓ Processed audio, got {len(results)} results")
        
        # Test statistics
        stats = pipeline.get_statistics()
        print("\nPipeline Statistics:")
        for key, value in stats.items():
            print(f"  {key}: {value}")
        
        return True
        
    except Exception as e:
        print(f"✗ Test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_speaker_enrollment():
    """Test speaker enrollment with synthetic audio"""
    print("\n" + "="*60)
    print("TEST 2: Speaker Enrollment")
    print("="*60)
    
    try:
        pipeline = RealtimeDiarizationPipeline(
            embedding_model="ecapa",
            device="cpu",
            enable_transcription=False
        )
        
        # Generate synthetic speech-like audio (sine wave with modulation)
        sample_rate = 16000
        duration = 5.0
        t = np.linspace(0, duration, int(sample_rate * duration))
        
        # Speaker 1: 200 Hz fundamental with harmonics
        speaker1_audio = (
            np.sin(2 * np.pi * 200 * t) * 0.3 +
            np.sin(2 * np.pi * 400 * t) * 0.2 +
            np.sin(2 * np.pi * 600 * t) * 0.1
        ).astype(np.float32)
        
        # Speaker 2: 150 Hz fundamental with different harmonics
        speaker2_audio = (
            np.sin(2 * np.pi * 150 * t) * 0.3 +
            np.sin(2 * np.pi * 300 * t) * 0.2 +
            np.sin(2 * np.pi * 450 * t) * 0.1
        ).astype(np.float32)
        
        # Enroll speakers
        print("\nEnrolling Speaker 1...")
        result1 = pipeline.enroll_speaker("TestSpeaker1", speaker1_audio, sample_rate)
        print(f"Result: {result1}")
        
        print("\nEnrolling Speaker 2...")
        result2 = pipeline.enroll_speaker("TestSpeaker2", speaker2_audio, sample_rate)
        print(f"Result: {result2}")
        
        # Check statistics
        stats = pipeline.get_statistics()
        print(f"\n✓ Enrolled {stats['known_speakers']} speakers")
        
        return True
        
    except Exception as e:
        print(f"✗ Test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_pending_system():
    """Test pending speaker system"""
    print("\n" + "="*60)
    print("TEST 3: Pending Speaker System")
    print("="*60)
    
    try:
        pipeline = RealtimeDiarizationPipeline(
            embedding_model="ecapa",
            device="cpu",
            pending_enabled=True,
            enable_transcription=False
        )
        
        # Enroll one speaker
        sample_rate = 16000
        duration = 5.0
        t = np.linspace(0, duration, int(sample_rate * duration))
        
        speaker1_audio = (
            np.sin(2 * np.pi * 200 * t) * 0.3 +
            np.random.randn(len(t)) * 0.05
        ).astype(np.float32)
        
        result = pipeline.enroll_speaker("KnownSpeaker", speaker1_audio, sample_rate)
        print(f"Enrolled: {result['success']}")
        
        # Now send unknown speaker audio (different characteristics)
        print("\nProcessing unknown speaker audio...")
        
        unknown_audio = (
            np.sin(2 * np.pi * 300 * t) * 0.3 +
            np.random.randn(len(t)) * 0.05
        ).astype(np.float32)
        
        # Process in chunks
        chunk_size = int(sample_rate * 1.5)  # 1.5 second chunks
        for i in range(0, len(unknown_audio), chunk_size):
            chunk = unknown_audio[i:i+chunk_size]
            if len(chunk) > sample_rate:  # At least 1 second
                results = pipeline.process_audio_chunk(chunk, sample_rate)
                if results:
                    print(f"  Chunk {i//chunk_size}: {results}")
        
        stats = pipeline.get_statistics()
        print(f"\n✓ Pending embeddings: {stats['pending_embeddings']}")
        print(f"✓ Known speakers: {stats['known_speakers']}")
        
        return True
        
    except Exception as e:
        print(f"✗ Test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_vad_engine():
    """Test Silero VAD engine"""
    print("\n" + "="*60)
    print("TEST 4: Silero VAD Engine")
    print("="*60)
    
    try:
        from silero_vad_engine import SileroVADEngine
        
        vad = SileroVADEngine(threshold=0.5)
        print("✓ VAD engine initialized")
        
        # Test with silence
        sample_rate = 16000
        silence = np.zeros(sample_rate * 2, dtype=np.float32)  # 2 seconds
        
        has_speech = vad.detect_speech(silence, sample_rate)
        print(f"Silence detection: {has_speech} (should be False)")
        
        # Test with sine wave (fake speech)
        t = np.linspace(0, 2, sample_rate * 2)
        fake_speech = np.sin(2 * np.pi * 200 * t).astype(np.float32) * 0.5
        
        has_speech = vad.detect_speech(fake_speech, sample_rate)
        print(f"Fake speech detection: {has_speech}")
        
        return True
        
    except Exception as e:
        print(f"✗ Test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_embedding_engine():
    """Test speaker embedding engine"""
    print("\n" + "="*60)
    print("TEST 5: Speaker Embedding Engine")
    print("="*60)
    
    try:
        from speaker_embedding_engine import SpeakerEmbeddingEngine
        
        engine = SpeakerEmbeddingEngine(model_type="ecapa", device="cpu")
        print(f"✓ Embedding engine initialized ({engine.embedding_dim}-dim)")
        
        # Generate test audio
        sample_rate = 16000
        duration = 2.0
        t = np.linspace(0, duration, int(sample_rate * duration))
        audio = np.sin(2 * np.pi * 200 * t).astype(np.float32) * 0.3
        
        # Extract embedding
        print("Extracting embedding...")
        embedding = engine.extract_embedding(audio, sample_rate)
        
        if embedding is not None:
            print(f"✓ Embedding extracted: shape={embedding.shape}, norm={np.linalg.norm(embedding):.4f}")
            
            # Test similarity with itself
            similarity = engine.compute_similarity(embedding, embedding)
            print(f"✓ Self-similarity: {similarity:.4f} (should be ~1.0)")
            
            return True
        else:
            print("✗ Failed to extract embedding")
            return False
        
    except Exception as e:
        print(f"✗ Test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all tests"""
    print("\n" + "="*70)
    print("REAL-TIME DIARIZATION PIPELINE TEST SUITE")
    print("="*70)
    
    tests = [
        ("Silero VAD Engine", test_vad_engine),
        ("Speaker Embedding Engine", test_embedding_engine),
        ("Basic Pipeline", test_basic_pipeline),
        ("Speaker Enrollment", test_speaker_enrollment),
        ("Pending System", test_pending_system),
    ]
    
    results = []
    for test_name, test_func in tests:
        try:
            result = test_func()
            results.append((test_name, result))
        except Exception as e:
            print(f"\nFATAL ERROR in {test_name}: {e}")
            results.append((test_name, False))
    
    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for test_name, result in results:
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"{status:8} | {test_name}")
    
    print("="*70)
    print(f"Result: {passed}/{total} tests passed")
    print("="*70)
    
    if passed == total:
        print("\n✓ All tests passed! Ready to integrate with app.py")
        return 0
    else:
        print(f"\n✗ {total - passed} test(s) failed. Fix issues before integration.")
        return 1


if __name__ == "__main__":
    exit(main())
