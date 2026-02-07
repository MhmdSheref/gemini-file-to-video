"""Status routes for real-time updates."""

from flask import Blueprint, jsonify, Response
import json
import time

from app.models.job import get_job, JobStatus

status_bp = Blueprint("status", __name__)


@status_bp.route("/stream/<job_id>")
def stream_status(job_id: str):
    """
    Server-Sent Events stream for job status updates.
    
    Usage in JavaScript:
        const eventSource = new EventSource(`/api/status/stream/${jobId}`);
        eventSource.onmessage = (event) => {
            const data = JSON.parse(event.data);
            console.log(data.progress);
        };
    """
    def generate():
        last_status = None
        while True:
            job = get_job(job_id)
            
            if not job:
                yield f"data: {json.dumps({'error': 'Job not found'})}\n\n"
                break
            
            # Only send if status changed
            current = job.to_dict()
            if current != last_status:
                yield f"data: {json.dumps(current)}\n\n"
                last_status = current
            
            # Stop streaming if job is finished
            if job.status in [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED]:
                yield f"data: {json.dumps({'finished': True, **current})}\n\n"
                break
            
            time.sleep(0.5)  # Poll every 500ms
    
    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


@status_bp.route("/health")
def health_check():
    """Health check endpoint."""
    return jsonify({
        "status": "healthy",
        "timestamp": time.time()
    })
