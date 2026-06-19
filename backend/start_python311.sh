#!/bin/bash

# Start backend with Python 3.11 for better faster-whisper stability
echo "Starting backend with Python 3.11..."
echo "This version has better faster-whisper support (no segfaults)"
echo ""

python3.11 app_new.py
