"""
Transcript Attribution Engine

Connects the real-time pipeline to the database:
- Tracks speaker changes and segments
- Records transcripts with proper attribution
- Manages unknown → known speaker relabeling
- Handles overlaps and multi-speaker events
- Computes speaker statistics in real-time
"""

import uuid
from datetime import datetime
from typing import Dict, List, Optional, Tuple
import logging

from .conversation_db import ConversationDB
from .models import TranscriptSegment

logger = logging.getLogger(__name__)


class TranscriptAttributor:
    """
    Manages transcript attribution and conversation state

    Key responsibilities:
    - Track active speakers
    - Buffer partial transcripts
    - Finalize segments when speaker changes
    - Record speaker changes and overlaps
    - Handle unknown → known relabeling
    """

    def __init__(self, db: ConversationDB):
        """
        Initialize transcript attributor

        Args:
            db: ConversationDB instance
        """
        self.db = db

        # Per-conversation state
        self.conversations: Dict[str, Dict] = {}  # conv_id -> state

    def start_conversation(self, conversation_id: Optional[str] = None) -> str:
        """
        Start tracking a new conversation

        Args:
            conversation_id: Optional ID (auto-generated if not provided)

        Returns:
            Conversation ID
        """
        # Create in database
        conv_id = self.db.start_conversation(conversation_id)

        # Initialize state
        self.conversations[conv_id] = {
            'current_speaker': None,
            'current_confidence': 0.0,
            'current_segment': None,
            'segment_start_time': None,
            'segment_start_text': '',
            'last_speaker_change_time': 0.0,
            'known_speakers': set(),
            'unknown_speakers': set(),
            'speaker_history': [],  # [(speaker_id, timestamp)]
            'pending_final_segments': {},  # segment_id -> segment_data
        }

        logger.info(f"Started tracking conversation: {conv_id}")
        return conv_id

    def end_conversation(self, conversation_id: str):
        """
        End tracking a conversation

        Args:
            conversation_id: Conversation ID
        """
        # Finalize any pending segments
        state = self.conversations.get(conversation_id)
        if state and state['current_segment']:
            self._finalize_segment(conversation_id)

        # Update database
        self.db.end_conversation(conversation_id)

        # Clean up state
        if conversation_id in self.conversations:
            del self.conversations[conversation_id]

        logger.info(f"Ended tracking conversation: {conversation_id}")

    def on_partial_transcript(
        self,
        conversation_id: str,
        speaker_id: str,
        text: str,
        timestamp: float,
        confidence: float
    ):
        """
        Handle partial/streaming transcript

        Args:
            conversation_id: Conversation ID
            speaker_id: Speaker who said this
            text: Partial text
            timestamp: Session timestamp
            confidence: Confidence score
        """
        if conversation_id not in self.conversations:
            logger.warning(f"Unknown conversation: {conversation_id}")
            return

        state = self.conversations[conversation_id]

        # Check for speaker change
        if speaker_id != state['current_speaker']:
            self._handle_speaker_change(conversation_id, speaker_id, timestamp, confidence)

        # Update current segment
        state['current_speaker'] = speaker_id
        state['current_confidence'] = confidence

        if state['current_segment'] is None:
            # Start new segment
            segment_id = f"seg_{uuid.uuid4().hex[:12]}"
            state['current_segment'] = segment_id
            state['segment_start_time'] = timestamp
            state['segment_start_text'] = text

            # Create segment in DB
            self.db.add_transcript_segment(
                conversation_id, speaker_id, text,
                start_time=timestamp, end_time=timestamp,
                confidence=confidence, is_partial=True
            )

        else:
            # Update existing segment with more text
            segment = state['current_segment']

            # Append text
            state['segment_start_text'] += " " + text

            # Update in database
            self.db.update_transcript_segment(
                segment,
                text=state['segment_start_text'],
                confidence=confidence,
                is_partial=True
            )

    def on_final_transcript(
        self,
        conversation_id: str,
        speaker_id: str,
        text: str,
        start_time: float,
        end_time: float,
        confidence: float
    ):
        """
        Handle final/complete transcript

        Args:
            conversation_id: Conversation ID
            speaker_id: Speaker who said this
            text: Complete text
            start_time: Segment start (session time)
            end_time: Segment end (session time)
            confidence: Confidence score
        """
        if conversation_id not in self.conversations:
            logger.warning(f"Unknown conversation: {conversation_id}")
            return

        state = self.conversations[conversation_id]

        # Check for speaker change
        if speaker_id != state['current_speaker']:
            self._handle_speaker_change(conversation_id, speaker_id, start_time, confidence)

        # Finalize current segment if exists
        if state['current_segment']:
            self._finalize_segment(conversation_id)

        # Add final segment
        segment_id = self.db.add_transcript_segment(
            conversation_id, speaker_id, text,
            start_time=start_time, end_time=end_time,
            confidence=confidence, is_partial=False
        )

        state['current_segment'] = segment_id
        state['segment_start_time'] = end_time
        state['segment_start_text'] = ''

        logger.debug(f"Final transcript: {speaker_id} - '{text[:60]}...'")

    def on_speaker_change(
        self,
        conversation_id: str,
        previous_speaker: Optional[str],
        new_speaker: str,
        timestamp: float,
        confidence: float
    ):
        """
        Handle speaker change event

        Args:
            conversation_id: Conversation ID
            previous_speaker: Previous speaker ID (or None)
            new_speaker: New speaker ID
            timestamp: Change timestamp
            confidence: Confidence score
        """
        if conversation_id not in self.conversations:
            logger.warning(f"Unknown conversation: {conversation_id}")
            return

        state = self.conversations[conversation_id]

        # Finalize previous segment
        if state['current_segment']:
            state['current_segment'] = None

        # Update current speaker
        state['current_speaker'] = new_speaker
        state['current_confidence'] = confidence
        state['last_speaker_change_time'] = timestamp

        # Track in history
        state['speaker_history'].append((new_speaker, timestamp))

        # Record event in database
        self.db.record_event(
            conversation_id, 'speaker_change', timestamp,
            speaker_id=new_speaker,
            data={
                'previous_speaker': previous_speaker,
                'new_speaker': new_speaker,
                'confidence': confidence
            }
        )

        logger.debug(f"Speaker change: {previous_speaker} → {new_speaker}")

    def on_overlap(
        self,
        conversation_id: str,
        speakers: List[str],
        start_time: float,
        end_time: float,
        confidence: float,
        segment_count: int
    ):
        """
        Handle overlap event

        Args:
            conversation_id: Conversation ID
            speakers: List of speaker IDs in overlap
            start_time: Overlap start
            end_time: Overlap end
            confidence: Confidence score
            segment_count: Number of embeddings in overlap
        """
        if conversation_id not in self.conversations:
            logger.warning(f"Unknown conversation: {conversation_id}")
            return

        state = self.conversations[conversation_id]

        # Record overlap in database
        self.db.add_overlap(
            conversation_id, speakers, start_time, end_time, confidence, segment_count
        )

        # Record event
        self.db.record_event(
            conversation_id, 'overlap', start_time,
            data={
                'speakers': speakers,
                'confidence': confidence
            }
        )

        logger.debug(f"Recorded overlap: {speakers}")

    def on_unknown_promotion(
        self,
        conversation_id: str,
        old_speaker_id: str,
        new_speaker_id: str,
        new_speaker_name: str,
        timestamp: float,
        embedding_count: int
    ):
        """
        Handle unknown speaker promotion (Unknown_1 → Speaker_3)

        Args:
            conversation_id: Conversation ID
            old_speaker_id: Old ID (Unknown_X)
            new_speaker_id: New ID (Speaker_X)
            new_speaker_name: Display name
            timestamp: Promotion timestamp
            embedding_count: Number of embeddings
        """
        if conversation_id not in self.conversations:
            logger.warning(f"Unknown conversation: {conversation_id}")
            return

        state = self.conversations[conversation_id]

        # Add new speaker
        self.db.add_speaker(new_speaker_id, new_speaker_name, 'known')

        # Optionally relabel existing segments
        # (Can be done, but usually keep Unknown_X for history)

        # Record event
        self.db.record_event(
            conversation_id, 'unknown_promoted', timestamp,
            speaker_id=new_speaker_id,
            data={
                'old_id': old_speaker_id,
                'new_id': new_speaker_id,
                'embedding_count': embedding_count
            }
        )

        logger.info(f"Promoted {old_speaker_id} → {new_speaker_id}")

    def relabel_unknown(
        self,
        conversation_id: str,
        unknown_speaker_id: str,
        known_speaker_id: str,
        known_speaker_name: str
    ) -> bool:
        """
        Manually relabel unknown speaker as known
        (Updates all historical segments)

        Args:
            conversation_id: Conversation ID
            unknown_speaker_id: Unknown speaker ID to relabel
            known_speaker_id: Known speaker ID
            known_speaker_name: Known speaker display name

        Returns:
            True if successful
        """
        try:
            # Relabel in database
            result = self.db.relabel_speaker(
                conversation_id,
                unknown_speaker_id,
                known_speaker_id,
                known_speaker_name
            )

            if result:
                logger.info(f"Relabeled {unknown_speaker_id} → {known_speaker_id}")

            return result

        except Exception as e:
            logger.error(f"Error relabeling speaker: {e}")
            return False

    def add_speaker_embedding(
        self,
        speaker_id: str,
        embedding,
        confidence: float,
        extracted_at: float,
        source: str = 'conversation'
    ) -> bool:
        """
        Store speaker embedding for profile building

        Args:
            speaker_id: Speaker ID
            embedding: Embedding vector (numpy)
            confidence: Confidence score
            extracted_at: Extraction timestamp
            source: 'enrollment' or 'conversation'

        Returns:
            True if successful
        """
        try:
            return self.db.add_speaker_embedding(
                speaker_id, embedding, confidence, extracted_at, source
            )
        except Exception as e:
            logger.error(f"Error storing embedding: {e}")
            return False

    # ===== PRIVATE METHODS =====

    def _handle_speaker_change(
        self,
        conversation_id: str,
        new_speaker: str,
        timestamp: float,
        confidence: float
    ):
        """
        Internal handler for speaker change

        Args:
            conversation_id: Conversation ID
            new_speaker: New speaker ID
            timestamp: Change timestamp
            confidence: Confidence score
        """
        state = self.conversations[conversation_id]
        previous_speaker = state['current_speaker']

        # Finalize previous segment
        if state['current_segment']:
            self._finalize_segment(conversation_id)

        # Update state
        state['current_speaker'] = new_speaker
        state['current_confidence'] = confidence
        state['current_segment'] = None
        state['segment_start_time'] = timestamp
        state['segment_start_text'] = ''

        # Track in history
        state['speaker_history'].append((new_speaker, timestamp))

        # Record event
        self.db.record_event(
            conversation_id, 'speaker_change', timestamp,
            speaker_id=new_speaker,
            data={
                'previous_speaker': previous_speaker,
                'new_speaker': new_speaker,
                'confidence': confidence
            }
        )

    def _finalize_segment(self, conversation_id: str):
        """
        Finalize current segment and mark as final

        Args:
            conversation_id: Conversation ID
        """
        state = self.conversations[conversation_id]

        if not state['current_segment']:
            return

        segment_id = state['current_segment']
        speaker_id = state['current_speaker']

        if segment_id:
            try:
                # Mark as final
                self.db.update_transcript_segment(
                    segment_id,
                    text=state['segment_start_text'],
                    confidence=state['current_confidence'],
                    is_partial=False
                )

                logger.debug(f"Finalized segment: {segment_id}")

            except Exception as e:
                logger.error(f"Error finalizing segment: {e}")

        # Reset current segment
        state['current_segment'] = None
        state['segment_start_text'] = ''

    def get_conversation_stats(self, conversation_id: str) -> Optional[Dict]:
        """
        Get real-time conversation statistics

        Args:
            conversation_id: Conversation ID

        Returns:
            Dict with statistics or None
        """
        try:
            summary = self.db.get_conversation_summary(conversation_id)
            return summary
        except Exception as e:
            logger.error(f"Error getting stats: {e}")
            return None

    def get_speaker_stats(self, conversation_id: str, speaker_id: str) -> Optional[Dict]:
        """
        Get statistics for a specific speaker

        Args:
            conversation_id: Conversation ID
            speaker_id: Speaker ID

        Returns:
            Dict with speaker statistics or None
        """
        try:
            return self.db.get_speaker_stats(conversation_id, speaker_id)
        except Exception as e:
            logger.error(f"Error getting speaker stats: {e}")
            return None
