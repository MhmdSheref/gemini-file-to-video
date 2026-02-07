"""Token usage optimization utilities."""

import tiktoken
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class TokenBudget:
    """Tracks and manages token usage across the pipeline."""
    
    # Budget limits
    max_flash_tokens: int = 500_000
    max_pro_tokens: int = 100_000
    
    # Usage tracking
    flash_input: int = 0
    flash_output: int = 0
    pro_input: int = 0
    pro_output: int = 0
    
    # Cost rates (per 1M tokens) - approximate
    flash_input_rate: float = 0.075
    flash_output_rate: float = 0.30
    pro_input_rate: float = 1.25
    pro_output_rate: float = 5.00
    
    _encoder: Optional[tiktoken.Encoding] = field(default=None, repr=False)
    
    def __post_init__(self):
        try:
            self._encoder = tiktoken.get_encoding("cl100k_base")
        except Exception:
            self._encoder = None
    
    def count_tokens(self, text: str) -> int:
        """Count tokens in text."""
        if self._encoder:
            return len(self._encoder.encode(text))
        # Fallback: rough approximation
        return len(text) // 4
    
    def estimate_from_content(self, content: str, num_scenes: int = 5) -> dict:
        """
        Estimate total token usage for a piece of content.
        
        Returns breakdown by stage and model.
        """
        content_tokens = self.count_tokens(content)
        
        # Stage estimates based on typical patterns
        estimates = {
            "analysis": {
                "model": "flash",
                "input": content_tokens + 500,  # Content + prompt
                "output": 1000  # Structured analysis
            },
            "script_generation": {
                "model": "flash",
                "input": content_tokens // 2 + 1500,  # Summary + prompt
                "output": 2000  # Script
            },
            "manim_generation": {
                "model": "pro",
                "input": 2000 * num_scenes,  # Per-scene context
                "output": 1500 * num_scenes  # Per-scene code
            }
        }
        
        total_flash_input = (
            estimates["analysis"]["input"] + 
            estimates["script_generation"]["input"]
        )
        total_flash_output = (
            estimates["analysis"]["output"] + 
            estimates["script_generation"]["output"]
        )
        total_pro_input = estimates["manim_generation"]["input"]
        total_pro_output = estimates["manim_generation"]["output"]
        
        return {
            "breakdown": estimates,
            "totals": {
                "flash_input": total_flash_input,
                "flash_output": total_flash_output,
                "pro_input": total_pro_input,
                "pro_output": total_pro_output
            },
            "estimated_cost_usd": self._calculate_cost(
                total_flash_input, total_flash_output,
                total_pro_input, total_pro_output
            )
        }
    
    def add_usage(self, model: str, input_tokens: int, output_tokens: int):
        """Record token usage."""
        if model == "flash":
            self.flash_input += input_tokens
            self.flash_output += output_tokens
        elif model == "pro":
            self.pro_input += input_tokens
            self.pro_output += output_tokens
    
    def get_remaining(self, model: str) -> int:
        """Get remaining token budget for a model."""
        if model == "flash":
            return self.max_flash_tokens - (self.flash_input + self.flash_output)
        elif model == "pro":
            return self.max_pro_tokens - (self.pro_input + self.pro_output)
        return 0
    
    def is_within_budget(self, model: str, tokens_needed: int) -> bool:
        """Check if tokens fit within remaining budget."""
        return self.get_remaining(model) >= tokens_needed
    
    def _calculate_cost(
        self,
        flash_in: int,
        flash_out: int,
        pro_in: int,
        pro_out: int
    ) -> float:
        """Calculate estimated cost in USD."""
        cost = (
            (flash_in / 1_000_000) * self.flash_input_rate +
            (flash_out / 1_000_000) * self.flash_output_rate +
            (pro_in / 1_000_000) * self.pro_input_rate +
            (pro_out / 1_000_000) * self.pro_output_rate
        )
        return round(cost, 4)
    
    def get_total_cost(self) -> float:
        """Get total cost so far."""
        return self._calculate_cost(
            self.flash_input, self.flash_output,
            self.pro_input, self.pro_output
        )
    
    def get_usage_dict(self) -> dict:
        """Get usage as dictionary."""
        return {
            "flash_input": self.flash_input,
            "flash_output": self.flash_output,
            "pro_input": self.pro_input,
            "pro_output": self.pro_output,
            "total_cost_usd": self.get_total_cost()
        }


def truncate_to_token_limit(text: str, max_tokens: int) -> str:
    """Truncate text to fit within token limit."""
    budget = TokenBudget()
    current_tokens = budget.count_tokens(text)
    
    if current_tokens <= max_tokens:
        return text
    
    # Binary search for the right length
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if budget.count_tokens(text[:mid]) <= max_tokens:
            low = mid
        else:
            high = mid - 1
    
    return text[:low] + "\n... [truncated]"


def chunk_content(content: str, max_tokens_per_chunk: int = 4000) -> list[str]:
    """Split content into chunks that fit within token limits."""
    budget = TokenBudget()
    
    if budget.count_tokens(content) <= max_tokens_per_chunk:
        return [content]
    
    chunks = []
    lines = content.split('\n')
    current_chunk = []
    current_tokens = 0
    
    for line in lines:
        line_tokens = budget.count_tokens(line + '\n')
        
        if current_tokens + line_tokens > max_tokens_per_chunk:
            if current_chunk:
                chunks.append('\n'.join(current_chunk))
            current_chunk = [line]
            current_tokens = line_tokens
        else:
            current_chunk.append(line)
            current_tokens += line_tokens
    
    if current_chunk:
        chunks.append('\n'.join(current_chunk))
    
    return chunks
