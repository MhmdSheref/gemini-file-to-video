"""Utility functions for file processing, including PDF text extraction."""

import base64
from pathlib import Path
from typing import Optional
import tempfile


def extract_pdf_text(pdf_content: bytes) -> str:
    """
    Extract text from PDF file content.
    
    Args:
        pdf_content: Raw PDF file bytes
        
    Returns:
        Extracted text from the PDF
    """
    try:
        import fitz  # PyMuPDF
        
        # Create temp file to work with PyMuPDF
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as tmp:
            tmp.write(pdf_content)
            tmp_path = tmp.name
        
        try:
            doc = fitz.open(tmp_path)
            text_parts = []
            
            for page_num in range(len(doc)):
                page = doc[page_num]
                text = page.get_text()
                if text.strip():
                    text_parts.append(f"--- Page {page_num + 1} ---\n{text}")
            
            doc.close()
            return "\n\n".join(text_parts)
            
        finally:
            # Clean up temp file
            Path(tmp_path).unlink(missing_ok=True)
            
    except ImportError:
        raise RuntimeError("PyMuPDF is required for PDF extraction. Install with: pip install pymupdf")
    except Exception as e:
        raise RuntimeError(f"Failed to extract text from PDF: {e}")


def extract_text_from_file(filename: str, content: str | bytes, is_base64: bool = False) -> str:
    """
    Extract text content from a file, handling PDFs and other formats.
    
    Args:
        filename: Name of the file (used to detect type)
        content: File content (string or bytes, optionally base64 encoded)
        is_base64: Whether the content is base64 encoded
        
    Returns:
        Extracted text content
    """
    ext = Path(filename).suffix.lower()
    
    # Decode base64 if needed
    if is_base64 and isinstance(content, str):
        try:
            content = base64.b64decode(content)
        except Exception:
            pass  # Not actually base64, use as-is
    
    # Handle PDF files
    if ext == '.pdf':
        if isinstance(content, str):
            # Try to decode as base64
            try:
                content = base64.b64decode(content)
            except Exception:
                content = content.encode('utf-8')
        return extract_pdf_text(content)
    
    # Handle text files
    if isinstance(content, bytes):
        try:
            return content.decode('utf-8')
        except UnicodeDecodeError:
            return content.decode('latin-1')
    
    return content


def is_pdf_file(filename: str) -> bool:
    """Check if a file is a PDF based on extension."""
    return Path(filename).suffix.lower() == '.pdf'
