"""Manim renderer for executing generated animation code."""

import subprocess
import tempfile
import shutil
from pathlib import Path
from dataclasses import dataclass
from typing import Optional
import re

from app.config import config


@dataclass
class RenderResult:
    """Result of rendering a Manim scene."""
    success: bool
    video_path: Optional[Path] = None
    duration: Optional[float] = None
    error_message: Optional[str] = None
    stdout: str = ""
    stderr: str = ""


def render_scene(
    manim_code: str,
    scene_id: str,
    quality: str = "medium",
    fps: int = 30,
    timeout: int = 120
) -> RenderResult:
    """
    Render Manim code in an isolated environment.
    
    Args:
        manim_code: Complete Python code with Manim scene
        scene_id: Unique identifier for the scene
        quality: "low", "medium", or "high"
        fps: Frames per second
        timeout: Maximum render time in seconds
    
    Returns:
        RenderResult with video path and metadata
    """
    # Create temp directory for this render
    temp_dir = config.TEMP_DIR / f"manim_{scene_id}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    
    # Write code to temp file
    code_file = temp_dir / "scene.py"
    code_file.write_text(manim_code, encoding='utf-8')
    
    # Extract scene class name
    scene_name = _extract_scene_name(manim_code)
    if not scene_name:
        return RenderResult(
            success=False,
            error_message="Could not find Scene class in code"
        )
    
    # Build Manim command
    quality_flags = {
        "low": "-ql",      # 480p
        "medium": "-qm",   # 720p
        "high": "-qh"      # 1080p
    }
    
    cmd = [
        "manim",
        "render",
        quality_flags.get(quality, "-qm"),
        "--fps", str(fps),
        "--format", "mp4",
        "-o", f"{scene_id}.mp4",
        str(code_file),
        scene_name
    ]
    
    try:
        # Run Manim with timeout
        result = subprocess.run(
            cmd,
            cwd=str(temp_dir),
            capture_output=True,
            text=True,
            timeout=timeout
        )
        
        if result.returncode != 0:
            return RenderResult(
                success=False,
                error_message=f"Manim render failed: {result.stderr[:2000]}",
                stdout=result.stdout,
                stderr=result.stderr
            )
        
        # Find output video
        video_path = _find_output_video(temp_dir, scene_id)
        
        if not video_path:
            return RenderResult(
                success=False,
                error_message="Render completed but video file not found",
                stdout=result.stdout,
                stderr=result.stderr
            )
        
        # Move to output directory
        output_path = config.OUTPUT_DIR / f"{scene_id}.mp4"
        shutil.move(str(video_path), str(output_path))
        
        # Get video duration
        duration = _get_video_duration(output_path)
        
        return RenderResult(
            success=True,
            video_path=output_path,
            duration=duration,
            stdout=result.stdout,
            stderr=result.stderr
        )
        
    except subprocess.TimeoutExpired:
        return RenderResult(
            success=False,
            error_message=f"Render timed out after {timeout} seconds"
        )
    except Exception as e:
        return RenderResult(
            success=False,
            error_message=f"Render error: {str(e)}"
        )
    finally:
        # Cleanup temp directory
        try:
            shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception:
            pass


def _extract_scene_name(code: str) -> Optional[str]:
    """Extract the Scene class name from Manim code."""
    # Look for class definitions that inherit from Scene
    pattern = r'class\s+(\w+)\s*\(\s*\w*Scene\w*\s*\)'
    matches = re.findall(pattern, code)
    
    if matches:
        return matches[0]
    
    # Fallback: look for any class inheriting from Scene
    pattern = r'class\s+(\w+)\s*\('
    matches = re.findall(pattern, code)
    
    return matches[0] if matches else None


def _find_output_video(temp_dir: Path, scene_id: str) -> Optional[Path]:
    """Find the rendered video file in Manim's output structure."""
    # Manim creates media/videos/<filename>/<quality>/<scene>.mp4
    media_dir = temp_dir / "media" / "videos"
    
    if not media_dir.exists():
        return None
    
    # Search for the mp4 file
    for mp4_file in media_dir.rglob("*.mp4"):
        return mp4_file
    
    # Also check direct output
    direct_output = temp_dir / f"{scene_id}.mp4"
    if direct_output.exists():
        return direct_output
    
    return None


def _get_video_duration(video_path: Path) -> float:
    """Get video duration using ffprobe."""
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(video_path)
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


def validate_manim_code(code: str) -> tuple[bool, str]:
    """
    Validate Manim code without rendering.
    
    Returns:
        (is_valid, error_message)
    """
    # Check for required imports
    if "from manim import" not in code:
        return False, "Missing 'from manim import' statement"
    
    # Check for Scene class
    if not _extract_scene_name(code):
        return False, "No Scene class found"
    
    # Check for construct method
    if "def construct(self)" not in code:
        return False, "No construct method found"
    
    # Try to compile the code
    try:
        compile(code, "<manim_scene>", "exec")
    except SyntaxError as e:
        return False, f"Syntax error: {e}"
    
    return True, ""


def create_combined_video(
    video_paths: list[Path],
    output_path: Path,
    transition_duration: float = 0.5
) -> bool:
    """
    Combine multiple video segments into one with transitions.
    
    Args:
        video_paths: List of video file paths
        output_path: Output file path
        transition_duration: Duration of fade transitions
    
    Returns:
        True if successful
    """
    if not video_paths:
        return False
    
    if len(video_paths) == 1:
        shutil.copy(video_paths[0], output_path)
        return True
    
    # Create concat file
    concat_file = config.TEMP_DIR / "concat_list.txt"
    with open(concat_file, 'w') as f:
        for path in video_paths:
            f.write(f"file '{path}'\n")
    
    try:
        # Simple concatenation (can add transitions with more complex ffmpeg)
        cmd = [
            "ffmpeg",
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_file),
            "-c", "copy",
            str(output_path)
        ]
        
        result = subprocess.run(cmd, capture_output=True, timeout=300)
        return result.returncode == 0
        
    except Exception:
        return False
    finally:
        concat_file.unlink(missing_ok=True)
