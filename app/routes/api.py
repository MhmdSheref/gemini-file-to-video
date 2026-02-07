"""API routes for video generation."""

import base64
import threading
from flask import Blueprint, request, jsonify, send_file

from app.config import config
from app.models.job import (
    Job, FileContent, JobStatus,
    create_job, get_job, update_job
)
from app.services.orchestrator import run_video_generation

api_bp = Blueprint("api", __name__)


@api_bp.route("/generate", methods=["POST"])
def generate_video():
    """
    Start a new video generation job.
    
    Request body:
    {
        "files": [
            {"filename": "example.py", "content": "..."},
            ...
        ],
        "config": {
            "voice": "Charon",
            "speaking_rate": 1.0,
            "animation_style": "educational",
            "detail_level": "medium",
            "max_duration": 300
        }
    }
    """
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({"error": "No data provided"}), 400
        
        files_data = data.get("files", [])
        if not files_data:
            return jsonify({"error": "No files provided"}), 400
        
        if len(files_data) > config.MAX_FILES:
            return jsonify({
                "error": f"Too many files. Maximum is {config.MAX_FILES}"
            }), 400
        
        # Check if native analysis is enabled
        native_analysis = data.get("config", {}).get("native_analysis", True)
        
        # Parse files
        files = []
        native_files = []  # For PDFs/images sent directly to Gemini
        
        for file_data in files_data:
            filename = file_data.get("filename", "unknown")
            content = file_data.get("content", "")
            mime_type = file_data.get("mimeType", "")
            is_binary = file_data.get("base64", False)
            
            # Check if this is a visual file (PDF or image)
            ext = filename.lower().split('.')[-1] if '.' in filename else ''
            is_visual_file = ext in ['pdf', 'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp']
            
            if native_analysis and is_visual_file and is_binary:
                # Keep binary data for native Gemini analysis
                import base64
                binary_data = base64.b64decode(content)
                
                # Determine correct MIME type
                if mime_type:
                    final_mime_type = mime_type
                elif ext == 'pdf':
                    final_mime_type = 'application/pdf'
                elif ext in ['jpg', 'jpeg']:
                    final_mime_type = 'image/jpeg'
                else:
                    final_mime_type = f'image/{ext}'
                
                native_files.append({
                    "filename": filename,
                    "data": binary_data,
                    "mime_type": final_mime_type
                })
                print(f"📸 Native file added: {filename} ({len(binary_data)} bytes, {final_mime_type})")
                # Also extract text for fallback/script generation
                try:
                    from app.utils.file_processor import extract_text_from_file
                    text_content = extract_text_from_file(
                        filename=filename,
                        content=content,
                        is_base64=True
                    )
                    files.append(FileContent(filename=filename, content=text_content))
                except Exception:
                    # For images, just add a placeholder
                    files.append(FileContent(filename=filename, content=f"[Image file: {filename}]"))
            elif is_binary:
                # Native analysis disabled - extract text only
                try:
                    from app.utils.file_processor import extract_text_from_file
                    content = extract_text_from_file(
                        filename=filename,
                        content=content,
                        is_base64=True
                    )
                except Exception as e:
                    return jsonify({
                        "error": f"Failed to process file: {filename} - {str(e)}"
                    }), 400
                files.append(FileContent(filename=filename, content=content))
            elif filename.lower().endswith('.pdf'):
                # PDF sent as raw content
                try:
                    from app.utils.file_processor import extract_text_from_file
                    content = extract_text_from_file(
                        filename=filename,
                        content=content,
                        is_base64=False
                    )
                except Exception as e:
                    return jsonify({
                        "error": f"Failed to extract PDF text: {filename} - {str(e)}"
                    }), 400
                files.append(FileContent(filename=filename, content=content))
            else:
                # Regular text file
                if len(content.encode('utf-8')) > config.MAX_FILE_SIZE:
                    return jsonify({
                        "error": f"File too large: {filename}"
                    }), 400
                files.append(FileContent(filename=filename, content=content))
        
        # Parse config
        job_config = {
            "voice": data.get("config", {}).get("voice", config.DEFAULT_VOICE),
            "voice_style": data.get("config", {}).get("voice_style", "educational"),
            "speaking_rate": data.get("config", {}).get("speaking_rate", config.DEFAULT_SPEAKING_RATE),
            "animation_style": data.get("config", {}).get("animation_style", "educational"),
            "detail_level": data.get("config", {}).get("detail_level", "medium"),
            "max_duration": data.get("config", {}).get("max_duration", config.MAX_VIDEO_DURATION),
            "native_analysis": native_analysis,
            "native_files": native_files  # Pass binary files for Gemini
        }
        
        print(f"🔍 DEBUG API: job_config has {len(native_files)} native_files, native_analysis={native_analysis}")
        
        # Create job
        job = create_job(files=files, config=job_config)
        
        # Start processing in background thread
        thread = threading.Thread(
            target=run_video_generation,
            args=(job.job_id,),
            daemon=True
        )
        thread.start()
        
        return jsonify({
            "job_id": job.job_id,
            "status": job.status.value,
            "message": "Video generation started"
        }), 202
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_bp.route("/jobs/<job_id>", methods=["GET"])
def get_job_status(job_id: str):
    """Get the status of a job."""
    job = get_job(job_id)
    
    if not job:
        return jsonify({"error": "Job not found"}), 404
    
    return jsonify(job.to_dict())


@api_bp.route("/jobs/<job_id>/cancel", methods=["POST"])
def cancel_job(job_id: str):
    """Cancel a running job."""
    job = get_job(job_id)
    
    if not job:
        return jsonify({"error": "Job not found"}), 404
    
    if job.status in [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED]:
        return jsonify({"error": "Job already finished"}), 400
    
    job.update_status(JobStatus.CANCELLED, "Cancelled by user")
    update_job(job)
    
    return jsonify({"message": "Job cancelled", "job_id": job_id})


@api_bp.route("/video/<job_id>", methods=["GET"])
def download_video(job_id: str):
    """Download the generated video."""
    job = get_job(job_id)
    
    if not job:
        return jsonify({"error": "Job not found"}), 404
    
    if job.status != JobStatus.COMPLETED:
        return jsonify({"error": "Video not ready"}), 400
    
    if not job.output_path or not job.output_path.exists():
        return jsonify({"error": "Video file not found"}), 404
    
    return send_file(
        job.output_path,
        mimetype="video/mp4",
        as_attachment=True,
        download_name=f"video_{job_id[:8]}.mp4"
    )


@api_bp.route("/estimate", methods=["POST"])
def estimate_cost():
    """
    Estimate token usage and cost for a set of files.
    
    Request body:
    {
        "files": [{"filename": "...", "content": "..."}],
        "config": {...}
    }
    """
    try:
        data = request.get_json()
        files_data = data.get("files", [])
        
        # Simple estimation based on content length
        total_chars = sum(len(f.get("content", "")) for f in files_data)
        estimated_tokens = total_chars // 4  # Rough approximation
        
        # Estimate based on typical usage patterns
        flash_tokens = estimated_tokens * 3  # Analysis + script
        pro_tokens = estimated_tokens * 2    # Manim generation
        
        # Rough cost estimation (prices may vary)
        flash_cost = flash_tokens * 0.000001  # Very rough
        pro_cost = pro_tokens * 0.00001       # Very rough
        
        return jsonify({
            "estimated_tokens": {
                "flash": flash_tokens,
                "pro": pro_tokens,
                "total": flash_tokens + pro_tokens
            },
            "estimated_cost_usd": round(flash_cost + pro_cost, 4),
            "note": "This is a rough estimate. Actual usage may vary."
        })
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500
