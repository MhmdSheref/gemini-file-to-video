"""Main orchestrator for video generation pipeline."""

import traceback
from pathlib import Path
from typing import Optional

from app.config import config
from app.models.job import (
    Job, JobStatus, SceneSpec,
    get_job, update_job
)
from app.services.content_analyzer import analyze_content
from app.services.script_generator import generate_script
from app.services.manim_renderer import render_scene, validate_manim_code
from app.services.tts_service import synthesize_with_fallback
from app.services.video_composer import compose_final_video


def run_video_generation(job_id: str) -> None:
    """
    Main orchestration function for video generation.
    
    This coordinates all stages of the pipeline:
    1. Content Analysis (Flash)
    2. Script Generation (Flash)
    3. Audio Generation (TTS) - FIRST to get actual durations
    4. Manim Code Generation (Pro) - with target durations from audio
    5. Manim Rendering
    6. Audio/Video Synchronization
    7. Final Composition
    
    Args:
        job_id: ID of the job to process
    """
    job = get_job(job_id)
    if not job:
        return
    
    try:
        # Stage 1: Content Analysis
        _update_job(job, JobStatus.ANALYZING, "Analyzing content...")
        
        native_files = job.config.get("native_files", [])
        print(f"🔍 DEBUG orchestrator: native_files count = {len(native_files) if native_files else 0}")
        
        analysis = analyze_content(
            files=job.files,
            detail_level=job.config.get("detail_level", "medium"),
            max_duration=job.config.get("max_duration", 300),
            native_files=native_files
        )
        job.analysis = analysis
        job.total_scenes = analysis.suggested_scenes
        update_job(job)
        
        # Stage 2: Script Generation
        _update_job(job, JobStatus.GENERATING_SCRIPT, "Generating narration script...")
        
        script = generate_script(
            analysis=analysis,
            target_duration=job.config.get("max_duration", 180),
            detail_level=job.config.get("detail_level", "medium"),
            speaking_rate=job.config.get("speaking_rate", 1.0)
        )
        job.script = script
        job.scenes = script.scenes
        update_job(job)
        
        # Stage 3: Audio Generation (FIRST - to get actual durations)
        _update_job(job, JobStatus.GENERATING_AUDIO, "Generating voiceover...")
        
        audio_paths = []
        audio_durations = []
        
        for i, scene in enumerate(job.scenes):
            job.update_progress(i + 1, len(job.scenes) * 2, f"Generating audio for scene {i + 1}...")
            update_job(job)
            
            audio_path = config.TEMP_DIR / f"{job_id}_audio_{i}.mp3"
            result = synthesize_with_fallback(
                text=scene.script_text,
                output_path=audio_path,
                voice=job.config.get("voice", "Charon"),
                voice_style=job.config.get("voice_style", "educational")
            )
            
            if result.success:
                scene.audio_path = result.audio_path
                scene.actual_duration = result.duration
                audio_paths.append(result.audio_path)
                audio_durations.append(result.duration)
            else:
                raise RuntimeError(f"Audio generation failed for scene {i}: {result.error_message}")
        
        # Stage 4: Manim Code Generation - ALL SCENES IN ONE CALL
        _update_job(job, JobStatus.GENERATING_MANIM, "Generating all animations...")
        
        # Update scene durations based on audio
        for scene in job.scenes:
            if scene.actual_duration:
                scene.target_duration = scene.actual_duration
        
        # Import the new function
        from app.services.manim_generator import generate_all_scenes, extract_scene_classes
        
        # Get source content for context
        source_content = ""
        for file_info in job.files:
            if file_info.content:
                source_content += f"\n\n--- {file_info.filename} ---\n{file_info.content[:2000]}"
        
        # Generate ALL scenes in one API call
        try:
            full_manim_code = generate_all_scenes(
                scenes=job.scenes,
                analysis=analysis,
                source_content=source_content[:8000]
            )
            
            # Extract individual scene classes
            scene_codes = extract_scene_classes(full_manim_code, len(job.scenes))
            
            # Assign code to scenes
            for i, scene in enumerate(job.scenes):
                if i < len(scene_codes):
                    # Validate code
                    is_valid, error = validate_manim_code(scene_codes[i])
                    if is_valid:
                        scene.manim_code = scene_codes[i]
                    else:
                        # Try AI fix before falling back
                        from app.services.manim_generator import fix_manim_code
                        try:
                            fixed = fix_manim_code(
                                original_code=scene_codes[i],
                                error_message=error or "Validation failed",
                                scene_description=f"{scene.title}: {scene.description}"
                            )
                            scene.manim_code = fixed
                        except Exception:
                            # Keep original code - will be fixed during render phase
                            scene.manim_code = scene_codes[i]
                else:
                    # Not enough scenes generated - generate individual scene
                    from app.services.manim_generator import generate_manim_code
                    try:
                        manim_code = generate_manim_code(
                            scene=scene,
                            analysis=analysis,
                            context=source_content[:2000]
                        )
                        scene.manim_code = manim_code
                    except Exception:
                        # Create a placeholder that AI can fix during render
                        scene.manim_code = f'''from manim import *
import numpy as np

class Scene{i+1}(Scene):
    def construct(self):
        title = Text("{scene.title[:40]}", font_size=36)
        self.play(Write(title))
        self.wait(2)
'''
                    
        except Exception as e:
            # Fallback: generate each scene individually with AI
            from app.services.manim_generator import generate_manim_code
            for scene in job.scenes:
                try:
                    manim_code = generate_manim_code(
                        scene=scene,
                        analysis=analysis,
                        context=source_content[:2000]
                    )
                    is_valid, error = validate_manim_code(manim_code)
                    if is_valid:
                        scene.manim_code = manim_code
                    else:
                        # Try AI fix
                        from app.services.manim_generator import fix_manim_code
                        try:
                            fixed = fix_manim_code(
                                original_code=manim_code,
                                error_message=error or "Validation failed",
                                scene_description=f"{scene.title}: {scene.description}"
                            )
                            scene.manim_code = fixed
                        except Exception:
                            scene.manim_code = manim_code
                except Exception:
                    # Minimal placeholder for render-time AI fix
                    scene.manim_code = f'''from manim import *

class Scene(Scene):
    def construct(self):
        self.play(Write(Text("{scene.title[:30]}")))
        self.wait(1)
'''
        
        update_job(job)
        
        # Stage 5: Render Manim Scenes
        _update_job(job, JobStatus.RENDERING, "Rendering animations...")
        
        video_paths = []
        video_durations = []
        
        # Import fix function for retries
        from app.services.manim_generator import fix_manim_code
        from app.utils.logging_utils import (
            log_manim_error, log_manim_fix_attempt, log_manim_success
        )
        
        MAX_RETRIES = 2  # Allow 2 retry attempts per scene
        
        for i, scene in enumerate(job.scenes):
            job.update_progress(i + 1, len(job.scenes), f"Rendering scene {i + 1}...")
            update_job(job)
            
            current_code = scene.manim_code
            last_error = None
            
            for attempt in range(MAX_RETRIES + 1):
                result = render_scene(
                    manim_code=current_code,
                    scene_id=f"{job_id}_scene_{i}_attempt_{attempt}",
                    quality=config.DEFAULT_QUALITY,
                    fps=config.DEFAULT_FPS
                )
                
                if result.success:
                    scene.video_path = result.video_path
                    scene.manim_code = current_code  # Update with working code
                    video_paths.append(result.video_path)
                    video_durations.append(result.duration or scene.target_duration)
                    
                    # Log success (especially if it took retries)
                    log_manim_success(job_id, i, attempt, current_code)
                    break
                else:
                    last_error = result.error_message
                    
                    # Log the error with full code
                    log_manim_error(
                        job_id=job_id,
                        scene_index=i,
                        attempt=attempt,
                        error_message=last_error,
                        manim_code=current_code,
                        scene_description=f"{scene.title}: {scene.description}"
                    )
                    
                    if attempt < MAX_RETRIES:
                        # Try to fix the code with AI
                        job.update_progress(
                            i + 1, len(job.scenes), 
                            f"Scene {i + 1} failed, AI fixing (attempt {attempt + 2}/{MAX_RETRIES + 1})..."
                        )
                        update_job(job)
                        
                        try:
                            fixed_code = fix_manim_code(
                                original_code=current_code,
                                error_message=last_error,
                                scene_description=f"{scene.title}: {scene.description}"
                            )
                            
                            # Log the fix attempt
                            log_manim_fix_attempt(
                                job_id=job_id,
                                scene_index=i,
                                original_code=current_code,
                                fixed_code=fixed_code,
                                error_that_triggered_fix=last_error
                            )
                            
                            current_code = fixed_code
                        except Exception as fix_error:
                            print(f"Failed to fix code: {fix_error}")
                            # Try one more AI generation with the error context
                            try:
                                from app.services.manim_generator import generate_manim_code
                                current_code = generate_manim_code(
                                    scene=scene,
                                    analysis=job.analysis,
                                    context=f"Previous attempt failed with: {last_error[:500]}"
                                )
                            except Exception:
                                pass  # Keep current code for next retry
            else:
                # All retries failed - try final AI regeneration
                print(f"All retries failed for scene {i}, attempting final AI generation...")
                try:
                    from app.services.manim_generator import generate_manim_code
                    new_code = generate_manim_code(
                        scene=scene,
                        analysis=job.analysis,
                        context=f"IMPORTANT: Keep it simple. Previous error: {last_error[:300]}"
                    )
                    final_result = render_scene(
                        manim_code=new_code,
                        scene_id=f"{job_id}_scene_{i}_final",
                        quality=config.DEFAULT_QUALITY,
                        fps=config.DEFAULT_FPS
                    )
                    if final_result.success:
                        scene.video_path = final_result.video_path
                        scene.manim_code = new_code
                        video_paths.append(final_result.video_path)
                        video_durations.append(final_result.duration or scene.target_duration)
                        continue
                except Exception as e:
                    print(f"Final AI generation failed: {e}")
                
                # Ultimate fallback - minimal working scene
                minimal_code = f'''from manim import *

class MinimalScene(Scene):
    def construct(self):
        title = Text("{scene.title[:35]}", font_size=32, color=BLUE)
        desc = Text("{scene.description[:50]}...", font_size=20, color=WHITE)
        desc.next_to(title, DOWN)
        group = VGroup(title, desc).move_to(ORIGIN)
        self.play(Write(title), run_time=1)
        self.play(FadeIn(desc), run_time=0.5)
        self.wait({max(2, int(scene.target_duration) - 2)})
        self.play(FadeOut(group))
'''
                minimal_result = render_scene(
                    manim_code=minimal_code,
                    scene_id=f"{job_id}_scene_{i}_minimal",
                    quality=config.DEFAULT_QUALITY,
                    fps=config.DEFAULT_FPS
                )
                
                if minimal_result.success:
                    scene.manim_code = minimal_code
                    video_paths.append(minimal_result.video_path)
                    video_durations.append(minimal_result.duration or scene.target_duration)
                else:
                    raise RuntimeError(
                        f"Render failed for scene {i} after {MAX_RETRIES + 1} attempts. "
                        f"Last error: {last_error[:500]}"
                    )
        
        # Stage 6: Compose Final Video
        _update_job(job, JobStatus.COMPOSING, "Composing final video...")
        
        output_path = config.OUTPUT_DIR / f"{job_id}.mp4"
        
        compose_result = compose_final_video(
            scene_videos=video_paths,
            scene_audios=audio_paths,
            video_durations=video_durations,
            audio_durations=audio_durations,
            output_path=output_path
        )
        
        if not compose_result.success:
            raise RuntimeError(f"Composition failed: {compose_result.error_message}")
        
        # Success!
        job.output_path = output_path
        job.update_status(JobStatus.COMPLETED, "Video generation complete!")
        job.progress_percent = 100.0
        update_job(job)
        
        # Cleanup temp files
        _cleanup_temp_files(job_id)
        
    except Exception as e:
        job.update_status(JobStatus.FAILED, str(e))
        job.error_message = f"{str(e)}\n{traceback.format_exc()}"
        update_job(job)


def _update_job(job: Job, status: JobStatus, message: str) -> None:
    """Update job status and save."""
    job.update_status(status, message)
    update_job(job)


def _cleanup_temp_files(job_id: str) -> None:
    """Clean up temporary files for a job."""
    import shutil
    
    temp_patterns = [
        f"{job_id}_audio_*.mp3",
        f"{job_id}_scene_*.mp4",
        f"manim_{job_id}_*",
        f"composed_scene_*.mp4",
        f"extended_*.mp4",
        f"slowed_*.mp4",
        f"sped_*.mp4",
        f"trimmed_*.mp4"
    ]
    
    for pattern in temp_patterns:
        for file in config.TEMP_DIR.glob(pattern):
            try:
                if file.is_file():
                    file.unlink()
                elif file.is_dir():
                    shutil.rmtree(file)
            except Exception:
                pass
