#!/bin/bash

# Quick Restart Script for Voice System
# Use this after making changes to the backend

echo "=========================================="
echo "  Voice System - Quick Restart"
echo "=========================================="
echo ""

# Kill existing backend process
echo "🛑 Stopping existing backend..."
pkill -f "python.*app_new.py" 2>/dev/null
pkill -f "uvicorn" 2>/dev/null
sleep 2

# Start backend
echo "🚀 Starting backend (app_new.py with transcription fixes)..."
cd backend
source venv/bin/activate
nohup python app_new.py > backend.log 2>&1 &
BACKEND_PID=$!

echo "   Backend PID: $BACKEND_PID"
echo "   Logs: backend/backend.log"
echo ""

# Wait for backend to start
echo "⏳ Waiting for backend to initialize..."
sleep 3

# Check if backend is running
if curl -s http://localhost:8000/api/health > /dev/null 2>&1; then
    echo "✅ Backend is running!"
    echo ""
    echo "📊 Health check:"
    curl -s http://localhost:8000/api/health | python3 -m json.tool
else
    echo "❌ Backend failed to start. Check backend/backend.log"
    exit 1
fi

echo ""
echo "=========================================="
echo "  System Ready!"
echo "=========================================="
echo ""
echo "Backend:  http://localhost:8000"
echo "Frontend: http://localhost:3000"
echo ""
echo "Logs:     tail -f backend/backend.log"
echo "Stop:     pkill -f python.*app_new.py"
echo ""
echo "🎤 Ready for real-time transcription!"
echo ""
