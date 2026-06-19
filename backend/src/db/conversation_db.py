"""
Conversation Database Interface

Handles all database operations:
- Creating/updating conversations
- Storing transcripts with speaker attribution
- Recording overlaps and events
- Computing speaker statistics
- Querying conversation history
"""

import sqlite3
import json
import uuid
import numpy as np
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from contextlib import contextmanager
import logging
import threading

from .models import (
    DatabaseModels, ConversationRecord, TranscriptSegment,
    OverlapRecord, EventRecord, SpeakerStatistics, Speaker
)

logger = logging.getLogger(__name__)


class ConversationDB:
    """
    Production-grade conversation database

    Features:
    - Thread-safe SQLite operations
    - Connection pooling
    - Automatic schema migration
    - Efficient queries with indexes
    - Atomic transactions
    """

    def __init__(self, db_path: str = "conversation_history.db"):
        """
        Initialize conversation database

        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = db_path
        self._local = threading.local()
        self._lock = threading.Lock()

        # Initialize database
        DatabaseModels.init_database(db_path)

        # Session tracking
        self.active_conversations: Dict[str, ConversationRecord] = {}
        self.speaker_stats: Dict[str, Dict[str, SpeakerStatistics]] = {}  # conv_id -> speaker_id -> stats

        logger.info(f"✓ ConversationDB initialized: {db_path}")

    @contextmanager
    def _get_connection(self):
        """
        Get thread-local database connection

        Usage:
            with db._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(...)
        """
        if not hasattr(self._local, 'connection') or self._local.connection is None:
            self._local.connection = sqlite3.connect(self.db_path, check_same_thread=False)
            self._local.connection.row_factory = sqlite3.Row

        try:
            yield self._local.connection
        except Exception as e:
            self._local.connection.rollback()
            logger.error(f"Database error: {e}")
            raise
        finally:
            self._local.connection.commit()

    def start_conversation(self, conversation_id: Optional[str] = None) -> str:
        """
        Start a new conversation session

        Args:
            conversation_id: Optional ID (auto-generated if not provided)

        Returns:
            Conversation ID
        """
        if conversation_id is None:
            conversation_id = f"conv_{uuid.uuid4().hex[:12]}"

        start_time = datetime.now().timestamp()

        # Create record
        record = ConversationRecord(conversation_id, start_time)
        self.active_conversations[conversation_id] = record
        self.speaker_stats[conversation_id] = {}

        # Store in database
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """INSERT INTO conversations (id, session_start, num_speakers, num_unknown_speakers, num_overlaps)
                   VALUES (?, ?, ?, ?, ?)""",
                (conversation_id, start_time, 0, 0, 0)
            )

        logger.info(f"Started conversation: {conversation_id}")
        return conversation_id

    def end_conversation(self, conversation_id: str):
        """
        End a conversation session

        Args:
            conversation_id: ID of conversation to end
        """
        if conversation_id not in self.active_conversations:
            logger.warning(f"Conversation not found: {conversation_id}")
            return

        end_time = datetime.now().timestamp()
        record = self.active_conversations[conversation_id]
        record.session_end = end_time

        # Update database
        with self._get_connection() as conn:
            cursor = conn.cursor()
            duration = end_time - record.session_start
            cursor.execute(
                """UPDATE conversations
                   SET session_end = ?, duration = ?, num_speakers = ?, num_unknown_speakers = ?, num_overlaps = ?
                   WHERE id = ?""",
                (end_time, duration, record.num_speakers, record.num_unknown_speakers,
                 record.num_overlaps, conversation_id)
            )

        logger.info(f"Ended conversation: {conversation_id} ({duration:.1f}s)")

        # Clean up memory
        if conversation_id in self.active_conversations:
            del self.active_conversations[conversation_id]
        if conversation_id in self.speaker_stats:
            del self.speaker_stats[conversation_id]

    def add_speaker(self, speaker_id: str, speaker_name: str, status: str = 'known') -> bool:
        """
        Add or update a speaker record

        Args:
            speaker_id: Unique speaker ID
            speaker_name: Display name
            status: 'known', 'unknown', or 'pending'

        Returns:
            True if successful
        """
        try:
            speaker = Speaker(speaker_id, speaker_name, status)

            with self._get_connection() as conn:
                cursor = conn.cursor()

                # Check if speaker exists
                cursor.execute("SELECT id FROM speakers WHERE id = ?", (speaker_id,))
                exists = cursor.fetchone() is not None

                if exists:
                    # Update
                    cursor.execute(
                        """UPDATE speakers SET name = ?, status = ?, last_seen = CURRENT_TIMESTAMP
                           WHERE id = ?""",
                        (speaker_name, status, speaker_id)
                    )
                else:
                    # Insert
                    cursor.execute(
                        """INSERT INTO speakers (id, name, status, last_seen)
                           VALUES (?, ?, ?, CURRENT_TIMESTAMP)""",
                        (speaker_id, speaker_name, status)
                    )

            logger.debug(f"Added/updated speaker: {speaker_id} ({speaker_name})")
            return True

        except Exception as e:
            logger.error(f"Error adding speaker: {e}")
            return False

    def add_transcript_segment(
        self,
        conversation_id: str,
        speaker_id: str,
        text: str,
        start_time: float,
        end_time: float,
        confidence: float,
        is_partial: bool = False
    ) -> str:
        """
        Add a transcript segment to conversation

        Args:
            conversation_id: Conversation ID
            speaker_id: Speaker who said this
            text: Transcribed text
            start_time: Segment start (session time)
            end_time: Segment end (session time)
            confidence: Confidence score [0-1]
            is_partial: True if partial/streaming, False if final

        Returns:
            Segment ID
        """
        segment_id = f"seg_{uuid.uuid4().hex[:12]}"

        # Create segment
        segment = TranscriptSegment(
            segment_id, conversation_id, speaker_id, text,
            start_time, end_time, confidence, is_partial
        )

        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                # Insert segment
                cursor.execute(
                    """INSERT INTO transcripts
                       (id, conversation_id, speaker_id, text, start_time, end_time,
                        duration, confidence, is_partial, word_count, is_final)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (segment.id, segment.conversation_id, segment.speaker_id, segment.text,
                     segment.start_time, segment.end_time, segment.duration, segment.confidence,
                     int(segment.is_partial), segment.word_count, int(segment.is_final))
                )

            # Update speaker stats
            if conversation_id not in self.speaker_stats:
                self.speaker_stats[conversation_id] = {}

            if speaker_id not in self.speaker_stats[conversation_id]:
                self.speaker_stats[conversation_id][speaker_id] = SpeakerStatistics(
                    conversation_id, speaker_id
                )

            self.speaker_stats[conversation_id][speaker_id].add_segment(segment)

            logger.debug(f"Added transcript segment: {speaker_id} - '{text[:50]}...'")
            return segment_id

        except Exception as e:
            logger.error(f"Error adding transcript segment: {e}")
            return ""

    def update_transcript_segment(
        self,
        segment_id: str,
        text: str,
        confidence: float,
        is_partial: bool
    ) -> bool:
        """
        Update a transcript segment (e.g., partial → final)

        Args:
            segment_id: ID of segment to update
            text: Updated text
            confidence: Updated confidence
            is_partial: Updated partial flag

        Returns:
            True if successful
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                # Get segment for stats update
                cursor.execute(
                    "SELECT conversation_id, speaker_id, start_time, end_time FROM transcripts WHERE id = ?",
                    (segment_id,)
                )
                row = cursor.fetchone()

                if not row:
                    logger.warning(f"Segment not found: {segment_id}")
                    return False

                # Update
                cursor.execute(
                    """UPDATE transcripts
                       SET text = ?, confidence = ?, is_partial = ?, is_final = ?,
                           word_count = ?, version = version + 1, updated_at = CURRENT_TIMESTAMP
                       WHERE id = ?""",
                    (text, confidence, int(is_partial), int(not is_partial),
                     len(text.split()) if text else 0, segment_id)
                )

            logger.debug(f"Updated transcript segment: {segment_id}")
            return True

        except Exception as e:
            logger.error(f"Error updating transcript segment: {e}")
            return False

    def add_overlap(
        self,
        conversation_id: str,
        speakers: List[str],
        start_time: float,
        end_time: float,
        confidence: float,
        segment_count: int
    ) -> str:
        """
        Record an overlap event

        Args:
            conversation_id: Conversation ID
            speakers: List of speaker IDs in overlap
            start_time: Overlap start (session time)
            end_time: Overlap end (session time)
            confidence: Confidence score
            segment_count: Number of embeddings/segments in overlap

        Returns:
            Overlap ID
        """
        overlap_id = f"ovl_{uuid.uuid4().hex[:12]}"

        overlap = OverlapRecord(
            overlap_id, conversation_id, speakers,
            start_time, end_time, confidence, segment_count
        )

        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                cursor.execute(
                    """INSERT INTO overlaps
                       (id, conversation_id, speakers, start_time, end_time,
                        duration, confidence, segment_count)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (overlap.id, overlap.conversation_id, json.dumps(overlap.speakers),
                     overlap.start_time, overlap.end_time, overlap.duration,
                     overlap.confidence, overlap.segment_count)
                )

                # Update stats for involved speakers
                for speaker_id in speakers:
                    if speaker_id in self.speaker_stats.get(conversation_id, {}):
                        self.speaker_stats[conversation_id][speaker_id].add_overlap()

            logger.debug(f"Recorded overlap: {speakers} at {start_time:.2f}s")
            return overlap_id

        except Exception as e:
            logger.error(f"Error adding overlap: {e}")
            return ""

    def record_event(
        self,
        conversation_id: str,
        event_type: str,
        timestamp: float,
        speaker_id: Optional[str] = None,
        data: Optional[Dict] = None
    ) -> str:
        """
        Record a system event

        Args:
            conversation_id: Conversation ID
            event_type: Type of event ('speaker_change', 'unknown_promotion', 'relabel', etc.)
            timestamp: Event timestamp (session time)
            speaker_id: Optional speaker involved
            data: Optional event data (dict)

        Returns:
            Event ID
        """
        event_id = f"evt_{uuid.uuid4().hex[:12]}"

        event = EventRecord(
            event_id, conversation_id, event_type, timestamp, speaker_id, data or {}
        )

        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                cursor.execute(
                    """INSERT INTO events
                       (id, conversation_id, event_type, speaker_id, data, timestamp)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (event.id, event.conversation_id, event.event_type, event.speaker_id,
                     json.dumps(event.data), event.timestamp)
                )

            logger.debug(f"Recorded event: {event_type}")
            return event_id

        except Exception as e:
            logger.error(f"Error recording event: {e}")
            return ""

    def add_speaker_embedding(
        self,
        speaker_id: str,
        embedding: np.ndarray,
        confidence: float,
        extracted_at: float,
        source: str = 'conversation',
        embedding_quality: float = 1.0
    ) -> bool:
        """
        Store speaker embedding for speaker verification

        Args:
            speaker_id: Speaker ID
            embedding: Embedding vector (numpy array)
            confidence: Confidence score
            extracted_at: Extraction timestamp
            source: 'enrollment' or 'conversation'
            embedding_quality: Quality metric for embedding

        Returns:
            True if successful
        """
        try:
            # Serialize embedding
            embedding_bytes = embedding.tobytes()

            with self._get_connection() as conn:
                cursor = conn.cursor()

                cursor.execute(
                    """INSERT INTO speaker_profiles
                       (speaker_id, embedding, confidence, extracted_at, source, embedding_quality)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (speaker_id, embedding_bytes, confidence, extracted_at, source, embedding_quality)
                )

            logger.debug(f"Stored embedding for {speaker_id}")
            return True

        except Exception as e:
            logger.error(f"Error storing embedding: {e}")
            return False

    def get_speaker_embeddings(
        self,
        speaker_id: str,
        limit: int = 50,
        source: Optional[str] = None
    ) -> List[Tuple[np.ndarray, float, float]]:
        """
        Retrieve speaker embeddings for speaker verification

        Args:
            speaker_id: Speaker ID
            limit: Maximum embeddings to retrieve
            source: Optional filter ('enrollment' or 'conversation')

        Returns:
            List of (embedding, confidence, extracted_at) tuples
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                if source:
                    cursor.execute(
                        """SELECT embedding, confidence, extracted_at FROM speaker_profiles
                           WHERE speaker_id = ? AND source = ?
                           ORDER BY extracted_at DESC LIMIT ?""",
                        (speaker_id, source, limit)
                    )
                else:
                    cursor.execute(
                        """SELECT embedding, confidence, extracted_at FROM speaker_profiles
                           WHERE speaker_id = ?
                           ORDER BY extracted_at DESC LIMIT ?""",
                        (speaker_id, limit)
                    )

                results = []
                for row in cursor.fetchall():
                    embedding = np.frombuffer(row[0], dtype=np.float32)
                    confidence = row[1]
                    extracted_at = row[2]
                    results.append((embedding, confidence, extracted_at))

                return results

        except Exception as e:
            logger.error(f"Error retrieving embeddings: {e}")
            return []

    def get_conversation(self, conversation_id: str) -> Optional[Dict]:
        """
        Get full conversation data

        Args:
            conversation_id: Conversation ID

        Returns:
            Dict with conversation data or None
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                # Get conversation metadata
                cursor.execute(
                    "SELECT * FROM conversations WHERE id = ?",
                    (conversation_id,)
                )
                conv_row = cursor.fetchone()

                if not conv_row:
                    return None

                # Get transcripts
                cursor.execute(
                    "SELECT * FROM transcripts WHERE conversation_id = ? ORDER BY start_time",
                    (conversation_id,)
                )
                transcripts = [dict(row) for row in cursor.fetchall()]

                # Get overlaps
                cursor.execute(
                    "SELECT * FROM overlaps WHERE conversation_id = ? ORDER BY start_time",
                    (conversation_id,)
                )
                overlaps = [dict(row) for row in cursor.fetchall()]

                # Parse JSON fields
                for overlap in overlaps:
                    overlap['speakers'] = json.loads(overlap['speakers'])

                return {
                    'conversation': dict(conv_row),
                    'transcripts': transcripts,
                    'overlaps': overlaps
                }

        except Exception as e:
            logger.error(f"Error retrieving conversation: {e}")
            return None

    def get_speaker_stats(self, conversation_id: str, speaker_id: str) -> Optional[Dict]:
        """
        Get speaker statistics for a conversation

        Args:
            conversation_id: Conversation ID
            speaker_id: Speaker ID

        Returns:
            Dict with statistics or None
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                cursor.execute(
                    """SELECT * FROM speaker_stats
                       WHERE conversation_id = ? AND speaker_id = ?""",
                    (conversation_id, speaker_id)
                )

                row = cursor.fetchone()
                if row:
                    return dict(row)

            return None

        except Exception as e:
            logger.error(f"Error retrieving speaker stats: {e}")
            return None

    def get_all_speaker_stats(self, conversation_id: str) -> Dict[str, Dict]:
        """
        Get statistics for all speakers in conversation

        Args:
            conversation_id: Conversation ID

        Returns:
            Dict mapping speaker_id -> statistics
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                cursor.execute(
                    """SELECT * FROM speaker_stats WHERE conversation_id = ?""",
                    (conversation_id,)
                )

                result = {}
                for row in cursor.fetchall():
                    row_dict = dict(row)
                    speaker_id = row_dict['speaker_id']
                    result[speaker_id] = row_dict

                return result

        except Exception as e:
            logger.error(f"Error retrieving all speaker stats: {e}")
            return {}

    def search_transcripts(
        self,
        query: str,
        conversation_id: Optional[str] = None,
        speaker_id: Optional[str] = None,
        limit: int = 100
    ) -> List[Dict]:
        """
        Search transcripts by text (full-text search)

        Args:
            query: Search query
            conversation_id: Optional filter by conversation
            speaker_id: Optional filter by speaker
            limit: Maximum results

        Returns:
            List of matching transcripts
        """
        try:
            query_param = f"%{query}%"
            sql = "SELECT * FROM transcripts WHERE text LIKE ?"
            params = [query_param]

            if conversation_id:
                sql += " AND conversation_id = ?"
                params.append(conversation_id)

            if speaker_id:
                sql += " AND speaker_id = ?"
                params.append(speaker_id)

            sql += " ORDER BY start_time LIMIT ?"
            params.append(limit)

            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(sql, params)

                return [dict(row) for row in cursor.fetchall()]

        except Exception as e:
            logger.error(f"Error searching transcripts: {e}")
            return []

    def relabel_speaker(
        self,
        conversation_id: str,
        old_speaker_id: str,
        new_speaker_id: str,
        new_speaker_name: str
    ) -> bool:
        """
        Relabel all segments from one speaker to another
        (e.g., Unknown_1 → Alice when identified)

        Args:
            conversation_id: Conversation ID
            old_speaker_id: Old speaker ID
            new_speaker_id: New speaker ID
            new_speaker_name: Display name for new speaker

        Returns:
            True if successful
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                # Add new speaker
                self.add_speaker(new_speaker_id, new_speaker_name, 'known')

                # Update all transcripts
                cursor.execute(
                    """UPDATE transcripts SET speaker_id = ?
                       WHERE conversation_id = ? AND speaker_id = ?""",
                    (new_speaker_id, conversation_id, old_speaker_id)
                )

                # Record event
                self.record_event(
                    conversation_id, 'relabel',
                    timestamp=datetime.now().timestamp(),
                    speaker_id=new_speaker_id,
                    data={'old_id': old_speaker_id, 'new_id': new_speaker_id}
                )

            logger.info(f"Relabeled {old_speaker_id} → {new_speaker_id} in {conversation_id}")
            return True

        except Exception as e:
            logger.error(f"Error relabeling speaker: {e}")
            return False

    def get_conversation_summary(self, conversation_id: str) -> Optional[Dict]:
        """
        Get summary of a conversation (metadata + statistics)

        Args:
            conversation_id: Conversation ID

        Returns:
            Dict with summary or None
        """
        try:
            conv = self.get_conversation(conversation_id)
            if not conv:
                return None

            # Compute summary statistics
            stats = self.get_all_speaker_stats(conversation_id)

            return {
                'id': conversation_id,
                'duration': conv['conversation']['duration'],
                'speakers': list(stats.keys()),
                'speaker_stats': stats,
                'num_segments': len(conv['transcripts']),
                'num_overlaps': conv['conversation']['num_overlaps'],
                'total_words': conv['conversation']['total_words']
            }

        except Exception as e:
            logger.error(f"Error generating conversation summary: {e}")
            return None
