"""
Logging utility for the AI Video Generator.

Provides structured logging for:
- Manim code generation and errors
- TTS synthesis attempts
- Render failures and retries
"""

import logging
import json
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any

from app.config import config


# Create logs directory
LOGS_DIR = Path(config.BASE_DIR) / "logs"
LOGS_DIR.mkdir(exist_ok=True)

# Configure main logger
logger = logging.getLogger("video_generator")
logger.setLevel(logging.DEBUG)

# File handler for all logs
file_handler = logging.FileHandler(
    LOGS_DIR / "generation.log",
    encoding="utf-8"
)
file_handler.setLevel(logging.DEBUG)
file_handler.setFormatter(logging.Formatter(
    '%(asctime)s | %(levelname)s | %(message)s'
))
logger.addHandler(file_handler)

# Console handler for warnings and above
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.WARNING)
console_handler.setFormatter(logging.Formatter(
    '%(levelname)s: %(message)s'
))
logger.addHandler(console_handler)


def log_manim_error(
    job_id: str,
    scene_index: int,
    attempt: int,
    error_message: str,
    manim_code: str,
    scene_description: str = ""
) -> None:
    """
    Log a Manim render error with the full code for debugging.
    
    Creates a detailed log entry that can be used to improve prompts.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Save detailed error report to separate file
    error_file = LOGS_DIR / f"manim_error_{job_id}_{scene_index}_{timestamp}.json"
    
    error_report = {
        "timestamp": datetime.now().isoformat(),
        "job_id": job_id,
        "scene_index": scene_index,
        "attempt": attempt,
        "scene_description": scene_description,
        "error_message": error_message,
        "manim_code": manim_code,
    }
    
    with open(error_file, "w", encoding="utf-8") as f:
        json.dump(error_report, f, indent=2)
    
    # Also log summary to main log
    logger.error(
        f"Manim error | Job: {job_id} | Scene: {scene_index} | Attempt: {attempt} | "
        f"Error file: {error_file.name}"
    )
    

def log_manim_fix_attempt(
    job_id: str,
    scene_index: int,
    original_code: str,
    fixed_code: str,
    error_that_triggered_fix: str
) -> None:
    """Log when AI attempts to fix code."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    fix_file = LOGS_DIR / f"manim_fix_{job_id}_{scene_index}_{timestamp}.json"
    
    fix_report = {
        "timestamp": datetime.now().isoformat(),
        "job_id": job_id,
        "scene_index": scene_index,
        "original_code": original_code,
        "fixed_code": fixed_code,
        "error_that_triggered_fix": error_that_triggered_fix,
    }
    
    with open(fix_file, "w", encoding="utf-8") as f:
        json.dump(fix_report, f, indent=2)
    
    logger.info(f"AI fix attempt | Job: {job_id} | Scene: {scene_index} | Fix file: {fix_file.name}")


def log_manim_success(
    job_id: str,
    scene_index: int,
    attempt: int,
    manim_code: str
) -> None:
    """Log successful render for reference."""
    if attempt > 0:
        # Only log if it took retries (interesting case)
        logger.info(
            f"Manim success after retry | Job: {job_id} | Scene: {scene_index} | "
            f"Succeeded on attempt: {attempt + 1}"
        )


def log_tts_fallback(
    job_id: str,
    scene_index: int,
    primary_method: str,
    fallback_method: str,
    error: str
) -> None:
    """Log when TTS falls back to alternative method."""
    logger.warning(
        f"TTS fallback | Job: {job_id} | Scene: {scene_index} | "
        f"{primary_method} -> {fallback_method} | Error: {error[:200]}"
    )


def get_recent_errors(limit: int = 10) -> list:
    """Get recent error files for analysis."""
    error_files = sorted(
        LOGS_DIR.glob("manim_error_*.json"),
        key=lambda x: x.stat().st_mtime,
        reverse=True
    )[:limit]
    
    errors = []
    for f in error_files:
        with open(f, "r", encoding="utf-8") as file:
            errors.append(json.load(file))
    
    return errors


def log_multimodal_interaction(
    job_id: str,
    media_files: list,
    prompt: str,
    response_text: str,
    model: str,
    input_tokens: int = 0,
    output_tokens: int = 0
) -> None:
    """
    Log multimodal API interaction for debugging image analysis issues.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    log_file = LOGS_DIR / f"multimodal_{job_id}_{timestamp}.json"
    
    # Prepare media info (without full data to keep log size reasonable)
    media_info = []
    for m in media_files:
        media_info.append({
            "filename": m.get("filename", "unknown"),
            "mime_type": m.get("mime_type", "unknown"),
            "size_bytes": len(m.get("data", b"")),
            "header_bytes": str(m.get("data", b"")[:20])
        })
    
    log_entry = {
        "timestamp": datetime.now().isoformat(),
        "job_id": job_id,
        "model": model,
        "media_files": media_info,
        "prompt": prompt,
        "response_text": response_text,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens
    }
    
    with open(log_file, "w", encoding="utf-8") as f:
        json.dump(log_entry, f, indent=2)
    
    logger.info(f"Multimodal interaction | Job: {job_id} | Files: {len(media_files)} | Log: {log_file.name}")

