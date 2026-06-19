"""
Pending Speaker System
CRITICAL FEATURE: Don't immediately assign unknown voices to speakers
Collect multiple embeddings, analyze consistency, then promote to known speaker
"""

import numpy as np
from typing import List, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime
import time

@dataclass
class PendingEmbedding:
    """A single embedding waiting in the pending queue"""
    embedding: np.ndarray
    timestamp: float
    confidence: float = 0.0
    
    def __post_init__(self):
        # Ensure embedding is normalized
        norm = np.linalg.norm(self.embedding)
        if norm > 0:
            self.embedding = self.embedding / norm


class PendingSpeakerSystem:
    """
    Manages the pending speaker queue
    
    When a voice doesn't match any known speaker:
    1. Add to pending queue
    2. Collect multiple embeddings
    3. Analyze consistency (clustering)
    4. Promote to known speaker when confident
    """
    
    def __init__(
        self,
        min_embeddings_for_promotion: int = 15,
        pending_similarity_threshold: float = 0.3,
        cluster_distance_threshold: float = 0.6,
        max_pending_embeddings: int = 100,
        enabled: bool = True
    ):
        """
        Initialize pending speaker system
        
        Args:
            min_embeddings_for_promotion: Minimum embeddings before considering promotion
            pending_similarity_threshold: Similarity threshold to enter pending queue
            cluster_distance_threshold: Distance threshold for clustering
            max_pending_embeddings: Maximum pending embeddings before auto-promotion
            enabled: If False, immediately creates new speakers (bypass pending)
        """
        self.min_embeddings_for_promotion = min_embeddings_for_promotion
        self.pending_similarity_threshold = pending_similarity_threshold
        self.cluster_distance_threshold = cluster_distance_threshold
        self.max_pending_embeddings = max_pending_embeddings
        self.enabled = enabled
        
        self.pending_embeddings: List[PendingEmbedding] = []
        self.pending_timestamps: List[float] = []
    
    def add_to_pending(
        self,
        embedding: np.ndarray,
        timestamp: Optional[float] = None,
        confidence: float = 0.0
    ):
        """Add an embedding to the pending queue"""
        if not self.enabled:
            return
        
        if timestamp is None:
            timestamp = time.time()
        
        pending = PendingEmbedding(
            embedding=embedding.copy(),
            timestamp=timestamp,
            confidence=confidence
        )
        
        self.pending_embeddings.append(pending)
        self.pending_timestamps.append(timestamp)
    
    def get_pending_count(self) -> int:
        """Get number of embeddings in pending queue"""
        return len(self.pending_embeddings)
    
    def should_check_promotion(self) -> bool:
        """Check if we should attempt to promote pending speaker"""
        if not self.enabled:
            return False
        
        return len(self.pending_embeddings) >= self.min_embeddings_for_promotion
    
    def analyze_pending_cluster(self) -> Optional[Tuple[List[int], float]]:
        """
        Analyze pending embeddings to find cohesive cluster
        
        Returns:
            (cluster_indices, confidence) if found, None otherwise
        """
        if not self.should_check_promotion():
            return None
        
        try:
            from sklearn.cluster import AgglomerativeClustering
            
            # Extract embeddings as array
            embeddings = np.array([
                p.embedding for p in self.pending_embeddings
            ])
            
            # Agglomerative clustering with cosine metric
            clustering = AgglomerativeClustering(
                n_clusters=None,
                distance_threshold=self.cluster_distance_threshold,
                metric='cosine',
                linkage='average'
            )
            
            labels = clustering.fit_predict(embeddings)
            
            # Find largest cluster
            unique_labels, counts = np.unique(labels, return_counts=True)
            
            if len(unique_labels) == 0:
                return None
            
            # Get the cluster with most embeddings
            largest_cluster_label = unique_labels[np.argmax(counts)]
            largest_cluster_size = counts[np.argmax(counts)]
            
            # Check if largest cluster is big enough
            if largest_cluster_size < self.min_embeddings_for_promotion:
                return None
            
            # Get indices of embeddings in largest cluster
            cluster_indices = np.where(labels == largest_cluster_label)[0].tolist()
            
            # Compute confidence based on cluster cohesion
            cluster_embeddings = embeddings[cluster_indices]
            
            # Compute pairwise similarities within cluster
            similarities = []
            for i in range(len(cluster_embeddings)):
                for j in range(i + 1, len(cluster_embeddings)):
                    sim = 1.0 - np.dot(
                        cluster_embeddings[i],
                        cluster_embeddings[j]
                    )
                    similarities.append(sim)
            
            # Average similarity as confidence
            confidence = float(np.mean(similarities)) if similarities else 0.0
            
            return cluster_indices, confidence
            
        except Exception as e:
            print(f"Error analyzing pending cluster: {e}")
            return None
    
    def promote_to_speaker(
        self,
        cluster_indices: List[int]
    ) -> Tuple[List[np.ndarray], float, float]:
        """
        Promote a cluster of pending embeddings to a new speaker
        
        Returns:
            (embeddings_list, start_timestamp, end_timestamp)
        """
        embeddings = []
        timestamps = []
        
        for idx in sorted(cluster_indices):
            if 0 <= idx < len(self.pending_embeddings):
                embeddings.append(self.pending_embeddings[idx].embedding)
                timestamps.append(self.pending_timestamps[idx])
        
        start_time = min(timestamps) if timestamps else time.time()
        end_time = max(timestamps) if timestamps else time.time()
        
        # Clear pending queue after promotion
        self.clear_pending()
        
        return embeddings, start_time, end_time
    
    def clear_pending(self):
        """Clear all pending embeddings"""
        self.pending_embeddings.clear()
        self.pending_timestamps.clear()
    
    def get_median_pending_embedding(self) -> Optional[np.ndarray]:
        """Get median embedding of all pending embeddings"""
        if not self.pending_embeddings:
            return None
        
        embeddings = np.array([p.embedding for p in self.pending_embeddings])
        median_emb = np.median(embeddings, axis=0)
        
        # Normalize
        norm = np.linalg.norm(median_emb)
        if norm > 0:
            median_emb = median_emb / norm
        
        return median_emb
    
    def force_promotion(self) -> bool:
        """
        Force promotion if pending queue is too large
        Returns True if promotion occurred
        """
        if len(self.pending_embeddings) >= self.max_pending_embeddings:
            # Force clustering with current embeddings
            result = self.analyze_pending_cluster()
            if result is not None:
                return True
        
        return False
    
    def set_enabled(self, enabled: bool):
        """Enable or disable pending system"""
        self.enabled = enabled
        if not enabled:
            self.clear_pending()
    
    def is_enabled(self) -> bool:
        """Check if pending system is enabled"""
        return self.enabled
