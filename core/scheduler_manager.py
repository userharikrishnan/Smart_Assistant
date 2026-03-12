"""
Scheduler Manager Module

Manages scheduling configuration for assistant execution.
Handles schedule JSON files and schedule validation.
"""

import json
import os
from typing import Dict, Any, Optional
from datetime import datetime, time


class SchedulerManager:
    """
    Manages scheduling for assistant executors.
    
    Schedule format:
    {
        "enabled": false,
        "start_date": "YYYY-MM-DD",
        "end_date": "YYYY-MM-DD",
        "time": "HH:MM",
        "days_of_week": [0, 1, 2, 3, 4, 5, 6]  # Optional
    }
    """
    
    def __init__(self, assistant_dir: str, assistant_name: str):
        """
        Initialize scheduler manager for an assistant.
        
        Args:
            assistant_dir: Path to assistant directory
            assistant_name: Name of the assistant
        """
        self.assistant_dir = assistant_dir
        self.assistant_name = assistant_name
        self.schedule_file = os.path.join(
            assistant_dir,
            f"{assistant_name}_schedule.json"
        )
        self._ensure_schedule_file()
    
    def _ensure_schedule_file(self) -> None:
        """Create schedule file with default values if it doesn't exist."""
        if not os.path.exists(self.schedule_file):
            default_schedule = {
                "enabled": False,
                "start_date": "",
                "end_date": "",
                "time": "18:30",
                "days_of_week": [0, 1, 2, 3, 4, 5, 6]  # All days by default
            }
            self._write_schedule(default_schedule)
    
    def _write_schedule(self, schedule: Dict[str, Any]) -> None:
        """
        Write schedule to JSON file.
        
        Args:
            schedule: Schedule dictionary
        """
        try:
            with open(self.schedule_file, 'w', encoding='utf-8') as f:
                json.dump(schedule, f, indent=2)
        except Exception as e:
            print(f"Error writing schedule file: {e}")
    
    def get_schedule(self) -> Dict[str, Any]:
        """
        Read current schedule from file.
        
        Returns:
            Schedule dictionary
        """
        try:
            with open(self.schedule_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"Error reading schedule file: {e}")
            return {
                "enabled": False,
                "start_date": "",
                "end_date": "",
                "time": "18:30",
                "days_of_week": [0, 1, 2, 3, 4, 5, 6]
            }
    
    def set_schedule(
        self,
        enabled: bool,
        time_str: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        days_of_week: Optional[list] = None
    ) -> None:
        """
        Update schedule configuration.
        
        Args:
            enabled: Whether schedule is enabled
            time_str: Time in HH:MM format
            start_date: Start date in YYYY-MM-DD format
            end_date: End date in YYYY-MM-DD format
            days_of_week: List of day numbers (0=Monday, 6=Sunday)
        """
        schedule = self.get_schedule()
        schedule["enabled"] = enabled
        schedule["time"] = time_str
        
        if start_date is not None:
            schedule["start_date"] = start_date
        
        if end_date is not None:
            schedule["end_date"] = end_date
        
        if days_of_week is not None:
            schedule["days_of_week"] = days_of_week
        
        self._write_schedule(schedule)
    
    def enable_schedule(self) -> None:
        """Enable scheduled execution."""
        schedule = self.get_schedule()
        schedule["enabled"] = True
        self._write_schedule(schedule)
    
    def disable_schedule(self) -> None:
        """Disable scheduled execution."""
        schedule = self.get_schedule()
        schedule["enabled"] = False
        self._write_schedule(schedule)
    
    def is_enabled(self) -> bool:
        """
        Check if schedule is enabled.
        
        Returns:
            True if schedule is enabled
        """
        return self.get_schedule().get("enabled", False)
    
    def get_scheduled_time(self) -> str:
        """
        Get scheduled time.
        
        Returns:
            Time string in HH:MM format
        """
        return self.get_schedule().get("time", "18:30")
    
    def should_run_now(self) -> bool:
        """
        Check if assistant should run now based on schedule.
        
        Returns:
            True if current time matches schedule
        """
        schedule = self.get_schedule()
        
        if not schedule.get("enabled", False):
            return False
        
        now = datetime.now()
        
        # Check day of week
        days_of_week = schedule.get("days_of_week", [0, 1, 2, 3, 4, 5, 6])
        if now.weekday() not in days_of_week:
            return False
        
        # Check date range
        start_date = schedule.get("start_date", "")
        end_date = schedule.get("end_date", "")
        
        if start_date:
            start = datetime.strptime(start_date, "%Y-%m-%d")
            if now.date() < start.date():
                return False
        
        if end_date:
            end = datetime.strptime(end_date, "%Y-%m-%d")
            if now.date() > end.date():
                return False
        
        # Check time (within 1 minute window)
        time_str = schedule.get("time", "")
        if not time_str:
            return False
        
        try:
            scheduled_time = datetime.strptime(time_str, "%H:%M").time()
            current_time = now.time()
            
            # Check if current time is within 1 minute of scheduled time
            scheduled_minutes = scheduled_time.hour * 60 + scheduled_time.minute
            current_minutes = current_time.hour * 60 + current_time.minute
            
            return abs(scheduled_minutes - current_minutes) <= 1
            
        except ValueError:
            return False
    
    def get_next_run_time(self) -> Optional[str]:
        """
        Get next scheduled run time.
        
        Returns:
            ISO format datetime string or None
        """
        schedule = self.get_schedule()
        
        if not schedule.get("enabled", False):
            return None
        
        time_str = schedule.get("time", "")
        if not time_str:
            return None
        
        try:
            now = datetime.now()
            scheduled_time = datetime.strptime(time_str, "%H:%M").time()
            
            # Create next run datetime for today
            next_run = datetime.combine(now.date(), scheduled_time)
            
            # If time has passed, schedule for tomorrow
            if next_run <= now:
                from datetime import timedelta
                next_run += timedelta(days=1)
            
            return next_run.isoformat()
            
        except ValueError:
            return None
    
    def reset(self) -> None:
        """Reset schedule to default values."""
        self._write_schedule({
            "enabled": False,
            "start_date": "",
            "end_date": "",
            "time": "18:30",
            "days_of_week": [0, 1, 2, 3, 4, 5, 6]
        })
