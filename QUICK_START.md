# Quick Start Guide - Production Voice System

## 🚀 Getting Started (5 minutes)

### Prerequisites
- Python 3.11+ ✓
- Node.js 18+ (for frontend)
- Microphone access

### Step 1: Backend Setup

```bash
cd backend

# Install dependencies (first time only, ~5 min)
pip3 install -r requirements.txt

# Start server
python3 src/api/app.py
# Or use: ./run_server.sh
```

**Expected output:**
```
INFO:     Uvicorn running on http://0.0.0.0:8000
```

### Step 2: Frontend Setup (in another terminal)

```bash
cd frontend

# Install dependencies (first time only)
npm install

# Start development server
npm run dev
```

**Expected output:**
```
> next dev
  ▲ Next.js 15.0.0
  - Local:        http://localhost:3000
```

### Step 3: Use the System

1. Open **http://localhost:3000** in your browser
2. Click **"Start Live Session"**
3. Allow microphone access
4. Start speaking naturally
5. Watch real-time transcription with speaker identification
6. Click **"Stop"** when done

---

## ✅ Health Check

```bash
# Check backend
curl http://localhost:8000/api/health

# Should respond with:
# {"status": "ok", "database": {"ready": true}, ...}
```

---

## 📊 What You'll See

**Chat Interface:**
- Messages appear in real-time as you speak
- Each speaker gets their own message bubbles
- Color-coded by speaker
- Confidence scores shown

**Speaker Panel (Right Sidebar):**
- Current active speaker
- All enrolled speakers
- Unknown speakers (Unknown_1, Unknown_2, ...)
- Live confidence indicator

**Analytics:**
- Total duration
- Number of speakers
- Segments/messages
- Speaking time per speaker

---

## 🔧 Troubleshooting

### Backend won't start
```bash
# Make sure Python 3.11+ is available
python3 --version

# Make sure dependencies are installed
pip3 install -r requirements.txt

# Try running directly
python3 src/api/app.py
```

### Frontend won't start
```bash
# Make sure Node.js is installed
node --version

# Clear cache and reinstall
rm -rf node_modules package-lock.json
npm install
npm run dev
```

### No microphone access
- Check browser permissions
- Try allowing microphone access
- Check system audio settings

### No speaker identification
- Speak clearly and louder
- Record at least 8 seconds for enrollment
- Try enrolling again with better audio

---

## 📚 Next Steps

- **Enroll speakers:** Record voice samples for identification
- **Search history:** Use search to find past conversations
- **Relabel unknowns:** Identify Unknown_1, Unknown_2, etc.
- **Export data:** Conversation data saved to SQLite

---

## 🚀 Deploy to Production

See [backend/README.md](backend/README.md) and [frontend/README.md](frontend/README.md) for deployment options:
- Docker
- Vercel + Heroku
- Self-hosted
- Cloud providers (AWS/GCP/Azure)

---

## 📖 Documentation

- [README.md](README.md) - Main overview
- [COMPLETE_PROJECT_SUMMARY.md](COMPLETE_PROJECT_SUMMARY.md) - Full details
- [backend/README.md](backend/README.md) - Backend docs
- [frontend/README.md](frontend/README.md) - Frontend docs

---

**System Status: 🟢 Ready to use**

Start both servers and begin recording conversations!
