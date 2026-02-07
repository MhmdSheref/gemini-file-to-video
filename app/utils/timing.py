"""Timing calculation utilities for audio/video sync."""

import re
from dataclasses import dataclass
from typing import Optional


# Average words per minute for different speaking rates
WPM_BY_RATE = {
    0.5: 75,
    0.75: 112,
    1.0: 150,
    1.25: 188,
    1.5: 225,
    1.75: 262,
    2.0: 300
}


@dataclass
class TimingSpec:
    """Timing specification for a segment."""
    target_duration: float  # seconds
    actual_audio_duration: Optional[float] = None
    actual_video_duration: Optional[float] = None
    adjustment_needed: float = 0.0  # positive = need to extend, negative = need to trim
    
    @property
    def is_synced(self) -> bool:
        """Check if audio and video are within acceptable sync tolerance."""
        if self.actual_audio_duration is None or self.actual_video_duration is None:
            return False
        return abs(self.actual_audio_duration - self.actual_video_duration) < 0.5


def estimate_speech_duration(text: str, speaking_rate: float = 1.0) -> float:
    """
    Estimate how long it takes to speak the given text.
    
    Args:
        text: The text to speak
        speaking_rate: TTS speaking rate (0.5 to 2.0)
    
    Returns:
        Estimated duration in seconds
    """
    # Clean text and count words
    clean_text = re.sub(r'[^\w\s]', '', text)
    word_count = len(clean_text.split())
    
    # Get WPM for the speaking rate (interpolate if needed)
    if speaking_rate in WPM_BY_RATE:
        wpm = WPM_BY_RATE[speaking_rate]
    else:
        # Linear interpolation
        rates = sorted(WPM_BY_RATE.keys())
        for i in range(len(rates) - 1):
            if rates[i] <= speaking_rate <= rates[i + 1]:
                ratio = (speaking_rate - rates[i]) / (rates[i + 1] - rates[i])
                wpm = WPM_BY_RATE[rates[i]] + ratio * (
                    WPM_BY_RATE[rates[i + 1]] - WPM_BY_RATE[rates[i]]
                )
                break
        else:
            wpm = 150  # Default
    
    duration = (word_count / wpm) * 60
    
    # Add time for pauses (approximate)
    pause_count = text.count('.') + text.count('!') + text.count('?')
    duration += pause_count * 0.3  # 300ms per sentence break
    
    return max(duration, 1.0)  # Minimum 1 second


def calculate_scene_timing(scripts: list[str], speaking_rate: float = 1.0) -> list[float]:
    """
    Calculate target durations for each scene based on script.
    
    Args:
        scripts: List of script texts, one per scene
        speaking_rate: TTS speaking rate
    
    Returns:
        List of target durations in seconds
    """
    return [estimate_speech_duration(script, speaking_rate) for script in scripts]


def calculate_adjustment(
    audio_duration: float,
    video_duration: float,
    max_speedup: float = 1.2,
    max_slowdown: float = 0.8
) -> dict:
    """
    Calculate how to adjust video to match audio duration.
    
    Returns:
        Dictionary with adjustment strategy and parameters
    """
    diff = audio_duration - video_duration
    
    if abs(diff) < 0.5:
        # Within tolerance, no adjustment needed
        return {"strategy": "none", "params": {}}
    
    if diff > 0:
        # Audio is longer - need to extend video
        if diff < 2.0:
            # Small difference - add hold frames
            return {
                "strategy": "hold_frames",
                "params": {"duration": diff}
            }
        else:
            # Larger difference - slow down video
            slowdown_factor = audio_duration / video_duration
            if slowdown_factor >= max_slowdown:
                return {
                    "strategy": "slow_down",
                    "params": {"factor": slowdown_factor}
                }
            else:
                # Need to both slow down and hold
                return {
                    "strategy": "slow_and_hold",
                    "params": {
                        "slow_factor": max_slowdown,
                        "hold_duration": audio_duration - (video_duration / max_slowdown)
                    }
                }
    else:
        # Video is longer - need to speed up or trim
        speedup_factor = video_duration / audio_duration
        if speedup_factor <= max_speedup:
            return {
                "strategy": "speed_up",
                "params": {"factor": speedup_factor}
            }
        else:
            # Need to both speed up and trim
            return {
                "strategy": "speed_and_trim",
                "params": {
                    "speed_factor": max_speedup,
                    "trim_duration": video_duration / max_speedup - audio_duration
                }
            }


def format_timestamp(seconds: float) -> str:
    """Format seconds as MM:SS or HH:MM:SS."""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def parse_timing_markers(script: str) -> list[tuple[float, str]]:
    """
    Parse timing markers from script text.
    
    Format: [MM:SS] or [HH:MM:SS] at start of lines
    
    Returns:
        List of (timestamp_seconds, following_text) tuples
    """
    pattern = r'\[(\d{1,2}):(\d{2})(?::(\d{2}))?\]\s*(.*)'
    markers = []
    
    for line in script.split('\n'):
        match = re.match(pattern, line)
        if match:
            if match.group(3):  # HH:MM:SS format
                seconds = (
                    int(match.group(1)) * 3600 +
                    int(match.group(2)) * 60 +
                    int(match.group(3))
                )
            else:  # MM:SS format
                seconds = int(match.group(1)) * 60 + int(match.group(2))
            markers.append((seconds, match.group(4)))
    
    return markers
