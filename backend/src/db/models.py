"""
Database Models & Schema for Conversation System

SQLite schema for:
- Conversations (sessions)
- Speakers (known, unknown, pending)
- Speaker Profiles (multi-embedding storage)
- Transcripts (attributed segments)
- Overlaps (multi-speaker events)
- Events (speaker changes, promotions, relabelings)
"""

import sqlite3
from datetime import datetime
from typing import Optional, List, Dict, Tuple
import numpy as np
import json
import logging

logger = logging.getLogger(__name__)


class DatabaseModels:
    """Database schema definitions and migrations"""

    # SQL Schema
    SCHEMA_SQL = """
    -- Conversations: Recording sessions
    CREATE TABLE IF NOT EXISTS conversations (
        id TEXT PRIMARY KEY,
        session_start REAL NOT NULL,
        session_end REAL,
        duration REAL,
        num_speakers INTEGER,
        num_unknown_speakers INTEGER DEFAULT 0,
        num_overlaps INTEGER DEFAULT 0,
        total_words INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    -- Speakers: Known, unknown, and pending speakers
    CREATE TABLE IF NOT EXISTS speakers (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        status TEXT CHECK(status IN ('known', 'unknown', 'pending')) DEFAULT 'known',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_seen TIMESTAMP,
        metadata JSON
    );

    -- Speaker Profiles: Multi-embedding storage per speaker
    CREATE TABLE IF NOT EXISTS speaker_profiles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        speaker_id TEXT NOT NULL,
        embedding BLOB NOT NULL,  -- numpy array serialized
        confidence REAL,
        extracted_at REAL,
        source TEXT CHECK(source IN ('enrollment', 'conversation')),
        embedding_quality REAL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(speaker_id) REFERENCES speakers(id) ON DELETE CASCADE
    );

    -- Transcripts: Attributed speech segments
    CREATE TABLE IF NOT EXISTS transcripts (
        id TEXT PRIMARY KEY,
        conversation_id TEXT NOT NULL,
        speaker_id TEXT NOT NULL,
        text TEXT NOT NULL,
        start_time REAL,
        end_time REAL,
        duration REAL,
        confidence REAL,
        is_partial BOOLEAN DEFAULT 0,
        word_count INTEGER,
        version INTEGER DEFAULT 1,
        is_final BOOLEAN DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP,
        FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
        FOREIGN KEY(speaker_id) REFERENCES speakers(id)
    );

    -- Overlaps: Multi-speaker simultaneous speech
    CREATE TABLE IF NOT EXISTS overlaps (
        id TEXT PRIMARY KEY,
        conversation_id TEXT NOT NULL,
        speakers TEXT NOT NULL,  -- JSON array of speaker IDs
        start_time REAL,
        end_time REAL,
        duration REAL,
        confidence REAL,
        segment_count INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
    );

    -- Events: System events (speaker changes, promotions, relabelings)
    CREATE TABLE IF NOT EXISTS events (
        id TEXT PRIMARY KEY,
        conversation_id TEXT NOT NULL,
        event_type TEXT NOT NULL,
        speaker_id TEXT,
        data JSON,
        timestamp REAL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
        FOREIGN KEY(speaker_id) REFERENCES speakers(id)
    );

    -- Speaker Statistics (denormalized for fast queries)
    CREATE TABLE IF NOT EXISTS speaker_stats (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id TEXT NOT NULL,
        speaker_id TEXT NOT NULL,
        total_speaking_time REAL DEFAULT 0,
        word_count INTEGER DEFAULT 0,
        segment_count INTEGER DEFAULT 0,
        avg_confidence REAL DEFAULT 0,
        interruption_count INTEGER DEFAULT 0,
        overlap_count INTEGER DEFAULT 0,
        first_speech REAL,
        last_speech REAL,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
        FOREIGN KEY(speaker_id) REFERENCES speakers(id),
        UNIQUE(conversation_id, speaker_id)
    );

    -- Create indexes for faster queries
    CREATE INDEX IF NOT EXISTS idx_transcripts_conversation ON transcripts(conversation_id);
    CREATE INDEX IF NOT EXISTS idx_transcripts_speaker ON transcripts(speaker_id);
    CREATE INDEX IF NOT EXISTS idx_transcripts_start_time ON transcripts(start_time);
    CREATE INDEX IF NOT EXISTS idx_overlaps_conversation ON overlaps(conversation_id);
    CREATE INDEX IF NOT EXISTS idx_events_conversation ON events(conversation_id);
    CREATE INDEX IF NOT EXISTS idx_speaker_profiles_speaker ON speaker_profiles(speaker_id);
    CREATE INDEX IF NOT EXISTS idx_speaker_stats_conversation ON speaker_stats(conversation_id);
    """

    @staticmethod
    def init_database(db_path: str):
        """
        Initialize database with schema

        Args:
            db_path: Path to SQLite database file
        """
        try:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()

            # Execute schema
            cursor.executescript(DatabaseModels.SCHEMA_SQL)

            conn.commit()
            conn.close()

            logger.info(f"✓ Database initialized: {db_path}")
            return True

        except Exception as e:
            logger.error(f"Error initializing database: {e}")
            return False

    @staticmethod
    def get_schema_version() -> str:
        """Get current schema version"""
        return "1.0"


class ConversationRecord:
    """In-memory representation of a conversation"""

    def __init__(self, conversation_id: str, session_start: float):
        self.id = conversation_id
        self.session_start = session_start
        self.session_end: Optional[float] = None
        self.num_speakers = 0
        self.num_unknown_speakers = 0
        self.num_overlaps = 0
        self.total_words = 0

    def to_dict(self) -> Dict:
        """Convert to dictionary for database insert"""
        return {
            'id': self.id,
            'session_start': self.session_start,
            'session_end': self.session_end,
            'duration': (self.session_end - self.session_start) if self.session_end else None,
            'num_speakers': self.num_speakers,
            'num_unknown_speakers': self.num_unknown_speakers,
            'num_overlaps': self.num_overlaps,
            'total_words': self.total_words
        }


class TranscriptSegment:
    """In-memory representation of a transcript segment"""

    def __init__(
        self,
        segment_id: str,
        conversation_id: str,
        speaker_id: str,
        text: str,
        start_time: float,
        end_time: float,
        confidence: float,
        is_partial: bool = False
    ):
        self.id = segment_id
        self.conversation_id = conversation_id
        self.speaker_id = speaker_id
        self.text = text
        self.start_time = start_time
        self.end_time = end_time
        self.confidence = confidence
        self.is_partial = is_partial
        self.word_count = len(text.split()) if text else 0
        self.duration = end_time - start_time
        self.version = 1
        self.is_final = not is_partial

    def to_dict(self) -> Dict:
        """Convert to dictionary for database insert"""
        return {
            'id': self.id,
            'conversation_id': self.conversation_id,
            'speaker_id': self.speaker_id,
            'text': self.text,
            'start_time': self.start_time,
            'end_time': self.end_time,
            'duration': self.duration,
            'confidence': self.confidence,
            'is_partial': int(self.is_partial),
            'word_count': self.word_count,
            'version': self.version,
            'is_final': int(self.is_final)
        }


class OverlapRecord:
    """In-memory representation of an overlap event"""

    def __init__(
        self,
        overlap_id: str,
        conversation_id: str,
        speakers: List[str],
        start_time: float,
        end_time: float,
        confidence: float,
        segment_count: int
    ):
        self.id = overlap_id
        self.conversation_id = conversation_id
        self.speakers = speakers
        self.start_time = start_time
        self.end_time = end_time
        self.duration = end_time - start_time
        self.confidence = confidence
        self.segment_count = segment_count

    def to_dict(self) -> Dict:
        """Convert to dictionary for database insert"""
        return {
            'id': self.id,
            'conversation_id': self.conversation_id,
            'speakers': json.dumps(self.speakers),
            'start_time': self.start_time,
            'end_time': self.end_time,
            'duration': self.duration,
            'confidence': self.confidence,
            'segment_count': self.segment_count
        }


class EventRecord:
    """In-memory representation of a system event"""

    def __init__(
        self,
        event_id: str,
        conversation_id: str,
        event_type: str,
        timestamp: float,
        speaker_id: Optional[str] = None,
        data: Optional[Dict] = None
    ):
        self.id = event_id
        self.conversation_id = conversation_id
        self.event_type = event_type  # 'speaker_change', 'unknown_promotion', 'relabel', etc.
        self.timestamp = timestamp
        self.speaker_id = speaker_id
        self.data = data or {}

    def to_dict(self) -> Dict:
        """Convert to dictionary for database insert"""
        return {
            'id': self.id,
            'conversation_id': self.conversation_id,
            'event_type': self.event_type,
            'speaker_id': self.speaker_id,
            'data': json.dumps(self.data),
            'timestamp': self.timestamp
        }


class SpeakerStatistics:
    """Aggregated speaker statistics for a conversation"""

    def __init__(
        self,
        conversation_id: str,
        speaker_id: str
    ):
        self.conversation_id = conversation_id
        self.speaker_id = speaker_id
        self.total_speaking_time: float = 0.0
        self.word_count: int = 0
        self.segment_count: int = 0
        self.avg_confidence: float = 0.0
        self.interruption_count: int = 0
        self.overlap_count: int = 0
        self.first_speech: Optional[float] = None
        self.last_speech: Optional[float] = None
        self.confidence_scores: List[float] = []

    def add_segment(self, segment: TranscriptSegment):
        """Add a transcript segment to statistics"""
        self.total_speaking_time += segment.duration
        self.word_count += segment.word_count
        self.segment_count += 1
        self.confidence_scores.append(segment.confidence)

        if self.first_speech is None or segment.start_time < self.first_speech:
            self.first_speech = segment.start_time

        if self.last_speech is None or segment.end_time > self.last_speech:
            self.last_speech = segment.end_time

        # Update average confidence
        if self.confidence_scores:
            self.avg_confidence = np.mean(self.confidence_scores)

    def add_interruption(self):
        """Record an interruption"""
        self.interruption_count += 1

    def add_overlap(self):
        """Record overlap participation"""
        self.overlap_count += 1

    def to_dict(self) -> Dict:
        """Convert to dictionary for database insert"""
        return {
            'conversation_id': self.conversation_id,
            'speaker_id': self.speaker_id,
            'total_speaking_time': self.total_speaking_time,
            'word_count': self.word_count,
            'segment_count': self.segment_count,
            'avg_confidence': self.avg_confidence,
            'interruption_count': self.interruption_count,
            'overlap_count': self.overlap_count,
            'first_speech': self.first_speech,
            'last_speech': self.last_speech
        }


class Speaker:
    """Speaker profile record"""

    def __init__(
        self,
        speaker_id: str,
        name: str,
        status: str = 'known'
    ):
        self.id = speaker_id
        self.name = name
        self.status = status  # 'known', 'unknown', 'pending'
        self.created_at = datetime.now().isoformat()
        self.last_seen: Optional[datetime] = None
        self.metadata: Dict = {}

    def to_dict(self) -> Dict:
        """Convert to dictionary for database insert"""
        return {
            'id': self.id,
            'name': self.name,
            'status': self.status,
            'last_seen': self.last_seen.isoformat() if self.last_seen else None,
            'metadata': json.dumps(self.metadata)
        }
