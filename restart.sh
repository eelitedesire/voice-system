#!/bin/bash

echo "Stopping any running processes..."
pkill -9 -f "python.*app.py"
pkill -9 -f "uvicorn"

sleep 2

echo "Starting backend..."
cd backend
python app.py
