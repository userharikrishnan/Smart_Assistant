"""
Webhook Server Module

Flask-based HTTP server that receives element metadata from the browser extension
and serves workflow data for execution.
Runs on localhost and accepts POST requests with element data and GET requests for workflows.
"""

import json
import os
import threading
from typing import Dict, Any, Optional, Callable
from flask import Flask, request, jsonify


class WebhookServer:
    """
    HTTP server for receiving element metadata from browser extension
    and serving workflow data for execution.
    
    Endpoints:
    - POST /webhook: Receives element metadata
    - GET /workflow/<assistant>: Returns workflow JSON for execution
    - POST /execute/<assistant>: Triggers execution (placeholder)
    - GET /health: Health check endpoint
    - GET /status: Returns current recording status
    - POST /start: Start recording (sets recording_active=True, mode=None)
    - POST /stop: Stop recording (sets recording_active=False, mode=None)
    - POST /mode/<mode>: Set recording mode ('click' or 'input')
    """
    
    def __init__(self, port: int = 5000):
        """
        Initialize webhook server.
        
        Args:
            port: Port number to listen on (default: 5000)
        """
        self.port = port
        self.app = Flask(__name__)
        self._setup_routes()
        
        # Callback function for when element data is received
        self.on_element_received: Optional[Callable[[Dict[str, Any]], None]] = None
        
        # Recording state
        self.recording_active = False          # True if a recording session is active
        self.recording_mode: Optional[str] = None  # 'click' or 'input' (only if active)
        
        # Server thread
        self.server_thread: Optional[threading.Thread] = None
        self.is_running = False
        
        # Base path for assistants
        self.assistants_base_path = "Assistants"
    
    def _setup_routes(self) -> None:
        """Configure Flask routes."""
        
        @self.app.after_request
        def after_request(response):
            """Add CORS headers to allow extension to call endpoints."""
            response.headers.add('Access-Control-Allow-Origin', '*')
            response.headers.add('Access-Control-Allow-Headers', 'Content-Type')
            response.headers.add('Access-Control-Allow-Methods', 'GET, POST')
            return response
        
        @self.app.route('/webhook', methods=['POST'])
        def webhook():
            """
            Receive element metadata from browser extension.
            
            Expected JSON payload:
            {
                "selectors": {...},
                "tag_name": "...",
                "text_content": "...",
                "bounding_rect": {...},
                "page_url": "...",
                "input_label": "..."
            }
            """
            try:
                data = request.get_json()
                if not data:
                    return jsonify({"error": "No JSON data received"}), 400
                
                # Add recording mode to data
                data['mode'] = self.recording_mode
                
                # Call the callback if registered
                if self.on_element_received:
                    self.on_element_received(data)
                
                return jsonify({
                    "status": "success",
                    "message": "Element data received",
                    "mode": self.recording_mode
                }), 200
                
            except Exception as e:
                return jsonify({"error": str(e)}), 500
        
        @self.app.route('/workflow/<assistant>', methods=['GET'])
        def get_workflow(assistant: str):
            """
            Get workflow JSON for execution.
            
            Args:
                assistant: Assistant name (with UUID)
                
            Returns:
                Workflow JSON
            """
            try:
                workflow_path = os.path.join(
                    self.assistants_base_path,
                    assistant,
                    f"{assistant}_workflow.json"
                )
                
                if not os.path.exists(workflow_path):
                    return jsonify({"error": "Workflow not found"}), 404
                
                with open(workflow_path, 'r', encoding='utf-8') as f:
                    workflow = json.load(f)
                
                return jsonify(workflow), 200
                
            except Exception as e:
                return jsonify({"error": str(e)}), 500
        
        @self.app.route('/execute/<assistant>', methods=['POST'])
        def execute_workflow(assistant: str):
            """
            Trigger workflow execution (placeholder - actual execution happens in extension).
            
            Args:
                assistant: Assistant name (with UUID)
            """
            try:
                data = request.get_json() or {}
                
                # This endpoint just acknowledges the request
                # Actual execution is handled by the extension
                return jsonify({
                    "status": "success",
                    "message": f"Execution triggered for {assistant}",
                    "input_values": data.get('input_values', {})
                }), 200
                
            except Exception as e:
                return jsonify({"error": str(e)}), 500
        
        @self.app.route('/health', methods=['GET'])
        def health():
            """Health check endpoint."""
            return jsonify({
                "status": "healthy",
                "recording_active": self.recording_active,
                "recording_mode": self.recording_mode
            }), 200
        
        @self.app.route('/status', methods=['GET'])
        def status():
            """Get current recording status."""
            return jsonify({
                "is_recording": self.recording_active,
                "mode": self.recording_mode
            }), 200
        
        @self.app.route('/start', methods=['POST'])
        def start_recording():
            """Start a recording session."""
            self.recording_active = True
            self.recording_mode = None
            return jsonify({
                "status": "success",
                "is_recording": True,
                "mode": None
            }), 200
        
        @self.app.route('/stop', methods=['POST'])
        def stop_recording():
            """Stop the current recording session."""
            self.recording_active = False
            self.recording_mode = None
            return jsonify({
                "status": "success",
                "is_recording": False,
                "mode": None
            }), 200
        
        @self.app.route('/mode/<mode>', methods=['POST'])
        def set_mode(mode: str):
            """
            Set recording mode.
            
            Args:
                mode: 'click' or 'input'
            """
            if not self.recording_active:
                return jsonify({"error": "No active recording session"}), 400
            
            if mode not in ['click', 'input']:
                return jsonify({"error": "Invalid mode"}), 400
            
            self.recording_mode = mode
            return jsonify({
                "status": "success",
                "mode": self.recording_mode
            }), 200
    
    def set_element_callback(self, callback: Callable[[Dict[str, Any]], None]) -> None:
        """
        Register callback for element data reception.
        
        Args:
            callback: Function to call when element data is received
        """
        self.on_element_received = callback
    
    def set_mode(self, mode: Optional[str]) -> None:
        """
        Set recording mode (called from RecorderEngine).
        
        Args:
            mode: 'click', 'input', or None to clear mode
        """
        self.recording_mode = mode
    
    def start(self) -> None:
        """Start the webhook server in a background thread."""
        if self.is_running:
            return
        
        self.is_running = True
        self.server_thread = threading.Thread(
            target=self._run_server,
            daemon=True
        )
        self.server_thread.start()
        print(f"Webhook server started on port {self.port}")
    
    def _run_server(self) -> None:
        """Internal method to run Flask server."""
        try:
            self.app.run(
                host='127.0.0.1',
                port=self.port,
                debug=False,
                use_reloader=False
            )
        except Exception as e:
            print(f"Webhook server error: {e}")
            self.is_running = False
    
    def stop(self) -> None:
        """Stop the webhook server."""
        self.is_running = False
        self.recording_active = False
        self.recording_mode = None
        # Note: Flask doesn't have a clean shutdown mechanism
        # The thread will be terminated when main process exits
        print("Webhook server stopped")
    
    def get_url(self) -> str:
        """
        Get webhook URL for browser extension.
        
        Returns:
            Full URL to webhook endpoint
        """
        return f"http://localhost:{self.port}/webhook"