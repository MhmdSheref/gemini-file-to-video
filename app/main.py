"""Flask application entry point."""

import os
from flask import Flask, render_template, send_from_directory
from flask_cors import CORS

from app.config import config
from app.routes.api import api_bp
from app.routes.status import status_bp


def create_app() -> Flask:
    """Create and configure the Flask application."""
    app = Flask(
        __name__,
        template_folder=str(config.BASE_DIR / "templates"),
        static_folder=str(config.BASE_DIR / "static")
    )
    
    # Enable CORS for local development
    CORS(app)
    
    # Configuration
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_FILE_SIZE * config.MAX_FILES
    app.config["SECRET_KEY"] = os.urandom(24)
    
    # Register blueprints
    app.register_blueprint(api_bp, url_prefix="/api")
    app.register_blueprint(status_bp, url_prefix="/api/status")
    
    # Main route
    @app.route("/")
    def index():
        """Serve the main page."""
        return render_template("index.html")
    
    # Serve output videos
    @app.route("/output/<path:filename>")
    def serve_output(filename):
        """Serve generated videos."""
        return send_from_directory(config.OUTPUT_DIR, filename)
    
    # Error handlers
    @app.errorhandler(400)
    def bad_request(error):
        return {"error": "Bad request", "message": str(error)}, 400
    
    @app.errorhandler(404)
    def not_found(error):
        return {"error": "Not found", "message": str(error)}, 404
    
    @app.errorhandler(500)
    def internal_error(error):
        return {"error": "Internal server error", "message": str(error)}, 500
    
    return app


if __name__ == "__main__":
    # Validate configuration
    errors = config.validate()
    if errors:
        print("Configuration errors:")
        for error in errors:
            print(f"  - {error}")
        print("\nPlease set the required environment variables in .env file")
    
    app = create_app()
    
    # IMPORTANT: Disable reloader to prevent restarts during Manim rendering
    # Manim's imports touch site-packages files which triggers watchdog restarts
    # This would clear the in-memory job storage and cause 404 errors
    # For development, restart manually when making code changes
    app.run(
        debug=True,
        host="0.0.0.0",
        port=5000,
        use_reloader=False  # Disabled to prevent job loss
    )
