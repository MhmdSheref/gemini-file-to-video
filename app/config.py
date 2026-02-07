"""Configuration management for AI Video Generator."""

import os
from pathlib import Path
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


@dataclass
class Config:
    """Application configuration."""
    
    # API Keys
    GEMINI_API_KEY: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    GOOGLE_APPLICATION_CREDENTIALS: str = field(
        default_factory=lambda: os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "")
    )
    
    # Directories
    BASE_DIR: Path = field(default_factory=lambda: Path(__file__).parent.parent)
    OUTPUT_DIR: Path = field(default=None)
    TEMP_DIR: Path = field(default=None)
    
    # File limits
    MAX_FILE_SIZE: int = 10_000_000  # 10MB
    MAX_FILES: int = 20
    
    # Gemini models (using latest Gemini 3 preview)
    GEMINI_PRO_MODEL: str = "gemini-3-pro-preview"
    GEMINI_FLASH_MODEL: str = "gemini-3-flash-preview"
    
    # Token limits
    MAX_CONTEXT_TOKENS: int = 100_000
    MAX_OUTPUT_TOKENS: int = 8_000
    
    # Video settings
    DEFAULT_FPS: int = 30
    DEFAULT_QUALITY: str = "medium"  # low, medium, high
    MAX_VIDEO_DURATION: int = 600  # 10 minutes
    
    # TTS settings
    DEFAULT_VOICE: str = "Callirrhoe"
    DEFAULT_SPEAKING_RATE: float = 1.0
    
    def __post_init__(self):
        """Initialize computed paths."""
        if self.OUTPUT_DIR is None:
            self.OUTPUT_DIR = self.BASE_DIR / "output"
        if self.TEMP_DIR is None:
            self.TEMP_DIR = self.BASE_DIR / "temp"
        
        # Ensure directories exist
        self.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        self.TEMP_DIR.mkdir(parents=True, exist_ok=True)
    
    def validate(self) -> list[str]:
        """Validate configuration and return list of errors."""
        errors = []
        
        if not self.GEMINI_API_KEY:
            errors.append("GEMINI_API_KEY is not set")
        
        return errors


# Global config instance
config = Config()
