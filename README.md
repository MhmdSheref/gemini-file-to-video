# AI Video Generator

An AI-powered tool that generates educational videos explaining file contents using Gemini API, Manim animations, and Google Text-to-Speech.

## Features

- 📁 Upload multiple files for explanation
- 🎬 Generates Manim animations via Gemini 2.5 Pro
- 📝 Creates narration scripts via Gemini 2.0 Flash
- 🔊 Text-to-Speech voiceover with Google TTS
- 🔄 Automatic audio/video synchronization
- 💰 Token-optimized for cost efficiency

## Prerequisites

- Python 3.10+
- FFmpeg
- LaTeX (for Manim)
- Google Cloud API key with:
  - Gemini API access
  - Text-to-Speech API enabled

## Installation

```bash
pip install -r requirements.txt
```

## Configuration

Create a `.env` file:

```env
GEMINI_API_KEY=your_gemini_api_key
GOOGLE_APPLICATION_CREDENTIALS=path/to/service-account.json
```

## Usage

```bash
python -m app.main
```

Then open http://localhost:5000 in your browser.

## Project Structure

```
app/
├── main.py              # Flask entry point
├── config.py            # Configuration
├── routes/              # API endpoints
├── services/            # Core services
├── models/              # Data models
└── utils/               # Utilities
```

## License

MIT
