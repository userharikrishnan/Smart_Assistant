"""
Workflow Manager Module

Handles creation, loading, and management of workflow JSON files.
Workflows store recorded browser actions for replay.
"""

import json
import os
import uuid
from typing import Dict, List, Any, Optional
from datetime import datetime


class WorkflowManager:
    """
    Manages workflow JSON files for recorded assistants.
    
    Workflow structure:
    {
        "assistant_name": "name_uuid",
        "browser": "chrome|edge",
        "url": "https://...",
        "created_at": "ISO timestamp",
        "actions": [
            {
                "type": "click|input",
                "selectors": {...},
                "label": "..."  # For input actions
            }
        ]
    }
    """
    
    def __init__(self, assistants_dir: str = "Assistants"):
        """
        Initialize workflow manager.
        
        Args:
            assistants_dir: Path to Assistants directory
        """
        self.assistants_dir = assistants_dir
        self.current_workflow: Dict[str, Any] = {}
        self.current_actions: List[Dict[str, Any]] = []
    
    def start_recording(
        self, 
        browser: str, 
        url: str,
        assistant_name: Optional[str] = None
    ) -> None:
        """
        Start a new recording session.
        
        Args:
            browser: Browser type ('chrome' or 'edge')
            url: Target URL
            assistant_name: Optional initial assistant name
        """
        self.current_workflow = {
            "assistant_name": assistant_name or "unnamed",
            "browser": browser,
            "url": url,
            "created_at": datetime.now().isoformat(),
            "actions": []
        }
        self.current_actions = []
    
    def add_click_action(self, selectors: Dict[str, Any]) -> None:
        """
        Add a click action to current workflow.
        
        Args:
            selectors: Element selectors dictionary
        """
        action = {
            "type": "click",
            "selectors": selectors,
            "timestamp": datetime.now().isoformat()
        }
        self.current_actions.append(action)
    
    def add_input_action(
        self, 
        selectors: Dict[str, Any], 
        label: str
    ) -> None:
        """
        Add an input action to current workflow.
        
        Args:
            selectors: Element selectors dictionary
            label: Human-readable field label
        """
        action = {
            "type": "input",
            "label": label,
            "selectors": selectors,
            "timestamp": datetime.now().isoformat()
        }
        self.current_actions.append(action)
    
    def save_workflow(self, assistant_name: str) -> Optional[str]:
        """
        Save current workflow to file.
        
        Args:
            assistant_name: Name for the assistant
            
        Returns:
            Path to saved workflow file or None on error
        """
        try:
            # Generate UUID
            short_uuid = uuid.uuid4().hex[:6]
            full_name = f"{assistant_name}_{short_uuid}"
            
            # Update workflow
            self.current_workflow["assistant_name"] = full_name
            self.current_workflow["actions"] = self.current_actions
            
            # Create assistant directory
            assistant_dir = os.path.join(self.assistants_dir, full_name)
            os.makedirs(assistant_dir, exist_ok=True)
            
            # Save workflow JSON
            workflow_file = os.path.join(
                assistant_dir, 
                f"{full_name}_workflow.json"
            )
            
            with open(workflow_file, 'w', encoding='utf-8') as f:
                json.dump(self.current_workflow, f, indent=2)
            
            print(f"Workflow saved to: {workflow_file}")
            return workflow_file
            
        except Exception as e:
            print(f"Error saving workflow: {e}")
            return None
    
    def load_workflow(self, workflow_path: str) -> Optional[Dict[str, Any]]:
        """
        Load workflow from file.
        
        Args:
            workflow_path: Path to workflow JSON file
            
        Returns:
            Workflow dictionary or None on error
        """
        try:
            with open(workflow_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"Error loading workflow: {e}")
            return None
    
    def get_workflow_path(self, assistant_name: str) -> str:
        """
        Get path to workflow file for an assistant.
        
        Args:
            assistant_name: Full assistant name with UUID
            
        Returns:
            Path to workflow JSON file
        """
        return os.path.join(
            self.assistants_dir,
            assistant_name,
            f"{assistant_name}_workflow.json"
        )
    
    def list_assistants(self) -> List[Dict[str, str]]:
        """
        List all recorded assistants.
        
        Returns:
            List of assistant info dictionaries
        """
        assistants = []
        
        try:
            if not os.path.exists(self.assistants_dir):
                return assistants
            
            for item in os.listdir(self.assistants_dir):
                item_path = os.path.join(self.assistants_dir, item)
                
                if os.path.isdir(item_path):
                    workflow_file = os.path.join(
                        item_path, 
                        f"{item}_workflow.json"
                    )
                    
                    if os.path.exists(workflow_file):
                        workflow = self.load_workflow(workflow_file)
                        if workflow:
                            assistants.append({
                                "name": item,
                                "display_name": item.split('_')[0],
                                "created": workflow.get('created_at', ''),
                                "browser": workflow.get('browser', ''),
                                "url": workflow.get('url', ''),
                                "action_count": len(workflow.get('actions', []))
                            })
        
        except Exception as e:
            print(f"Error listing assistants: {e}")
        
        return assistants
    
    def delete_assistant(self, assistant_name: str) -> bool:
        """
        Delete an assistant and all its files.
        
        Args:
            assistant_name: Full assistant name with UUID
            
        Returns:
            True if deleted successfully
        """
        try:
            import shutil
            assistant_dir = os.path.join(self.assistants_dir, assistant_name)
            
            if os.path.exists(assistant_dir):
                shutil.rmtree(assistant_dir)
                return True
            
            return False
            
        except Exception as e:
            print(f"Error deleting assistant: {e}")
            return False
    
    def get_action_count(self) -> int:
        """
        Get number of actions in current recording.
        
        Returns:
            Action count
        """
        return len(self.current_actions)
    
    def clear_recording(self) -> None:
        """Clear current recording data."""
        self.current_workflow = {}
        self.current_actions = []
