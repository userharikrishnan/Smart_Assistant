#!/usr/bin/env python3
"""
Smart Assist v2 - Browser Workflow Automation
Entry point for the application.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.ui_controller import UIController


def main():
    print("=" * 55)
    print("  Smart Assist v2 - Browser Workflow Automation")
    print("=" * 55)
    print()

    try:
        app = UIController()
        app.run()
    except KeyboardInterrupt:
        print("\nApplication stopped.")
        sys.exit(0)
    except Exception as e:
        print(f"\nFatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()