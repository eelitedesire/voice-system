"""
Speaker Clustering
Automatic speaker detection and clustering using Agglomerative Clustering
Handles manual reclustering and speaker merging
"""

import numpy as np
from typing import List, Dict, Tuple, Optional
from sklearn.cluster import AgglomerativeClustering
from scipy.spatial.distance import cosine

class SpeakerClustering:
    """
    Performs clustering on speaker embeddings
    Used for:
    1. Detecting new speakers from pending queue
    2. Manual reclustering of all embeddings
    3. Merging similar speakers
    """
    
    def __init__(
        self,
        distance_threshold: float = 0.6,
        min_cluster_size: int = 3
    ):
        """
        Initialize clustering system
        
        Args:
            distance_threshold: Cosine distance threshold for clustering
            min_cluster_size: Minimum embeddings to form a valid cluster
        """
        self.distance_threshold = distance_threshold
        self.min_cluster_size = min_cluster_size
    
    def cluster_embeddings(
        self,
        embeddings: List[np.ndarray],
        n_clusters: Optional[int] = None
    ) -> Tuple[np.ndarray, Dict[int, List[int]]]:
        """
        Cluster a list of embeddings
        
        Args:
            embeddings: List of embedding vectors
            n_clusters: Fixed number of clusters, or None for automatic
            
        Returns:
            (labels, cluster_map) where:
                labels: Array of cluster labels for each embedding
                cluster_map: Dict mapping cluster_id -> list of embedding indices
        """
        if len(embeddings) < 2:
            return np.array([0] * len(embeddings)), {0: list(range(len(embeddings)))}
        
        embeddings_array = np.array(embeddings)
        
        # Configure clustering
        if n_clusters is not None:
            # Fixed number of clusters
            clustering = AgglomerativeClustering(
                n_clusters=min(n_clusters, len(embeddings)),
                metric='euclidean',  # Use euclidean for fixed n_clusters
                linkage='ward'
            )
        else:
            # Automatic clustering with distance threshold
            clustering = AgglomerativeClustering(
                n_clusters=None,
                distance_threshold=self.distance_threshold,
                metric='cosine',
                linkage='average'
            )
        
        labels = clustering.fit_predict(embeddings_array)
        
        # Build cluster map
        cluster_map = {}
        for idx, label in enumerate(labels):
            if label not in cluster_map:
                cluster_map[label] = []
            cluster_map[label].append(idx)
        
        return labels, cluster_map
    
    def find_largest_cluster(
        self,
        embeddings: List[np.ndarray]
    ) -> Tuple[List[int], int]:
        """
        Find the largest cohesive cluster in embeddings
        
        Returns:
            (cluster_indices, cluster_size)
        """
        if len(embeddings) < self.min_cluster_size:
            return [], 0
        
        labels, cluster_map = self.cluster_embeddings(embeddings, n_clusters=None)
        
        # Find cluster with most members
        largest_cluster_id = max(cluster_map.keys(), key=lambda k: len(cluster_map[k]))
        largest_cluster_indices = cluster_map[largest_cluster_id]
        largest_cluster_size = len(largest_cluster_indices)
        
        # Check if it meets minimum size
        if largest_cluster_size < self.min_cluster_size:
            return [], 0
        
        return largest_cluster_indices, largest_cluster_size
    
    def compute_cluster_cohesion(
        self,
        embeddings: List[np.ndarray]
    ) -> float:
        """
        Compute how cohesive a cluster is (average pairwise similarity)
        
        Returns:
            Cohesion score [0, 1] where 1 is perfect cohesion
        """
        if len(embeddings) < 2:
            return 1.0
        
        embeddings_array = np.array(embeddings)
        
        # Compute pairwise similarities
        similarities = []
        for i in range(len(embeddings_array)):
            for j in range(i + 1, len(embeddings_array)):
                sim = 1.0 - cosine(embeddings_array[i], embeddings_array[j])
                similarities.append(sim)
        
        return float(np.mean(similarities))
    
    def should_merge_speakers(
        self,
        speaker1_embeddings: List[np.ndarray],
        speaker2_embeddings: List[np.ndarray],
        similarity_threshold: float = 0.7
    ) -> bool:
        """
        Determine if two speakers should be merged
        
        Args:
            speaker1_embeddings: Embeddings from speaker 1
            speaker2_embeddings: Embeddings from speaker 2
            similarity_threshold: Threshold for merging
            
        Returns:
            True if speakers should be merged
        """
        if not speaker1_embeddings or not speaker2_embeddings:
            return False
        
        # Compute median embeddings for each speaker
        median1 = np.median(speaker1_embeddings, axis=0)
        median2 = np.median(speaker2_embeddings, axis=0)
        
        # Normalize
        median1 = median1 / np.linalg.norm(median1)
        median2 = median2 / np.linalg.norm(median2)
        
        # Compute similarity
        similarity = 1.0 - cosine(median1, median2)
        
        return similarity >= similarity_threshold
    
    def recluster_all_speakers(
        self,
        speaker_embeddings: Dict[str, List[np.ndarray]],
        target_num_speakers: int
    ) -> Dict[int, List[Tuple[str, int]]]:
        """
        Recluster all embeddings from all speakers into N clusters
        Used for manual reclustering
        
        Args:
            speaker_embeddings: Dict mapping speaker_id -> list of embeddings
            target_num_speakers: Target number of speakers/clusters
            
        Returns:
            Dict mapping new_cluster_id -> [(original_speaker_id, embedding_idx), ...]
        """
        # Flatten all embeddings with tracking info
        all_embeddings = []
        tracking = []  # (speaker_id, embedding_idx)
        
        for speaker_id, embeddings in speaker_embeddings.items():
            for emb_idx, emb in enumerate(embeddings):
                all_embeddings.append(emb)
                tracking.append((speaker_id, emb_idx))
        
        if not all_embeddings:
            return {}
        
        # Cluster with fixed number
        labels, _ = self.cluster_embeddings(
            all_embeddings,
            n_clusters=target_num_speakers
        )
        
        # Build new cluster assignments
        new_clusters = {}
        for idx, label in enumerate(labels):
            if label not in new_clusters:
                new_clusters[label] = []
            new_clusters[label].append(tracking[idx])
        
        return new_clusters
    
    def detect_outliers(
        self,
        embeddings: List[np.ndarray],
        outlier_threshold: float = 0.3
    ) -> List[int]:
        """
        Detect outlier embeddings that don't fit the main cluster
        
        Args:
            embeddings: List of embeddings
            outlier_threshold: Similarity threshold below which embedding is outlier
            
        Returns:
            List of indices of outlier embeddings
        """
        if len(embeddings) < 3:
            return []
        
        # Compute median embedding
        embeddings_array = np.array(embeddings)
        median_emb = np.median(embeddings_array, axis=0)
        median_emb = median_emb / np.linalg.norm(median_emb)
        
        # Find embeddings with low similarity to median
        outlier_indices = []
        for idx, emb in enumerate(embeddings_array):
            emb_norm = emb / np.linalg.norm(emb)
            similarity = 1.0 - cosine(emb_norm, median_emb)
            
            if similarity < outlier_threshold:
                outlier_indices.append(idx)
        
        return outlier_indices
