"""Manim code generator using Gemini Pro for high-quality animations.

Generates ALL scenes in a single API call for better coherence and quality.
"""

import re
from typing import Optional, List

from app.models.job import SceneSpec, ContentAnalysis
from app.services.gemini_client import get_gemini_client


MANIM_SYSTEM_PROMPT = """You are an expert Manim animator creating educational videos. Generate complete, runnable Python code using the Manim library.

CRITICAL RULES (follow these exactly to avoid errors):

DO:
- Always start with: from manim import *
- Import numpy as np if you use any math
- Use Text() for ALL text - it's the safest option
- Create Scene classes with def construct(self): method
- Use self.play() for animations, self.wait() for pauses
- Define ALL variables before using them
- Use simple color names: RED, BLUE, GREEN, YELLOW, WHITE, ORANGE, PURPLE, GOLD
- Keep animations simple and reliable
- Use VGroup to group related objects
- Test that numbers and positions are within screen bounds (-7 to 7 for x, -4 to 4 for y)

DO NOT:
- Do NOT use undefined variables or functions
- Do NOT reference objects before creating them
- Do NOT use complex mathematical expressions without numpy
- Do NOT use deprecated Manim functions
- Do NOT create objects inside self.play() - create them first, then animate
- Do NOT use ShowCreation - use Create instead
- Do NOT use TextMobject - use Text instead
- Do NOT use any font that might not be installed

LATEX USAGE (allowed!):
- Use MathTex() for mathematical formulas: MathTex(r"E = mc^2")
- Use Tex() for LaTeX text with formatting: Tex(r"This is \\textbf{bold}")
- ALWAYS use raw strings (r"...") for LaTeX
- Escape backslashes properly in LaTeX commands
- Keep LaTeX expressions simple and avoid complex packages

VISUAL GUIDELINES:
- Create domain-specific visuals (circuits for electronics, molecules for chemistry, etc.)
- Use shapes, diagrams, arrows, and visual metaphors
- Use color meaningfully to differentiate concepts
- Build complexity progressively - start simple, add details
- Include movement and transformations to keep it engaging

Each scene class should be independently renderable with all imports included."""


MULTI_SCENE_PROMPT = """Create a complete Manim animation script for an educational video with {num_scenes} scenes.

CONTENT SUMMARY:
{content_summary}

SCENES TO CREATE:
{scene_descriptions}

SOURCE CONTENT FOR CONTEXT:
{source_content}

CRITICAL REQUIREMENTS:
1. Generate exactly {num_scenes} Scene classes named: Scene1, Scene2, Scene3, etc.
2. Start with these exact imports:
   from manim import *
   import numpy as np
3. ONLY use Text() for text - NEVER use Title(), Tex(), MathTex(), or TextMobject
4. Create objects BEFORE animating them - never create inside self.play()
5. Use Create() not ShowCreation() (deprecated)
6. Keep coordinates within bounds: x from -7 to 7, y from -4 to 4
7. Each scene must have def construct(self): method
8. Use simple animations: Create, Write, FadeIn, FadeOut, Transform, MoveToTarget
9. Group related objects with VGroup
10. Add self.wait(0.5) between major animations

OUTPUT FORMAT:
Generate a single Python file. Start with imports, then all Scene classes.
Output ONLY valid Python code - no explanations or markdown."""


def generate_all_scenes(
    scenes: List[SceneSpec],
    analysis: ContentAnalysis,
    source_content: str = ""
) -> str:
    """
    Generate Manim code for ALL scenes in a single API call.
    
    This produces better results because:
    1. The AI has full context of all scenes
    2. Visual style is consistent across scenes
    3. Scenes can reference/build on each other
    
    Args:
        scenes: List of scene specifications with scripts and descriptions
        analysis: Content analysis for context
        source_content: Original source material for domain-specific visuals
    
    Returns:
        Complete Python file with all Scene classes
    """
    client = get_gemini_client()
    
    # Build scene descriptions
    scene_descriptions = []
    for i, scene in enumerate(scenes):
        desc = f"""
Scene {i + 1}: {scene.title}
Description: {scene.description}
Duration: ~{int(scene.target_duration)} seconds
Narration: "{scene.script_text[:500]}..."
Visual hints: {', '.join(scene.visual_hints[:5]) if scene.visual_hints else 'None'}
"""
        scene_descriptions.append(desc)
    
    # Build the prompt
    prompt = MULTI_SCENE_PROMPT.format(
        num_scenes=len(scenes),
        content_summary=analysis.summary[:1000] if analysis.summary else "Educational content",
        scene_descriptions="\n".join(scene_descriptions),
        source_content=source_content[:5000]  # More context for better visuals
    )
    
    response = client.generate(
        prompt=prompt,
        model="pro",
        system_instruction=MANIM_SYSTEM_PROMPT,
        temperature=0.7,  # Creative but consistent
        max_output_tokens=16000  # Room for all scenes
    )
    
    # Clean and validate the code
    code = _clean_manim_code(response.text)
    
    return code


def extract_scene_classes(full_code: str, num_scenes: int) -> List[str]:
    """
    Extract individual scene classes from the combined code.
    
    Args:
        full_code: Complete Python file with all Scene classes
        num_scenes: Expected number of scenes
    
    Returns:
        List of individual scene code strings, each renderable on its own
    """
    # Get the imports section (everything before first class definition)
    import_section = ""
    lines = full_code.split('\n')
    class_started = False
    import_lines = []
    
    for line in lines:
        if line.strip().startswith('class ') and 'Scene' in line:
            class_started = True
            break
        import_lines.append(line)
    
    import_section = '\n'.join(import_lines).strip()
    if not import_section:
        import_section = "from manim import *\nimport numpy as np"
    
    # Find all Scene class definitions using a more flexible pattern
    # Match any class that inherits from Scene (or variations like MovingCameraScene, etc.)
    scene_pattern = r'(class\s+\w+\s*\([^)]*Scene[^)]*\)\s*:.*?)(?=\nclass\s+\w+\s*\(|$)'
    scene_matches = re.findall(scene_pattern, full_code, re.DOTALL)
    
    if scene_matches:
        # Create standalone code for each scene
        result = []
        for scene_code in scene_matches:
            standalone = f"{import_section}\n\n{scene_code.strip()}"
            result.append(standalone)
        return result
    
    # Fallback: try to split by "class " keyword
    class_pattern = r'(class\s+\w+.*?)(?=\nclass\s+|\Z)'
    class_matches = re.findall(class_pattern, full_code, re.DOTALL)
    
    if class_matches:
        result = []
        for class_code in class_matches:
            if 'Scene' in class_code and 'def construct' in class_code:
                standalone = f"{import_section}\n\n{class_code.strip()}"
                result.append(standalone)
        if result:
            return result
    
    # Last resort: return the whole code as one scene
    return [full_code]


def generate_manim_code(
    scene: SceneSpec,
    analysis: ContentAnalysis,
    context: str = ""
) -> str:
    """
    Generate Manim code for a single scene.
    
    This is the legacy function, kept for compatibility.
    For better results, use generate_all_scenes() instead.
    """
    client = get_gemini_client()
    
    prompt = f"""Create a Manim animation scene for this educational video segment.

SCENE TITLE: {scene.title}
SCENE DESCRIPTION: {scene.description}

NARRATION (what the viewer will hear):
"{scene.script_text[:2000]}"

TARGET DURATION: ~{int(scene.target_duration)} seconds

Create a visually rich animation that illustrates the concepts in the narration. 
- Use shapes, diagrams, graphs, arrows, or any visual elements that help explain the content
- Make it engaging with smooth animations and meaningful movement
- Don't just show text on screen - create actual graphics that represent the ideas
- Use numpy for any mathematical visualizations if needed
- Prefer Text() over Title(), Tex(), MathTex() to avoid LaTeX issues
- Be creative and domain-specific

Output only the complete Python code, starting with imports."""
    
    if context:
        prompt += f"\n\nSOURCE CONTENT CONTEXT:\n{context[:3000]}"
    
    if scene.visual_hints:
        prompt += f"\n\nSUGGESTED VISUAL ELEMENTS: {', '.join(scene.visual_hints[:10])}"
    
    response = client.generate(
        prompt=prompt,
        model="pro",
        system_instruction=MANIM_SYSTEM_PROMPT,
        temperature=0.7,
        max_output_tokens=8000
    )
    
    return _clean_manim_code(response.text)


def _clean_manim_code(code: str) -> str:
    """Clean and validate Manim code."""
    # Extract code from markdown blocks if present
    if "```python" in code:
        match = re.search(r'```python\s*(.*?)\s*```', code, re.DOTALL)
        if match:
            code = match.group(1)
    elif "```" in code:
        match = re.search(r'```\s*(.*?)\s*```', code, re.DOTALL)
        if match:
            code = match.group(1)
    
    # Ensure import is present
    if "from manim import" not in code:
        code = "from manim import *\nimport numpy as np\n\n" + code
    
    # Ensure there's a Scene class
    if "class " not in code or "(Scene)" not in code:
        # Wrap in a default scene
        code = f"""from manim import *
import numpy as np

class GeneratedScene(Scene):
    def construct(self):
        {code}
"""
    
    return code.strip()


def generate_fallback_scene(scene: SceneSpec) -> str:
    """Generate a visual fallback scene if generation fails."""
    duration = max(5, int(scene.target_duration))
    title = scene.title[:30].replace('"', "'")
    return f'''from manim import *
import numpy as np

class FallbackScene(Scene):
    def construct(self):
        # Create a visual diagram
        main_box = RoundedRectangle(width=4, height=1.5, color=BLUE, fill_opacity=0.3)
        main_label = Text("{title}", font_size=28).move_to(main_box)
        main_group = VGroup(main_box, main_label)
        
        self.play(Create(main_box), Write(main_label))
        self.wait(0.5)
        
        # Add surrounding concept circles
        positions = [UP*2 + LEFT*3, UP*2, UP*2 + RIGHT*3, DOWN*2]
        colors = [GREEN, ORANGE, PURPLE, RED]
        
        nodes = []
        for pos, color in zip(positions, colors):
            node = Circle(radius=0.5, color=color, fill_opacity=0.3).shift(pos)
            nodes.append(node)
            self.play(Create(node), run_time=0.3)
        
        # Draw connecting arrows
        for node in nodes:
            arrow = Arrow(main_box.get_center(), node.get_center(), 
                         color=YELLOW, buff=0.4, stroke_width=2)
            self.play(Create(arrow), run_time=0.2)
        
        # Highlight the main concept
        highlight = SurroundingRectangle(main_group, color=GOLD, buff=0.2)
        self.play(Create(highlight))
        
        self.wait({max(1, duration - 4)})
        
        self.play(*[FadeOut(mob) for mob in self.mobjects])
'''


FIX_CODE_PROMPT = """Fix this Manim animation code. The code failed to render with the following error:

ERROR:
{error_message}

ORIGINAL CODE:
```python
{original_code}
```

DESCRIPTION OF WHAT THIS SCENE SHOULD SHOW:
{scene_description}

FIX THE CODE to make it work. Common issues to check:
1. Make sure all imports are present (from manim import *, import numpy as np)
2. Use Text() instead of Tex() or MathTex() to avoid LaTeX issues
3. Make sure all mobjects are properly created before animating
4. Check for any undefined variables or missing arguments
5. Ensure the scene class inherits from Scene
6. Make sure construct(self) method exists and is properly indented
7. Avoid using features that require LaTeX (Title, Tex, MathTex)
8. Make sure all color and position values are valid

Return ONLY the fixed Python code, starting with imports. No explanations."""


def fix_manim_code(
    original_code: str,
    error_message: str,
    scene_description: str = ""
) -> str:
    """
    Use AI to fix broken Manim code based on the error message.
    
    Args:
        original_code: The code that failed to render
        error_message: The error message from the render attempt
        scene_description: Optional description of what the scene should show
    
    Returns:
        Fixed Manim code
    """
    client = get_gemini_client()
    
    # Truncate error message if too long
    error_excerpt = error_message[:1500] if len(error_message) > 1500 else error_message
    
    prompt = FIX_CODE_PROMPT.format(
        error_message=error_excerpt,
        original_code=original_code,
        scene_description=scene_description or "An educational animation"
    )
    
    response = client.generate(
        prompt=prompt,
        model="pro",  # Use Pro for better code fixing
        system_instruction=MANIM_SYSTEM_PROMPT,
        temperature=0.3,  # Lower temperature for more reliable fixes
        max_output_tokens=8000  # Increased to prevent truncation
    )
    
    # Clean the response
    fixed_code = _clean_manim_code(response.text)
    
    return fixed_code

