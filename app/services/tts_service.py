"""Text-to-Speech service using Gemini TTS (Google Cloud TTS API)."""

import os
import re
from pathlib import Path
from dataclasses import dataclass
from typing import Optional

from app.config import config


@dataclass
class AudioResult:
    """Result of TTS synthesis."""
    success: bool
    audio_path: Optional[Path] = None
    duration: Optional[float] = None
    error_message: Optional[str] = None


# Check if Google Cloud TTS is available
try:
    from google.cloud import texttospeech
    TTS_AVAILABLE = True
except ImportError:
    TTS_AVAILABLE = False


class GeminiTTSService:
    """Gemini TTS service using Google Cloud Text-to-Speech API.
    
    Uses the new Gemini TTS models (gemini-2.5-flash-tts, gemini-2.5-pro-tts)
    for high-quality, controllable speech synthesis.
    
    Requires google-cloud-texttospeech >= 2.29.0
    """
    
    # Available Gemini TTS voices with metadata
    VOICES = {
        # Male voices
        "Charon": {"gender": "MALE", "description": "Smooth, rich, deep voice with a velvet texture. Great for explainers."},
        "Achird": {"gender": "MALE", "description": "Youthful, mid-to-high pitched with a breathy, inquisitive quality."},
        "Algenib": {"gender": "MALE", "description": "Warm, confident with mid-range pitch and good clarity."},
        "Alnilam": {"gender": "MALE", "description": "Energetic with mid-to-low pitch, conveying excitement and clarity."},
        "Iapetus": {"gender": "MALE", "description": "Friendly, mid-pitched with a casual, everyman quality."},
        "Enceladus": {"gender": "MALE", "description": "Clear male voice."},
        "Fenrir": {"gender": "MALE", "description": "Strong male voice."},
        "Orus": {"gender": "MALE", "description": "Professional male voice."},
        "Puck": {"gender": "MALE", "description": "Playful male voice."},
        "Rasalgethi": {"gender": "MALE", "description": "Deep male voice."},
        "Sadachbia": {"gender": "MALE", "description": "Clear male voice."},
        "Sadaltager": {"gender": "MALE", "description": "Warm male voice."},
        "Schedar": {"gender": "MALE", "description": "Authoritative male voice."},
        "Umbriel": {"gender": "MALE", "description": "Calm male voice."},
        "Zubenelgenubi": {"gender": "MALE", "description": "Distinctive male voice."},
        
        # Female voices
        "Kore": {"gender": "FEMALE", "description": "Energetic, youthful with mid-to-high pitch. Confident and enthusiastic."},
        "Aoede": {"gender": "FEMALE", "description": "Clear, conversational with mid-range pitch. Thoughtful and engaging."},
        "Callirrhoe": {"gender": "FEMALE", "description": "Confident, clear. Professional and energetic."},
        "Laomedeia": {"gender": "FEMALE", "description": "Clear, conversational with an inquisitive, engaging tone."},
        "Achernar": {"gender": "FEMALE", "description": "Clear, mid-range female voice."},
        "Autonoe": {"gender": "FEMALE", "description": "Pleasant female voice."},
        "Despina": {"gender": "FEMALE", "description": "Gentle female voice."},
        "Erinome": {"gender": "FEMALE", "description": "Warm female voice."},
        "Gacrux": {"gender": "FEMALE", "description": "Clear female voice."},
        "Leda": {"gender": "FEMALE", "description": "Soft female voice."},
        "Pulcherrima": {"gender": "FEMALE", "description": "Elegant female voice."},
        "Sulafat": {"gender": "FEMALE", "description": "Friendly female voice."},
        "Vindemiatrix": {"gender": "FEMALE", "description": "Professional female voice."},
        "Zephyr": {"gender": "FEMALE", "description": "Airy, light female voice."},
    }
    
    # Available models
    MODELS = {
        "flash": "gemini-2.5-flash-tts",      # Fast, good quality
        "pro": "gemini-2.5-pro-tts",          # Best quality
        "lite": "gemini-2.5-flash-lite-preview-tts",  # Fastest, preview
    }
    
    def __init__(self, model: str = "flash", region: str = "global"):
        """Initialize the Gemini TTS service.
        
        Args:
            model: "flash" (default), "pro", or "lite"
            region: API region - "global", "us", or "eu"
        """
        if not TTS_AVAILABLE:
            raise RuntimeError(
                "Google Cloud TTS not available. "
                "Install with: pip install google-cloud-texttospeech>=2.29.0"
            )
        
        # Use Cloud Text-to-Speech API endpoint (not Vertex AI)
        # Region-specific endpoint for lower latency
        if region == "global":
            api_endpoint = "texttospeech.googleapis.com"
        else:
            api_endpoint = f"{region}-texttospeech.googleapis.com"
        
        from google.api_core import client_options
        options = client_options.ClientOptions(api_endpoint=api_endpoint)
        
        self.client = texttospeech.TextToSpeechClient(client_options=options)
        self.model_name = self.MODELS.get(model, self.MODELS["flash"])
    
    def synthesize(
        self,
        text: str,
        output_path: Path,
        voice: str = "Charon",
        prompt: str = "Speak clearly and engagingly, like a professional narrator for an educational video.",
        language: str = "en-US"
    ) -> AudioResult:
        """
        Synthesize speech from text using Gemini TTS.
        
        Args:
            text: Text to convert to speech
            output_path: Where to save the audio file
            voice: Voice name (see VOICES, e.g., "Charon", "Kore")
            prompt: Style instructions for how to speak
            language: Language code (default "en-US")
        
        Returns:
            AudioResult with audio path and duration
        """
        try:
            # Sanitize text for TTS
            clean_text = self._sanitize_for_speech(text)
            
            # Configure synthesis input with prompt for style control
            synthesis_input = texttospeech.SynthesisInput(
                text=clean_text,
                prompt=prompt
            )
            
            # Voice selection with Gemini model
            voice_params = texttospeech.VoiceSelectionParams(
                language_code=language,
                name=voice,
                model_name=self.model_name
            )
            
            # Audio config - HIGH QUALITY settings
            audio_config = texttospeech.AudioConfig(
                audio_encoding=texttospeech.AudioEncoding.MP3,
                sample_rate_hertz=24000,  # 24kHz for high quality
                effects_profile_id=["headphone-class-device"]  # Optimized for headphones
            )
            
            # Perform synthesis
            response = self.client.synthesize_speech(
                input=synthesis_input,
                voice=voice_params,
                audio_config=audio_config
            )
            
            # Save audio
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, 'wb') as f:
                f.write(response.audio_content)
            
            # Get duration
            duration = self._get_audio_duration(output_path)
            
            return AudioResult(
                success=True,
                audio_path=output_path,
                duration=duration
            )
            
        except Exception as e:
            return AudioResult(
                success=False,
                error_message=str(e)
            )
    
    def _sanitize_for_speech(self, text: str) -> str:
        """
        Remove or replace symbols that TTS would read aloud or struggle with.
        """
        # Remove backticks (code formatting)
        text = text.replace('```', ' ')
        text = text.replace('`', '')
        
        # Remove markdown formatting symbols
        text = text.replace('**', '')  # Bold
        text = text.replace('__', '')  # Bold
        text = text.replace('*', '')   # Italic
        text = text.replace('_', ' ')  # Underscores
        
        # Remove other problematic symbols
        text = text.replace('#', '')   # Headers
        text = text.replace('>', '')   # Blockquotes
        text = text.replace('|', '')   # Tables
        text = text.replace('[', '')   # Links
        text = text.replace(']', '')   # Links
        text = text.replace('(', ', ')  # Parentheses
        text = text.replace(')', ', ')
        
        # Clean up code-like content
        text = re.sub(r'\{[^}]*\}', '', text)  # Remove {braces}
        text = re.sub(r'<[^>]*>', '', text)    # Remove <tags>
        
        # Clean up URLs
        text = re.sub(r'https?://\S+', 'a link', text)
        
        # Clean up file paths
        text = re.sub(r'[A-Za-z]:\\[\w\\]+', 'a file path', text)
        text = re.sub(r'/[\w/]+\.\w+', 'a file', text)
        
        # Clean up multiple spaces and newlines
        text = re.sub(r'\n+', '. ', text)
        text = re.sub(r'\s+', ' ', text)
        
        return text.strip()
    
    def _get_audio_duration(self, audio_path: Path) -> float:
        """Get audio duration using pydub or ffprobe."""
        try:
            from pydub import AudioSegment
            audio = AudioSegment.from_mp3(str(audio_path))
            return len(audio) / 1000.0  # Convert ms to seconds
        except Exception:
            pass
        
        try:
            import subprocess
            result = subprocess.run(
                [
                    "ffprobe",
                    "-v", "error",
                    "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1",
                    str(audio_path)
                ],
                capture_output=True,
                text=True,
                timeout=10
            )
            if result.returncode == 0:
                return float(result.stdout.strip())
        except Exception:
            pass
        
        return 0.0
    
    @classmethod
    def get_available_voices(cls) -> list[dict]:
        """Get list of available voices with metadata."""
        return [
            {"id": vid, **vdata}
            for vid, vdata in cls.VOICES.items()
        ]


# Singleton instance
_tts_service: Optional[GeminiTTSService] = None


def get_tts_service(model: str = "flash") -> GeminiTTSService:
    """Get or create the singleton TTS service.
    
    Args:
        model: "flash" (default), "pro", or "lite"
    """
    global _tts_service
    if _tts_service is None:
        _tts_service = GeminiTTSService(model=model)
    return _tts_service


# Voice style prompts for different narration styles - designed to sound human
VOICE_STYLE_PROMPTS = {
    "educational": (
        "You're explaining this to a friend who's curious and wants to learn. "
        "Be warm and approachable, not robotic or overly formal. "
        "Pause naturally between ideas. Vary your pace - slow down for important points, "
        "speed up slightly for transitions. Sound genuinely interested in what you're teaching."
    ),
    "excited": (
        "You're genuinely excited to share this! Let that enthusiasm come through naturally. "
        "Your energy should feel authentic, not forced or over-the-top. "
        "Emphasize the cool parts, use natural pauses for effect, "
        "and let your voice rise and fall with the content. Have fun with it!"
    ),
    "calm": (
        "Speak like you're having a quiet, thoughtful conversation. "
        "Take your time - there's no rush. Use a warm, gentle tone. "
        "Let pauses breathe naturally. Make the listener feel relaxed and comfortable, "
        "like they're learning from a patient mentor."
    ),
    "professional": (
        "Speak with quiet confidence, like an expert giving a presentation. "
        "Be clear and articulate, but not stiff. Sound knowledgeable but approachable. "
        "Use measured pacing with purposeful pauses. "
        "Project authority while remaining warm and engaging."
    ),
    "storytelling": (
        "You're telling a story that you find fascinating. "
        "Let your voice paint pictures - use expression, vary your pacing dramatically. "
        "Build tension, create moments of wonder. "
        "Make the listener lean in, curious about what comes next. Be captivating."
    ),
}


# Fallback for when Gemini TTS is not available
def synthesize_with_fallback(
    text: str,
    output_path: Path,
    voice: str = "Charon",
    voice_style: str = "educational",
    speaking_rate: float = 1.0  # Kept for backwards compatibility
) -> AudioResult:
    """
    Synthesize speech with Gemini TTS, with fallback to gTTS.
    
    Args:
        text: Text to synthesize
        output_path: Where to save audio
        voice: Gemini voice name (e.g., "Charon", "Kore")
        voice_style: Style of narration ("educational", "excited", "calm", "professional", "storytelling")
        speaking_rate: Not used by Gemini TTS (kept for backwards compatibility)
    """
    if TTS_AVAILABLE:
        try:
            # Get the prompt for the voice style
            prompt = VOICE_STYLE_PROMPTS.get(voice_style, VOICE_STYLE_PROMPTS["educational"])
            
            return get_tts_service().synthesize(
                text=text,
                output_path=output_path,
                voice=voice,
                prompt=prompt
            )
        except Exception as e:
            # Log the error and try Neural2 TTS fallback
            print(f"Gemini TTS failed: {e}, trying Neural2 TTS fallback...")
            
            # Try Neural2 voices (standard Cloud TTS - doesn't require Vertex AI)
            try:
                return _synthesize_neural2(text, output_path)
            except Exception as neural_error:
                print(f"Neural2 TTS also failed: {neural_error}, trying gTTS...")
    
    # Fallback to gTTS (free but lower quality)
    try:
        from gtts import gTTS
        
        # Sanitize text for gTTS
        clean_text = text.replace('`', '').replace('*', '').replace('#', '')
        
        tts = gTTS(text=clean_text, lang='en')
        output_path.parent.mkdir(parents=True, exist_ok=True)
        tts.save(str(output_path))
        
        # Get duration
        try:
            from pydub import AudioSegment
            audio = AudioSegment.from_mp3(str(output_path))
            duration = len(audio) / 1000.0
        except Exception:
            duration = len(text.split()) / 2.5  # Rough estimate
        
        return AudioResult(
            success=True,
            audio_path=output_path,
            duration=duration
        )
    except Exception as e:
        return AudioResult(
            success=False,
            error_message=f"TTS synthesis failed: {e}"
        )


def _synthesize_neural2(text: str, output_path: Path) -> AudioResult:
    """
    Fallback to Neural2 voices (standard Cloud TTS without Vertex AI).
    """
    client = texttospeech.TextToSpeechClient()
    
    # Sanitize text
    clean_text = text.replace('`', '').replace('*', '').replace('#', '')
    clean_text = clean_text.replace('**', '').replace('__', '')
    
    # Build SSML with pauses
    ssml = f"<speak>{clean_text}</speak>"
    synthesis_input = texttospeech.SynthesisInput(ssml=ssml)
    
    # Use Neural2 voice (works with standard Cloud TTS)
    voice_params = texttospeech.VoiceSelectionParams(
        language_code="en-US",
        name="en-US-Neural2-D"  # Good male narrator voice
    )
    
    audio_config = texttospeech.AudioConfig(
        audio_encoding=texttospeech.AudioEncoding.MP3,
        speaking_rate=1.0
    )
    
    response = client.synthesize_speech(
        input=synthesis_input,
        voice=voice_params,
        audio_config=audio_config
    )
    
    # Save audio
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'wb') as f:
        f.write(response.audio_content)
    
    # Get duration
    try:
        from pydub import AudioSegment
        audio = AudioSegment.from_mp3(str(output_path))
        duration = len(audio) / 1000.0
    except Exception:
        duration = len(text.split()) / 2.5
    
    return AudioResult(
        success=True,
        audio_path=output_path,
        duration=duration
    )
