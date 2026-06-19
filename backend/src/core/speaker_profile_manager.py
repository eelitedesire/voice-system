"""
Speaker Profile Manager
Manages multiple embeddings per speaker for improved accuracy
Uses median embeddings as representative vectors
"""

import numpy as np
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime
import json

@dataclass
class SpeakerProfile:
    """Represents a known speaker with multiple embeddings"""
    speaker_id: str
    speaker_name: str
    embeddings: List[np.ndarray] = field(default_factory=list)
    confidence_scores: List[float] = field(default_factory=list)
    timestamps: List[float] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    last_updated: str = field(default_factory=lambda: datetime.now().isoformat())
    
    def add_embedding(
        self,
        embedding: np.ndarray,
        confidence: float = 1.0,
        timestamp: Optional[float] = None
    ):
        """Add a new embedding to this speaker's profile"""
        self.embeddings.append(embedding.copy())
        self.confidence_scores.append(confidence)
        self.timestamps.append(timestamp or datetime.now().timestamp())
        self.last_updated = datetime.now().isoformat()
    
    def get_median_embedding(self) -> Optional[np.ndarray]:
        """
        Get the median embedding as the representative vector
        More robust than mean against outliers
        """
        if not self.embeddings:
            return None
        
        if len(self.embeddings) == 1:
            return self.embeddings[0]
        
        # Stack embeddings and compute median along axis 0
        stacked = np.array(self.embeddings)
        median_emb = np.median(stacked, axis=0)
        
        # Re-normalize to unit length
        norm = np.linalg.norm(median_emb)
        if norm > 0:
            median_emb = median_emb / norm
        
        return median_emb
    
    def get_mean_embedding(self) -> Optional[np.ndarray]:
        """Get the mean embedding (alternative to median)"""
        if not self.embeddings:
            return None
        
        if len(self.embeddings) == 1:
            return self.embeddings[0]
        
        mean_emb = np.mean(self.embeddings, axis=0)
        
        # Normalize
        norm = np.linalg.norm(mean_emb)
        if norm > 0:
            mean_emb = mean_emb / norm
        
        return mean_emb
    
    def get_embedding_count(self) -> int:
        """Get number of embeddings stored"""
        return len(self.embeddings)
    
    def get_average_confidence(self) -> float:
        """Get average confidence score"""
        if not self.confidence_scores:
            return 0.0
        return float(np.mean(self.confidence_scores))
    
    def prune_embeddings(self, max_embeddings: int = 50):
        """
        Keep only the most recent embeddings
        Prevents unlimited memory growth
        """
        if len(self.embeddings) <= max_embeddings:
            return
        
        # Keep most recent
        self.embeddings = self.embeddings[-max_embeddings:]
        self.confidence_scores = self.confidence_scores[-max_embeddings:]
        self.timestamps = self.timestamps[-max_embeddings:]


class SpeakerProfileManager:
    """Manages all speaker profiles in the system"""
    
    def __init__(
        self,
        max_speakers: int = 10,
        max_embeddings_per_speaker: int = 50
    ):
        self.max_speakers = max_speakers
        self.max_embeddings_per_speaker = max_embeddings_per_speaker
        self.profiles: Dict[str, SpeakerProfile] = {}
    
    def create_speaker(
        self,
        speaker_name: str,
        initial_embedding: Optional[np.ndarray] = None
    ) -> str:
        """
        Create a new speaker profile
        
        Returns:
            speaker_id
        """
        if len(self.profiles) >= self.max_speakers:
            raise ValueError(f"Maximum {self.max_speakers} speakers reached")
        
        if speaker_name in self.profiles:
            raise ValueError(f"Speaker '{speaker_name}' already exists")
        
        speaker_id = speaker_name  # Use name as ID for simplicity
        profile = SpeakerProfile(
            speaker_id=speaker_id,
            speaker_name=speaker_name
        )
        
        if initial_embedding is not None:
            profile.add_embedding(initial_embedding)
        
        self.profiles[speaker_id] = profile
        return speaker_id
    
    def add_embedding_to_speaker(
        self,
        speaker_id: str,
        embedding: np.ndarray,
        confidence: float = 1.0,
        timestamp: Optional[float] = None
    ) -> bool:
        """
        Add an embedding to an existing speaker
        
        Returns:
            True if successful, False if speaker not found
        """
        if speaker_id not in self.profiles:
            return False
        
        self.profiles[speaker_id].add_embedding(
            embedding, confidence, timestamp
        )
        
        # Prune old embeddings
        self.profiles[speaker_id].prune_embeddings(
            self.max_embeddings_per_speaker
        )
        
        return True
    
    def get_speaker_profile(self, speaker_id: str) -> Optional[SpeakerProfile]:
        """Get a speaker profile by ID"""
        return self.profiles.get(speaker_id)
    
    def get_all_speaker_ids(self) -> List[str]:
        """Get list of all speaker IDs"""
        return list(self.profiles.keys())
    
    def get_all_representative_embeddings(
        self,
        use_median: bool = True
    ) -> Dict[str, np.ndarray]:
        """
        Get representative embedding for each speaker
        
        Args:
            use_median: If True, use median; otherwise use mean
            
        Returns:
            Dict mapping speaker_id to representative embedding
        """
        result = {}
        
        for speaker_id, profile in self.profiles.items():
            if use_median:
                emb = profile.get_median_embedding()
            else:
                emb = profile.get_mean_embedding()
            
            if emb is not None:
                result[speaker_id] = emb
        
        return result
    
    def remove_speaker(self, speaker_id: str) -> bool:
        """
        Remove a speaker profile
        
        Returns:
            True if removed, False if not found
        """
        if speaker_id in self.profiles:
            del self.profiles[speaker_id]
            return True
        return False
    
    def clear_all(self):
        """Remove all speaker profiles"""
        self.profiles.clear()
    
    def get_speaker_count(self) -> int:
        """Get number of registered speakers"""
        return len(self.profiles)
    
    def export_to_dict(self) -> Dict:
        """
        Export all profiles to a serializable dict
        Uses median embeddings for storage efficiency
        """
        export_data = {}
        
        for speaker_id, profile in self.profiles.items():
            median_emb = profile.get_median_embedding()
            
            if median_emb is not None:
                export_data[speaker_id] = {
                    "speaker_name": profile.speaker_name,
                    "embedding": median_emb.tolist(),
                    "embedding_count": profile.get_embedding_count(),
                    "average_confidence": profile.get_average_confidence(),
                    "created_at": profile.created_at,
                    "last_updated": profile.last_updated
                }
        
        return export_data
    
    def import_from_dict(self, data: Dict):
        """
        Import profiles from dict (e.g., from legacy database)
        
        Args:
            data: Dict mapping speaker_name to embedding list
        """
        self.clear_all()
        
        for speaker_name, embedding_data in data.items():
            # Handle both old format (just embedding list) and new format (dict)
            if isinstance(embedding_data, list):
                # Old format: just the embedding
                embedding = np.array(embedding_data, dtype=np.float32)
                self.create_speaker(speaker_name, embedding)
            elif isinstance(embedding_data, dict):
                # New format: full profile data
                embedding = np.array(
                    embedding_data.get("embedding", []),
                    dtype=np.float32
                )
                if embedding.size > 0:
                    self.create_speaker(speaker_name, embedding)
    
    def save_to_file(self, filepath: str):
        """Save profiles to JSON file"""
        data = self.export_to_dict()
        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)
    
    def load_from_file(self, filepath: str):
        """Load profiles from JSON file"""
        with open(filepath, 'r') as f:
            data = json.load(f)
        self.import_from_dict(data)
