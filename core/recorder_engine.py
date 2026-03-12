"""
Recorder Engine Module

Orchestrates the recording process. Python only starts the webhook server
and opens the browser. The extension handles element capture and recording.
"""

import os
import webbrowser
from typing import Dict, Any, Optional, Callable
from .webhook_server import WebhookServer
from .workflow_manager import WorkflowManager
from .element_selector import ElementSelector


class RecorderEngine:
    """
    Main recording engine that coordinates recording activities.
    
    Responsibilities:
    - Start webhook server for element capture
    - Open browser for user interaction
    - Process captured elements
    - Build workflow actions
    """
    
    def __init__(
        self,
        workflow_manager: WorkflowManager,
        webhook_port: int = 5000
    ):
        """
        Initialize recorder engine.
        
        Args:
            workflow_manager: WorkflowManager instance
            webhook_port: Port for webhook server
        """
        self.workflow_manager = workflow_manager
        self.webhook_server = WebhookServer(webhook_port)
        self.element_selector = ElementSelector()
        
        # Recording state
        self.is_recording = False
        self.current_mode: Optional[str] = None  # 'click' or 'input'
        
        # Callbacks
        self.on_action_added: Optional[Callable[[str, Dict], None]] = None
        self.on_element_captured: Optional[Callable[[Dict], None]] = None
        
        # Setup webhook callback
        self.webhook_server.set_element_callback(self._on_element_received)
    
    def start_recording(
        self,
        browser: str,
        url: str,
        extension_path: Optional[str] = None
    ) -> bool:
        """
        Start a new recording session.
        
        Args:
            browser: 'chrome' or 'edge' (used for browser opening)
            url: Target URL
            extension_path: Path to browser extension (ignored, extension handles itself)
            
        Returns:
            True if recording started successfully
        """
        try:
            # Start webhook server first
            self.webhook_server.start()
            
            # Mark recording as active on the server
            self.webhook_server.recording_active = True
            self.webhook_server.recording_mode = None
            
            # Initialize workflow
            self.workflow_manager.start_recording(browser, url)
            
            # Open browser (extension will handle the rest)
            webbrowser.open(url)
            
            self.is_recording = True
            print(f"Recording started: {browser} -> {url}")
            return True
            
        except Exception as e:
            print(f"Error starting recording: {e}")
            self.stop_recording()
            return False
    
    def stop_recording(self) -> None:
        """Stop current recording session."""
        self.is_recording = False
        self.current_mode = None
        
        # Update server state
        self.webhook_server.recording_active = False
        self.webhook_server.recording_mode = None
        
        # Stop webhook server
        self.webhook_server.stop()
        
        print("Recording stopped")
    
    def set_mode(self, mode: Optional[str]) -> None:
        """
        Set recording mode.
        
        Args:
            mode: 'click', 'input', or None
        """
        self.current_mode = mode
        # Only update server if recording is active
        if self.webhook_server.recording_active:
            self.webhook_server.recording_mode = mode
        print(f"Recording mode set to: {mode}")
    
    def _on_element_received(self, data: Dict[str, Any]) -> None:
        """
        Handle element data received from browser extension.
        
        Args:
            data: Element metadata from extension
        """
        try:
            # Parse payload
            parsed = self.element_selector.parse_extension_payload(data)
            mode = parsed.get('mode', 'click')
            
            # Generate selectors
            selectors = self.element_selector.generate_selectors(
                tag_name=parsed.get('tag_name', ''),
                attributes=parsed.get('selectors', {}),
                text_content=parsed.get('text_content', ''),
                dom_path=parsed.get('selectors', {}).get('dom_path', '')
            )
            
            # Add action based on mode
            if mode == 'input':
                label = parsed.get('input_label', 'Unnamed Field')
                self.workflow_manager.add_input_action(
                    selectors.to_dict(),
                    label
                )
                action_type = "input"
            else:
                self.workflow_manager.add_click_action(selectors.to_dict())
                action_type = "click"
            
            # Notify callbacks
            if self.on_action_added:
                self.on_action_added(action_type, selectors.to_dict())
            
            if self.on_element_captured:
                self.on_element_captured(parsed)
            
            print(f"Captured {mode} action: {parsed.get('tag_name')}")
            
        except Exception as e:
            print(f"Error processing element data: {e}")
    
    def get_action_count(self) -> int:
        """
        Get number of captured actions.
        
        Returns:
            Action count
        """
        return self.workflow_manager.get_action_count()
    
    def save_recording(self, assistant_name: str) -> Optional[str]:
        """
        Save current recording as assistant.
        
        Args:
            assistant_name: Name for the assistant
            
        Returns:
            Path to saved workflow or None
        """
        return self.workflow_manager.save_workflow(assistant_name)
    
    def is_browser_open(self) -> bool:
        """
        Check if browser is still open (simplified - returns recording state).
        
        Returns:
            True if recording is active
        """
        return self.is_recording
    
    def get_webhook_url(self) -> str:
        """
        Get webhook URL for browser extension.
        
        Returns:
            Webhook URL string
        """
        return self.webhook_server.get_url()