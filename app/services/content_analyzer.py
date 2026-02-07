"""Content analyzer using Gemini Flash for efficient analysis."""

from typing import Optional

from app.models.job import FileContent, ContentAnalysis
from app.services.gemini_client import get_gemini_client
from app.utils.token_optimizer import chunk_content


ANALYSIS_SYSTEM_PROMPT = """You are an expert content analyzer. Your job is to analyze code files and technical documents to prepare them for educational video creation aimed at students.

You must output valid JSON with the following structure:
{
  "key_concepts": ["list", "of", "main", "topics"],
  "structure": [
    {"title": "Section Title", "description": "What to cover", "estimated_duration": 30}
  ],
  "visual_hints": ["List of things that would benefit from visualization"],
  "complexity_score": 5,
  "summary": "Brief summary of all content",
  "suggested_scenes": 5
}

Focus on:
- Identifying the most important concepts to explain in a student-friendly way
- Suggesting logical flow for explanation that builds understanding progressively
- Highlighting code patterns, algorithms, or architectures worth visualizing
- Using simple, accessible language suitable for students
- Keeping the video concise but comprehensive"""


ANALYSIS_PROMPT_TEMPLATE = """Analyze the following files and prepare them for an educational video explanation.

Files to analyze:
{files_content}

Configuration:
- Target detail level: {detail_level}
- Maximum video duration: {max_duration} seconds

Provide a structured analysis optimized for creating a Manim animation video with voiceover.
Output valid JSON only."""


def analyze_content(
    files: list[FileContent],
    detail_level: str = "medium",
    max_duration: int = 300,
    native_files: list = None
) -> ContentAnalysis:
    """
    Analyze files using Gemini Flash to extract key concepts and structure.
    
    This uses Flash model for cost efficiency - analysis doesn't need
    the complex reasoning of Pro.
    
    Args:
        files: List of files to analyze (text content)
        detail_level: "low", "medium", or "high"
        max_duration: Maximum video duration in seconds
        native_files: Optional list of binary files (images, PDFs) for multimodal analysis
    
    Returns:
        ContentAnalysis with key concepts, structure, and visual hints
    """
    client = get_gemini_client()
    
    # Filter out image placeholder files (they contain binary garbage or just placeholders)
    text_files = [
        f for f in files 
        if not f.content.startswith("[Image file:") 
        and not f.filename.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp'))
        and not f.content.startswith("\x89PNG")  # PNG binary header
        and not f.content.startswith("\xff\xd8")  # JPEG binary header
        and len(f.content.strip()) > 10  # Skip nearly empty files
    ]
    
    # Format files content (only actual text files)
    if text_files:
        files_content = "\n\n".join([
            f"=== {f.filename} ({f.language}) ===\n{f.content}"
            for f in text_files
        ])
    else:
        # No text files - image-only upload
        files_content = "(No text content provided - analyzing visual content only)"
    
    # Chunk if content is too long (for token efficiency)
    chunks = chunk_content(files_content, max_tokens_per_chunk=30000)
    
    if len(chunks) > 1:
        # Multi-chunk analysis - summarize each chunk first
        chunk_summaries = []
        for i, chunk in enumerate(chunks):
            summary_prompt = f"""Summarize the key points from this code section (part {i+1}/{len(chunks)}):

{chunk}

Provide a brief summary of:
1. Main purpose/functionality
2. Key classes/functions
3. Notable patterns or concepts

Output as JSON: {{"summary": "...", "key_items": ["..."]}}"""
            
            response = client.generate_json(
                prompt=summary_prompt,
                model="flash",
                temperature=0.3
            )
            chunk_summaries.append(response)
        
        # Combine summaries for final analysis
        combined_summary = "\n\n".join([
            f"Part {i+1}: {s.get('summary', '')}\nKey items: {', '.join(s.get('key_items', []))}"
            for i, s in enumerate(chunk_summaries)
        ])
        files_content = combined_summary
    
    # Main analysis prompt
    prompt = ANALYSIS_PROMPT_TEMPLATE.format(
        files_content=files_content,
        detail_level=detail_level,
        max_duration=max_duration
    )
    
    # Check if we have native files for multimodal analysis
    print(f"🔍 DEBUG: native_files received: {len(native_files) if native_files else 'None'}")
    if native_files:
        for nf in native_files:
            print(f"   - {nf.get('filename')}: {len(nf.get('data', b''))} bytes, mime: {nf.get('mime_type')}")
    
    if native_files and len(native_files) > 0:
        # Use multimodal API with images/PDFs
        # Enhance prompt to reference the visual content
        visual_files = [f["filename"] for f in native_files]
        prompt = f"""Analyze the following files and prepare them for an educational video explanation.

I'm also showing you {len(native_files)} visual file(s): {', '.join(visual_files)}
Please analyze both the text content AND the visual content (images/PDFs) I've provided.

For images/PDFs, describe:
- Key diagrams, charts, or visual information
- How visuals relate to the text content
- What should be animated or recreated in the video

Text content:
{files_content}

Configuration:
- Target detail level: {detail_level}
- Maximum video duration: {max_duration} seconds

Provide a structured analysis optimized for creating a Manim animation video with voiceover.
Output valid JSON only."""

        response = client.generate_with_media(
            prompt=prompt,
            media_files=native_files,
            model="flash",
            system_instruction=ANALYSIS_SYSTEM_PROMPT,
            temperature=0.4,
            max_output_tokens=4000,  # Increased to prevent truncation
            response_format="json"
        )
        
        # Log the multimodal interaction for debugging
        from app.utils.logging_utils import log_multimodal_interaction
        log_multimodal_interaction(
            job_id="analysis",
            media_files=native_files,
            prompt=prompt,
            response_text=response.text,
            model="flash",
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens
        )
        
        # Parse JSON from response with robust error handling
        import json
        import re
        
        result = None
        text = response.text
        
        print(f"📝 Parsing analysis response ({len(text)} chars)")
        print(f"   Preview: {text[:150]}...")
        
        # First: Strip markdown code blocks if present
        # The API often returns ```json ... ``` wrapped content
        if '```' in text:
            # Remove ```json or ``` markers
            text = re.sub(r'```json\s*', '', text)
            text = re.sub(r'```\s*', '', text)
            text = text.strip()
            print(f"   Stripped markdown blocks, now: {text[:100]}...")
        
        # Try direct parsing first
        try:
            result = json.loads(text)
            print(f"   ✓ Direct JSON parsing succeeded")
        except json.JSONDecodeError as e:
            print(f"   ✗ Direct parsing failed: {e}")
        
        # Try to extract JSON block
        if result is None:
            try:
                start = text.find('{')
                end = text.rfind('}') + 1
                if start >= 0 and end > start:
                    json_str = text[start:end]
                    # Clean up common issues
                    json_str = re.sub(r',\s*}', '}', json_str)  # Remove trailing commas
                    json_str = re.sub(r',\s*]', ']', json_str)  # Remove trailing commas in arrays
                    result = json.loads(json_str)
                    print(f"   ✓ Extracted JSON block successfully")
            except json.JSONDecodeError as e:
                print(f"   ✗ JSON extraction failed: {e}")
        
        # Error if parsing failed - no silent fallbacks!
        if result is None:
            error_msg = f"Failed to parse multimodal analysis response. Response was: {response.text[:500]}"
            print(f"❌ ERROR: {error_msg}")
            raise ValueError(error_msg)
    else:
        # Text-only analysis
        result = client.generate_json(
            prompt=prompt,
            model="flash",
            system_instruction=ANALYSIS_SYSTEM_PROMPT,
            temperature=0.4,
            max_output_tokens=2000
        )
    
    # Adjust scene count based on detail level
    scene_multiplier = {"low": 0.7, "medium": 1.0, "high": 1.3}
    suggested_scenes = int(result.get("suggested_scenes", 5) * scene_multiplier.get(detail_level, 1.0))
    suggested_scenes = max(3, min(suggested_scenes, 10))  # Clamp between 3-10
    
    return ContentAnalysis(
        key_concepts=result.get("key_concepts", []),
        structure=result.get("structure", []),
        visual_hints=result.get("visual_hints", []),
        complexity_score=result.get("complexity_score", 5),
        summary=result.get("summary", ""),
        suggested_scenes=suggested_scenes
    )


def summarize_for_manim(
    analysis: ContentAnalysis,
    scene_index: int,
    files: list[FileContent]
) -> str:
    """
    Create a focused summary for Manim code generation.
    
    This extracts only the relevant context for a specific scene,
    minimizing tokens sent to Pro model.
    
    Args:
        analysis: Full content analysis
        scene_index: Which scene to prepare context for
        files: Original files
    
    Returns:
        Focused context string for Manim generation
    """
    if scene_index >= len(analysis.structure):
        return ""
    
    scene = analysis.structure[scene_index]
    
    # Get relevant code snippets (basic extraction)
    relevant_code = ""
    keywords = scene.get("title", "").lower().split() + scene.get("description", "").lower().split()
    
    for file in files:
        lines = file.content.split('\n')
        relevant_lines = []
        for i, line in enumerate(lines):
            if any(kw in line.lower() for kw in keywords if len(kw) > 3):
                # Include context around matching line
                start = max(0, i - 2)
                end = min(len(lines), i + 5)
                relevant_lines.extend(lines[start:end])
                relevant_lines.append("...")
        
        if relevant_lines:
            relevant_code += f"\n# From {file.filename}:\n" + "\n".join(relevant_lines[:50])
    
    return f"""Scene {scene_index + 1}: {scene.get('title', 'Untitled')}
Description: {scene.get('description', '')}
Visual hints: {', '.join(analysis.visual_hints[:3])}
Relevant code:
{relevant_code[:2000]}"""
