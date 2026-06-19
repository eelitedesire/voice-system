"""
Speaker Embedding Engine
Supports both WeSpeaker ResNet34-LM (preferred) and SpeechBrain ECAPA-TDNN (fallback)
"""

import numpy as np
import torch
from typing import Optional, Literal
import os

class SpeakerEmbeddingEngine:
    def __init__(
        self,
        model_type: Literal["wespeaker", "ecapa"] = "ecapa",
        device: str = "cpu"
    ):
        self.model_type = model_type
        self.device = device
        self.model = None
        self.inference = None
        self._load_model()
    
    def _load_model(self):
        """Load the specified embedding model"""
        if self.model_type == "wespeaker":
            self._load_wespeaker()
        else:
            self._load_ecapa()
    
    def _load_wespeaker(self):
        """Load WeSpeaker ResNet34-LM via pyannote.audio (256-dim, more accurate)"""
        try:
            print("Loading WeSpeaker ResNet34-LM model...")
            from pyannote.audio import Model, Inference
            
            self.model = Model.from_pretrained(
                "pyannote/wespeaker-voxceleb-resnet34-LM",
                use_auth_token=False
            )
            self.model = self.model.to(torch.device(self.device))
            self.inference = Inference(self.model, window="whole")
            print("✓ WeSpeaker model loaded successfully (256-dim embeddings)")
        except Exception as e:
            print(f"Failed to load WeSpeaker: {e}")
            print("Falling back to ECAPA-TDNN...")
            self.model_type = "ecapa"
            self._load_ecapa()
    
    def _load_ecapa(self):
        """Load SpeechBrain ECAPA-TDNN (192-dim, fallback)"""
        try:
            print("Loading SpeechBrain ECAPA-TDNN model...")
            from speechbrain.pretrained import EncoderClassifier
            
            self.model = EncoderClassifier.from_hparams(
                source="speechbrain/spkrec-ecapa-voxceleb",
                savedir="pretrained_models/spkrec-ecapa-voxceleb"
            )
            print("✓ ECAPA-TDNN model loaded successfully (192-dim embeddings)")
        except Exception as e:
            print(f"Failed to load ECAPA-TDNN: {e}")
            raise RuntimeError("Could not load any speaker embedding model")
    
    def extract_embedding(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
        min_duration: float = 0.5
    ) -> Optional[np.ndarray]:
        """
        Extract speaker embedding from audio
        
        Args:
            audio: Audio samples as float32 numpy array [-1, 1]
            sample_rate: Audio sample rate (must be 16000)
            min_duration: Minimum audio duration in seconds
            
        Returns:
            Normalized embedding vector or None if audio too short
        """
        if sample_rate != 16000:
            raise ValueError("Sample rate must be 16000 Hz")
        
        duration = len(audio) / sample_rate
        if duration < min_duration:
            return None
        
        # Clip audio to safe range
        audio = np.clip(audio, -1.0, 1.0)
        
        if self.model_type == "wespeaker":
            return self._extract_wespeaker(audio, sample_rate)
        else:
            return self._extract_ecapa(audio)
    
    def _extract_wespeaker(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        """Extract embedding using WeSpeaker"""
        waveform = torch.tensor(audio, dtype=torch.float32)
        if waveform.dim() == 1:
            waveform = waveform.unsqueeze(0)
        
        audio_dict = {"waveform": waveform, "sample_rate": sample_rate}
        
        with torch.no_grad():
            embedding = self.inference(audio_dict)
        
        if isinstance(embedding, torch.Tensor):
            embedding = embedding.cpu().numpy()
        else:
            embedding = np.array(embedding)
        
        # Flatten and normalize
        embedding = embedding.flatten()
        norm = np.linalg.norm(embedding)
        if norm > 0:
            embedding = embedding / norm
        
        return embedding
    
    def _extract_ecapa(self, audio: np.ndarray) -> np.ndarray:
        """Extract embedding using ECAPA-TDNN"""
        audio_tensor = torch.FloatTensor(audio).unsqueeze(0)
        audio_tensor = torch.clamp(audio_tensor, -1.0, 1.0)
        
        with torch.no_grad():
            embedding = self.model.encode_batch(audio_tensor)
        
        embedding_np = embedding.squeeze().cpu().numpy()
        
        # Normalize to unit length
        norm = np.linalg.norm(embedding_np)
        if norm > 0:
            embedding_np = embedding_np / norm
        
        return embedding_np
    
    def compute_similarity(self, emb1: np.ndarray, emb2: np.ndarray) -> float:
        """
        Compute cosine similarity between two embeddings
        
        Returns:
            Similarity score [0, 1] where 1 is identical
        """
        from scipy.spatial.distance import cosine
        
        # Ensure embeddings are normalized
        emb1_norm = emb1 / (np.linalg.norm(emb1) + 1e-12)
        emb2_norm = emb2 / (np.linalg.norm(emb2) + 1e-12)
        
        similarity = 1.0 - cosine(emb1_norm, emb2_norm)
        return float(np.clip(similarity, 0.0, 1.0))
    
    @property
    def embedding_dim(self) -> int:
        """Get the dimensionality of embeddings"""
        return 256 if self.model_type == "wespeaker" else 192
