"""Data models for job tracking and scene management."""

import uuid
from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional


class JobStatus(Enum):
    """Job processing status."""
    PENDING = "pending"
    ANALYZING = "analyzing"
    GENERATING_SCRIPT = "generating_script"
    GENERATING_MANIM = "generating_manim"
    RENDERING = "rendering"
    GENERATING_AUDIO = "generating_audio"
    COMPOSING = "composing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class FileContent:
    """Represents an uploaded file."""
    filename: str
    content: str
    language: Optional[str] = None
    size_bytes: int = 0
    
    def __post_init__(self):
        if not self.size_bytes:
            self.size_bytes = len(self.content.encode('utf-8'))
        if not self.language:
            self.language = self._detect_language()
    
    def _detect_language(self) -> str:
        """Detect programming language from extension."""
        ext_map = {
            '.py': 'python',
            '.js': 'javascript',
            '.ts': 'typescript',
            '.java': 'java',
            '.cpp': 'cpp',
            '.c': 'c',
            '.go': 'go',
            '.rs': 'rust',
            '.rb': 'ruby',
            '.php': 'php',
            '.cs': 'csharp',
            '.swift': 'swift',
            '.kt': 'kotlin',
            '.md': 'markdown',
            '.json': 'json',
            '.yaml': 'yaml',
            '.yml': 'yaml',
            '.xml': 'xml',
            '.html': 'html',
            '.css': 'css',
            '.txt': 'text',
            '.pdf': 'pdf',
        }
        ext = Path(self.filename).suffix.lower()
        return ext_map.get(ext, 'text')


@dataclass
class ContentAnalysis:
    """Result of content analysis."""
    key_concepts: list[str]
    structure: list[dict]  # [{title, description, estimated_duration}]
    visual_hints: list[str]
    complexity_score: int  # 1-10
    summary: str
    suggested_scenes: int


@dataclass
class SceneSpec:
    """Specification for a single scene."""
    scene_id: str
    title: str
    description: str
    script_text: str
    visual_hints: list[str]
    target_duration: float  # seconds
    scene_index: int
    
    # Generated content
    manim_code: Optional[str] = None
    audio_path: Optional[Path] = None
    video_path: Optional[Path] = None
    actual_duration: Optional[float] = None


@dataclass 
class TimedScript:
    """Script with timing information."""
    full_text: str
    scenes: list[SceneSpec]
    total_estimated_duration: float
    word_count: int


@dataclass
class Job:
    """Represents a video generation job."""
    job_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    status: JobStatus = JobStatus.PENDING
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    
    # Input
    files: list[FileContent] = field(default_factory=list)
    config: dict = field(default_factory=dict)
    
    # Processing state
    analysis: Optional[ContentAnalysis] = None
    script: Optional[TimedScript] = None
    scenes: list[SceneSpec] = field(default_factory=list)
    
    # Progress tracking
    current_scene: int = 0
    total_scenes: int = 0
    progress_percent: float = 0.0
    status_message: str = ""
    
    # Output
    output_path: Optional[Path] = None
    error_message: Optional[str] = None
    
    # Token tracking
    tokens_used: dict = field(default_factory=lambda: {
        "flash_input": 0,
        "flash_output": 0,
        "pro_input": 0,
        "pro_output": 0
    })
    
    def update_status(self, status: JobStatus, message: str = ""):
        """Update job status and timestamp."""
        self.status = status
        self.status_message = message
        self.updated_at = datetime.now()
    
    def update_progress(self, current: int, total: int, message: str = ""):
        """Update progress tracking."""
        self.current_scene = current
        self.total_scenes = total
        self.progress_percent = (current / total * 100) if total > 0 else 0
        if message:
            self.status_message = message
        self.updated_at = datetime.now()
    
    def to_dict(self) -> dict:
        """Convert job to dictionary for API response."""
        return {
            "job_id": self.job_id,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "progress": {
                "current_scene": self.current_scene,
                "total_scenes": self.total_scenes,
                "percent": round(self.progress_percent, 1),
                "message": self.status_message
            },
            "output_path": str(self.output_path) if self.output_path else None,
            "error": self.error_message,
            "tokens_used": self.tokens_used
        }


# In-memory job storage (for simplicity - could be replaced with Redis/DB)
_jobs: dict[str, Job] = {}


def create_job(files: list[FileContent], config: dict) -> Job:
    """Create and store a new job."""
    job = Job(files=files, config=config)
    _jobs[job.job_id] = job
    return job


def get_job(job_id: str) -> Optional[Job]:
    """Retrieve a job by ID."""
    return _jobs.get(job_id)


def update_job(job: Job) -> None:
    """Update a job in storage."""
    _jobs[job.job_id] = job


def delete_job(job_id: str) -> bool:
    """Delete a job from storage."""
    if job_id in _jobs:
        del _jobs[job_id]
        return True
    return False
