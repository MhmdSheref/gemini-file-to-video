"""Gemini API client wrapper with token management."""

import time
import json
from typing import Optional, Generator
from dataclasses import dataclass

from google import genai
from google.genai import types

from app.config import config
from app.utils.token_optimizer import TokenBudget


@dataclass
class GeminiResponse:
    """Wrapper for Gemini API response."""
    text: str
    input_tokens: int
    output_tokens: int
    model: str
    finish_reason: str = "STOP"


class GeminiClient:
    """
    Unified Gemini API client with automatic model selection,
    token tracking, and retry logic.
    """
    
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or config.GEMINI_API_KEY
        if not self.api_key:
            raise ValueError("Gemini API key is required")
        
        self.client = genai.Client(api_key=self.api_key)
        self.flash_model = config.GEMINI_FLASH_MODEL
        self.pro_model = config.GEMINI_PRO_MODEL
        
        self.token_budget = TokenBudget()
        self._cache: dict[str, GeminiResponse] = {}
    
    def generate(
        self,
        prompt: str,
        model: str = "flash",
        system_instruction: Optional[str] = None,
        temperature: float = 0.7,
        max_output_tokens: int = 4096,
        response_format: str = "text",  # "text" or "json"
        use_cache: bool = True,
        max_retries: int = 3
    ) -> GeminiResponse:
        """
        Generate content using Gemini.
        
        Args:
            prompt: The prompt to send
            model: "flash" or "pro"
            system_instruction: Optional system prompt
            temperature: Creativity level (0-1)
            max_output_tokens: Maximum tokens in response
            response_format: "text" or "json"
            use_cache: Whether to cache responses
            max_retries: Number of retry attempts
        
        Returns:
            GeminiResponse with text and token counts
        """
        # Check cache
        cache_key = f"{model}:{hash(prompt + str(system_instruction))}"
        if use_cache and cache_key in self._cache:
            return self._cache[cache_key]
        
        # Select model name
        model_name = self.pro_model if model == "pro" else self.flash_model
        
        # Build contents
        contents = prompt
        
        # Configure generation
        gen_config = types.GenerateContentConfig(
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            response_mime_type="application/json" if response_format == "json" else "text/plain",
            system_instruction=system_instruction
        )
        
        # Retry logic with exponential backoff
        last_error = None
        for attempt in range(max_retries):
            try:
                response = self.client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=gen_config
                )
                
                # Extract token counts
                input_tokens = 0
                output_tokens = 0
                if response.usage_metadata:
                    input_tokens = response.usage_metadata.prompt_token_count or 0
                    output_tokens = response.usage_metadata.candidates_token_count or 0
                
                # Track usage
                self.token_budget.add_usage(model, input_tokens, output_tokens)
                
                result = GeminiResponse(
                    text=response.text,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    model=model,
                    finish_reason=str(response.candidates[0].finish_reason) if response.candidates else "UNKNOWN"
                )
                
                # Cache successful response
                if use_cache:
                    self._cache[cache_key] = result
                
                return result
                
            except Exception as e:
                last_error = e
                if attempt < max_retries - 1:
                    wait_time = 2 ** attempt  # Exponential backoff
                    time.sleep(wait_time)
                continue
        
        raise RuntimeError(f"Gemini API failed after {max_retries} attempts: {last_error}")
    
    def generate_json(
        self,
        prompt: str,
        model: str = "flash",
        system_instruction: Optional[str] = None,
        temperature: float = 0.3,
        max_output_tokens: int = 4096
    ) -> dict:
        """
        Generate JSON content and parse it.
        
        Returns:
            Parsed JSON dictionary
        """
        response = self.generate(
            prompt=prompt,
            model=model,
            system_instruction=system_instruction,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            response_format="json"
        )
        
        try:
            return json.loads(response.text)
        except json.JSONDecodeError:
            # Try to extract JSON from response
            text = response.text
            start = text.find('{')
            end = text.rfind('}') + 1
            if start >= 0 and end > start:
                return json.loads(text[start:end])
            raise ValueError(f"Could not parse JSON from response: {text[:200]}")
    
    def stream_generate(
        self,
        prompt: str,
        model: str = "flash",
        system_instruction: Optional[str] = None,
        temperature: float = 0.7,
        max_output_tokens: int = 4096
    ) -> Generator[str, None, None]:
        """
        Stream generate content chunk by chunk.
        
        Yields:
            Text chunks as they are generated
        """
        model_name = self.pro_model if model == "pro" else self.flash_model
        
        gen_config = types.GenerateContentConfig(
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            system_instruction=system_instruction
        )
        
        for chunk in self.client.models.generate_content_stream(
            model=model_name,
            contents=prompt,
            config=gen_config
        ):
            if chunk.text:
                yield chunk.text
    
    def get_token_usage(self) -> dict:
        """Get current token usage statistics."""
        return self.token_budget.get_usage_dict()
    
    def clear_cache(self):
        """Clear the response cache."""
        self._cache.clear()
    
    def generate_with_media(
        self,
        prompt: str,
        media_files: list,
        model: str = "flash",
        system_instruction: Optional[str] = None,
        temperature: float = 0.7,
        max_output_tokens: int = 4096,
        response_format: str = "text",
        max_retries: int = 3
    ) -> GeminiResponse:
        """
        Generate content with multimodal input (images, PDFs, etc.).
        
        Per Gemini docs, contents should be a LIST of parts, not wrapped in Content().
        
        Args:
            prompt: The text prompt to send
            media_files: List of dicts with 'data' (bytes), 'mime_type' (str), 'filename' (str)
            model: "flash" or "pro"
            system_instruction: Optional system prompt
            temperature: Creativity level (0-1)
            max_output_tokens: Maximum tokens in response
            response_format: "text" or "json"
            max_retries: Number of retry attempts
        
        Returns:
            GeminiResponse with text and token counts
        """
        model_name = self.pro_model if model == "pro" else self.flash_model
        
        print("=" * 60)
        print(f"🖼️ MULTIMODAL REQUEST")
        print(f"   Model: {model_name}")
        print(f"   Media files: {len(media_files)}")
        
        # Build contents as a LIST per Gemini docs
        # Format: [Part.from_bytes(...), Part.from_bytes(...), "text prompt"]
        contents = []
        
        # Add media files first (images/PDFs)
        for i, media in enumerate(media_files):
            filename = media.get('filename', f'file_{i}')
            data = media["data"]
            mime_type = media["mime_type"]
            
            print(f"   [{i+1}] {filename}: {len(data)} bytes, mime={mime_type}")
            
            # Log first few bytes to verify it's actual image data
            if data[:4] == b'\x89PNG':
                print(f"       ✓ Valid PNG header detected")
            elif data[:2] == b'\xff\xd8':
                print(f"       ✓ Valid JPEG header detected")
            elif data[:4] == b'%PDF':
                print(f"       ✓ Valid PDF header detected")
            else:
                print(f"       ⚠ Unknown file header: {data[:10]}")
            
            # Create Part from bytes - this is the correct format
            part = types.Part.from_bytes(
                data=data,
                mime_type=mime_type
            )
            contents.append(part)
        
        # Add text prompt LAST as a string (not wrapped in Part)
        # Per docs: contents=["What is this image?", image_part]
        # But with image first: contents=[image_part, "What is this image?"]
        contents.append(prompt)
        
        print(f"   Text prompt: {prompt[:100]}...")
        print("=" * 60)
        
        # Configure generation - NO response_mime_type for multimodal!
        gen_config = types.GenerateContentConfig(
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            system_instruction=system_instruction
        )
        
        # Retry logic with exponential backoff
        last_error = None
        for attempt in range(max_retries):
            try:
                print(f"📤 Calling Gemini API (attempt {attempt + 1}/{max_retries})...")
                
                response = self.client.models.generate_content(
                    model=model_name,
                    contents=contents,  # LIST of parts, not Content()!
                    config=gen_config
                )
                
                print(f"📥 Response received!")
                print(f"   Response text preview: {response.text[:200] if response.text else 'EMPTY'}...")
                
                # Extract token counts
                input_tokens = 0
                output_tokens = 0
                if response.usage_metadata:
                    input_tokens = response.usage_metadata.prompt_token_count or 0
                    output_tokens = response.usage_metadata.candidates_token_count or 0
                    print(f"   Tokens: input={input_tokens}, output={output_tokens}")
                
                # Track usage
                self.token_budget.add_usage(model, input_tokens, output_tokens)
                
                result = GeminiResponse(
                    text=response.text,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    model=model,
                    finish_reason=str(response.candidates[0].finish_reason) if response.candidates else "UNKNOWN"
                )
                
                return result
                
            except Exception as e:
                last_error = e
                print(f"❌ API Error (attempt {attempt + 1}): {e}")
                if attempt < max_retries - 1:
                    wait_time = 2 ** attempt
                    print(f"   Retrying in {wait_time}s...")
                    time.sleep(wait_time)
                continue
        
        raise RuntimeError(f"Gemini multimodal API failed after {max_retries} attempts: {last_error}")


# Singleton client instance
_client: Optional[GeminiClient] = None


def get_gemini_client() -> GeminiClient:
    """Get or create the singleton Gemini client."""
    global _client
    if _client is None:
        _client = GeminiClient()
    return _client
