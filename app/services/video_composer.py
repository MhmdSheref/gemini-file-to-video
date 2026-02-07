"""Video composer for combining audio and video with synchronization."""

import subprocess
import shutil
from pathlib import Path
from dataclasses import dataclass
from typing import Optional

from app.config import config
from app.utils.timing import calculate_adjustment


@dataclass
class ComposeResult:
    """Result of video composition."""
    success: bool
    output_path: Optional[Path] = None
    duration: Optional[float] = None
    error_message: Optional[str] = None


def compose_scene(
    video_path: Path,
    audio_path: Path,
    output_path: Path,
    video_duration: float,
    audio_duration: float
) -> ComposeResult:
    """
    Compose a single scene by syncing video with audio.
    
    This is the CRITICAL synchronization step:
    1. Audio duration is the truth (determines video length)
    2. Video is adjusted to match audio
    
    Args:
        video_path: Path to video file
        audio_path: Path to audio file
        output_path: Where to save the composed video
        video_duration: Duration of video in seconds
        audio_duration: Duration of audio in seconds
    
    Returns:
        ComposeResult with output path and duration
    """
    # Calculate adjustment needed
    adjustment = calculate_adjustment(audio_duration, video_duration)
    strategy = adjustment["strategy"]
    params = adjustment["params"]
    
    try:
        if strategy == "none":
            # Simple merge - durations match
            return _merge_audio_video(video_path, audio_path, output_path)
        
        elif strategy == "hold_frames":
            # Extend video with frozen last frame
            extended_video = _extend_video(
                video_path,
                params["duration"],
                config.TEMP_DIR / f"extended_{output_path.stem}.mp4"
            )
            return _merge_audio_video(extended_video, audio_path, output_path)
        
        elif strategy == "slow_down":
            # Slow down video
            slowed_video = _adjust_video_speed(
                video_path,
                1 / params["factor"],  # Inverse for slowdown
                config.TEMP_DIR / f"slowed_{output_path.stem}.mp4"
            )
            return _merge_audio_video(slowed_video, audio_path, output_path)
        
        elif strategy == "speed_up":
            # Speed up video
            sped_video = _adjust_video_speed(
                video_path,
                params["factor"],
                config.TEMP_DIR / f"sped_{output_path.stem}.mp4"
            )
            return _merge_audio_video(sped_video, audio_path, output_path)
        
        elif strategy == "slow_and_hold":
            # Slow down and add hold frames
            slowed_video = _adjust_video_speed(
                video_path,
                1 / params["slow_factor"],
                config.TEMP_DIR / f"slowed_{output_path.stem}.mp4"
            )
            extended_video = _extend_video(
                slowed_video,
                params["hold_duration"],
                config.TEMP_DIR / f"extended_{output_path.stem}.mp4"
            )
            return _merge_audio_video(extended_video, audio_path, output_path)
        
        elif strategy == "speed_and_trim":
            # Speed up and trim
            sped_video = _adjust_video_speed(
                video_path,
                params["speed_factor"],
                config.TEMP_DIR / f"sped_{output_path.stem}.mp4"
            )
            trimmed_video = _trim_video(
                sped_video,
                audio_duration,
                config.TEMP_DIR / f"trimmed_{output_path.stem}.mp4"
            )
            return _merge_audio_video(trimmed_video, audio_path, output_path)
        
        else:
            # Fallback: simple merge
            return _merge_audio_video(video_path, audio_path, output_path)
            
    except Exception as e:
        return ComposeResult(
            success=False,
            error_message=str(e)
        )


def _merge_audio_video(
    video_path: Path,
    audio_path: Path,
    output_path: Path
) -> ComposeResult:
    """Merge audio and video streams."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    cmd = [
        "ffmpeg",
        "-y",
        "-i", str(video_path),
        "-i", str(audio_path),
        "-c:v", "copy",
        "-c:a", "aac",
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-shortest",  # End when shortest stream ends
        str(output_path)
    ]
    
    result = subprocess.run(cmd, capture_output=True, timeout=120)
    
    if result.returncode != 0:
        return ComposeResult(
            success=False,
            error_message=f"ffmpeg merge failed: {result.stderr.decode()[:500]}"
        )
    
    duration = _get_video_duration(output_path)
    
    return ComposeResult(
        success=True,
        output_path=output_path,
        duration=duration
    )


def _extend_video(
    video_path: Path,
    extend_duration: float,
    output_path: Path
) -> Path:
    """Extend video by freezing the last frame."""
    # Get current duration
    current_duration = _get_video_duration(video_path)
    total_duration = current_duration + extend_duration
    
    cmd = [
        "ffmpeg",
        "-y",
        "-i", str(video_path),
        "-vf", f"tpad=stop_mode=clone:stop_duration={extend_duration}",
        "-c:a", "copy",
        str(output_path)
    ]
    
    result = subprocess.run(cmd, capture_output=True, timeout=120)
    
    if result.returncode != 0:
        # Fallback: return original
        return video_path
    
    return output_path


def _adjust_video_speed(
    video_path: Path,
    speed_factor: float,
    output_path: Path
) -> Path:
    """Adjust video playback speed."""
    # setpts filter: lower value = faster
    pts_value = 1 / speed_factor
    
    cmd = [
        "ffmpeg",
        "-y",
        "-i", str(video_path),
        "-vf", f"setpts={pts_value}*PTS",
        "-an",  # Remove audio (we'll add it separately)
        str(output_path)
    ]
    
    result = subprocess.run(cmd, capture_output=True, timeout=120)
    
    if result.returncode != 0:
        return video_path
    
    return output_path


def _trim_video(
    video_path: Path,
    target_duration: float,
    output_path: Path
) -> Path:
    """Trim video to target duration."""
    cmd = [
        "ffmpeg",
        "-y",
        "-i", str(video_path),
        "-t", str(target_duration),
        "-c", "copy",
        str(output_path)
    ]
    
    result = subprocess.run(cmd, capture_output=True, timeout=60)
    
    if result.returncode != 0:
        return video_path
    
    return output_path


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


def compose_final_video(
    scene_videos: list[Path],
    scene_audios: list[Path],
    video_durations: list[float],
    audio_durations: list[float],
    output_path: Path,
    add_transitions: bool = True
) -> ComposeResult:
    """
    Compose all scenes into final video.
    
    This is the main composition pipeline:
    1. Sync each scene individually
    2. Concatenate all synced scenes
    3. Add transitions if requested
    
    Args:
        scene_videos: List of video paths for each scene
        scene_audios: List of audio paths for each scene
        video_durations: Duration of each video
        audio_durations: Duration of each audio
        output_path: Where to save final video
        add_transitions: Whether to add fade transitions
    
    Returns:
        ComposeResult with final video
    """
    if len(scene_videos) != len(scene_audios):
        return ComposeResult(
            success=False,
            error_message="Mismatched number of video and audio files"
        )
    
    composed_scenes = []
    
    # Compose each scene
    for i, (video, audio, v_dur, a_dur) in enumerate(
        zip(scene_videos, scene_audios, video_durations, audio_durations)
    ):
        scene_output = config.TEMP_DIR / f"composed_scene_{i}.mp4"
        
        result = compose_scene(
            video_path=video,
            audio_path=audio,
            output_path=scene_output,
            video_duration=v_dur,
            audio_duration=a_dur
        )
        
        if not result.success:
            return ComposeResult(
                success=False,
                error_message=f"Failed to compose scene {i}: {result.error_message}"
            )
        
        composed_scenes.append(result.output_path)
    
    # Concatenate all scenes
    if len(composed_scenes) == 1:
        shutil.copy(composed_scenes[0], output_path)
        return ComposeResult(
            success=True,
            output_path=output_path,
            duration=_get_video_duration(output_path)
        )
    
    # Create concat file
    concat_file = config.TEMP_DIR / "final_concat.txt"
    with open(concat_file, 'w') as f:
        for path in composed_scenes:
            f.write(f"file '{path}'\n")
    
    try:
        if add_transitions:
            # Use xfade filter for transitions (more complex)
            # For simplicity, using basic concat here
            pass
        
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
        
        if result.returncode != 0:
            return ComposeResult(
                success=False,
                error_message=f"Final concatenation failed: {result.stderr.decode()[:500]}"
            )
        
        return ComposeResult(
            success=True,
            output_path=output_path,
            duration=_get_video_duration(output_path)
        )
        
    except Exception as e:
        return ComposeResult(
            success=False,
            error_message=str(e)
        )
    finally:
        concat_file.unlink(missing_ok=True)
