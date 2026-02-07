"""Script generator using Gemini Flash for narration scripts."""

import uuid
from typing import Optional

from app.models.job import ContentAnalysis, SceneSpec, TimedScript
from app.services.gemini_client import get_gemini_client
from app.utils.timing import estimate_speech_duration


SCRIPT_SYSTEM_PROMPT = """You are an expert educational content writer. Create engaging, clear narration scripts for educational videos aimed at students learning about code and technical concepts.

Your scripts should:
- Be conversational and friendly, as if explaining to a student
- Use clear, simple language - avoid jargon unless explained
- Build concepts progressively from basics to advanced
- Include natural pauses (indicated by "...")
- Use analogies and examples that resonate with students
- Match the visual content being shown

Output valid JSON with this structure:
{
  "scenes": [
    {
      "title": "Scene Title",
      "script": "The narration text for this scene...",
      "visual_description": "Brief description of what should be shown",
      "key_points": ["Main concepts covered"]
    }
  ],
  "total_word_count": 500
}"""


SCRIPT_PROMPT_TEMPLATE = """Create a narration script for an educational video based on this analysis:

CONTENT SUMMARY:
{summary}

KEY CONCEPTS TO EXPLAIN:
{key_concepts}

VIDEO STRUCTURE:
{structure}

VISUAL HINTS:
{visual_hints}

REQUIREMENTS:
- Target duration: approximately {target_duration} seconds
- Number of scenes: {num_scenes}
- Detail level: {detail_level}
- The script will be converted to speech, so write naturally
- Each scene should be self-contained but flow logically

Generate the narration script as JSON."""


def generate_script(
    analysis: ContentAnalysis,
    target_duration: int = 180,
    detail_level: str = "medium",
    speaking_rate: float = 1.0
) -> TimedScript:
    """
    Generate narration script using Gemini Flash.
    
    Flash is used here because script writing is mostly text generation,
    not complex reasoning - Flash handles this efficiently.
    
    Args:
        analysis: Content analysis from the analyzer
        target_duration: Target video duration in seconds
        detail_level: Amount of detail ("low", "medium", "high")
        speaking_rate: TTS speaking rate (affects word count targets)
    
    Returns:
        TimedScript with scene scripts and timing information
    """
    client = get_gemini_client()
    
    # Adjust word count based on speaking rate
    # At 1.0 rate, aim for ~150 words per minute
    words_per_second = (150 / 60) * speaking_rate
    target_word_count = int(target_duration * words_per_second)
    words_per_scene = target_word_count // analysis.suggested_scenes
    
    # Format structure for prompt
    structure_text = "\n".join([
        f"{i+1}. {s.get('title', 'Section')}: {s.get('description', '')}"
        for i, s in enumerate(analysis.structure)
    ])
    
    prompt = SCRIPT_PROMPT_TEMPLATE.format(
        summary=analysis.summary,
        key_concepts=", ".join(analysis.key_concepts),
        structure=structure_text,
        visual_hints=", ".join(analysis.visual_hints[:5]),
        target_duration=target_duration,
        num_scenes=analysis.suggested_scenes,
        detail_level=detail_level
    )
    
    result = client.generate_json(
        prompt=prompt,
        model="flash",
        system_instruction=SCRIPT_SYSTEM_PROMPT,
        temperature=0.7,
        max_output_tokens=4000
    )
    
    # Parse scenes
    scenes = []
    scene_data = result.get("scenes", [])
    
    for i, scene in enumerate(scene_data):
        script_text = scene.get("script", "")
        estimated_duration = estimate_speech_duration(script_text, speaking_rate)
        
        scenes.append(SceneSpec(
            scene_id=str(uuid.uuid4()),
            title=scene.get("title", f"Scene {i+1}"),
            description=scene.get("visual_description", ""),
            script_text=script_text,
            visual_hints=scene.get("key_points", []),
            target_duration=estimated_duration,
            scene_index=i
        ))
    
    # Calculate total
    total_duration = sum(s.target_duration for s in scenes)
    total_words = sum(len(s.script_text.split()) for s in scenes)
    
    return TimedScript(
        full_text="\n\n".join(s.script_text for s in scenes),
        scenes=scenes,
        total_estimated_duration=total_duration,
        word_count=total_words
    )


def refine_script_for_timing(
    scene: SceneSpec,
    target_duration: float,
    speaking_rate: float = 1.0
) -> str:
    """
    Refine a scene's script to better match target duration.
    
    Args:
        scene: The scene to refine
        target_duration: Desired duration in seconds
        speaking_rate: TTS speaking rate
    
    Returns:
        Refined script text
    """
    current_duration = estimate_speech_duration(scene.script_text, speaking_rate)
    diff = target_duration - current_duration
    
    # If close enough, don't bother refining
    if abs(diff) < 2:
        return scene.script_text
    
    client = get_gemini_client()
    
    if diff > 0:
        # Need to expand
        prompt = f"""Expand this narration script slightly to be about {int(diff)} seconds longer when spoken.
Add more detail or explanation, but keep the same style and meaning.

Current script:
{scene.script_text}

Output the expanded script directly, no JSON."""
    else:
        # Need to shorten
        prompt = f"""Condense this narration script slightly to be about {int(abs(diff))} seconds shorter when spoken.
Keep the essential meaning but use fewer words.

Current script:
{scene.script_text}

Output the condensed script directly, no JSON."""
    
    response = client.generate(
        prompt=prompt,
        model="flash",
        temperature=0.5,
        max_output_tokens=1000
    )
    
    return response.text.strip()
