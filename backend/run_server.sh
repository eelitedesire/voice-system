#!/bin/bash

# Production Voice System - Quick Start Script

set -e

echo "🚀 Production Voice System"
echo "================================================"
echo ""

# Check Python
python_version=$(python3 --version 2>&1)
echo "✓ Python: $python_version"

# Install dependencies if needed
if [ ! -f ".env_installed" ]; then
    echo ""
    echo "📦 Installing dependencies..."
    pip install -r requirements.txt > /dev/null 2>&1
    touch .env_installed
    echo "✓ Dependencies installed"
fi

echo ""
echo "📂 Starting server..."
echo "   Backend: http://localhost:8000"
echo "   Health:  curl http://localhost:8000/api/health"
echo ""
echo "Press Ctrl+C to stop"
echo "================================================"
echo ""

# Start server
cd src/api
python -u app.py
