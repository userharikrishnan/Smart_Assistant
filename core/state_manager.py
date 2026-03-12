"""
State Manager Module

Handles persistence and management of assistant state.
Each assistant maintains its own state file for tracking status,
last run time, and process ID.
"""

import json
import os
from typing import Dict, Optional, Any
from datetime import datetime


class StateManager:
    """
    Manages state persistence for assistant executors.
    
    State includes:
    - status: 'idle' or 'running'
    - last_run: timestamp of last execution
    - pid: process ID of running executor
    """
    
    def __init__(self, assistant_dir: str, assistant_name: str):
        """
        Initialize StateManager for an assistant.
        
        Args:
            assistant_dir: Path to assistant directory
            assistant_name: Name of the assistant (with UUID)
        """
        self.assistant_dir = assistant_dir
        self.assistant_name = assistant_name
        self.state_file = os.path.join(
            assistant_dir, 
            f"{assistant_name}_state.json"
        )
        self._ensure_state_file()
    
    def _ensure_state_file(self) -> None:
        """Create state file with default values if it doesn't exist."""
        if not os.path.exists(self.state_file):
            default_state = {
                "status": "idle",
                "last_run": "",
                "pid": None
            }
            self._write_state(default_state)
    
    def _write_state(self, state: Dict[str, Any]) -> None:
        """
        Write state to JSON file.
        
        Args:
            state: Dictionary containing state data
        """
        try:
            with open(self.state_file, 'w', encoding='utf-8') as f:
                json.dump(state, f, indent=2)
        except Exception as e:
            print(f"Error writing state file: {e}")
    
    def get_state(self) -> Dict[str, Any]:
        """
        Read current state from file.
        
        Returns:
            Dictionary containing current state
        """
        try:
            with open(self.state_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"Error reading state file: {e}")
            return {"status": "idle", "last_run": "", "pid": None}
    
    def set_status(self, status: str) -> None:
        """
        Update assistant status.
        
        Args:
            status: 'idle' or 'running'
        """
        state = self.get_state()
        state["status"] = status
        self._write_state(state)
    
    def get_status(self) -> str:
        """
        Get current assistant status.
        
        Returns:
            Current status string
        """
        return self.get_state().get("status", "idle")
    
    def set_last_run(self, timestamp: Optional[str] = None) -> None:
        """
        Update last run timestamp.
        
        Args:
            timestamp: ISO format timestamp (defaults to current time)
        """
        state = self.get_state()
        state["last_run"] = timestamp or datetime.now().isoformat()
        self._write_state(state)
    
    def get_last_run(self) -> str:
        """
        Get last run timestamp.
        
        Returns:
            ISO format timestamp string
        """
        return self.get_state().get("last_run", "")
    
    def set_pid(self, pid: Optional[int]) -> None:
        """
        Set process ID of running executor.
        
        Args:
            pid: Process ID or None if not running
        """
        state = self.get_state()
        state["pid"] = pid
        self._write_state(state)
    
    def get_pid(self) -> Optional[int]:
        """
        Get process ID of running executor.
        
        Returns:
            Process ID or None
        """
        return self.get_state().get("pid")
    
    def reset(self) -> None:
        """Reset state to default values."""
        self._write_state({
            "status": "idle",
            "last_run": "",
            "pid": None
        })
    
    def is_running(self) -> bool:
        """
        Check if assistant is currently running.
        
        Returns:
            True if status is 'running'
        """
        return self.get_status() == "running"
