"""
Browser Launcher Module (Updated)

Handles launching Chrome and Edge browsers with the Smart Assist extension.
Includes specialized logic to clear profile locks that prevent DevTools 
port 9222 from binding.
"""

import os
import sys
import time
import subprocess
import shutil
from typing import Optional, Any

from selenium import webdriver
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.edge.service import Service as EdgeService
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.edge.options import Options as EdgeOptions
from webdriver_manager.chrome import ChromeDriverManager
from webdriver_manager.microsoft import EdgeChromiumDriverManager

# ── Default profile paths ─────────────────────────────────────────────────────

def _default_chrome_user_data_dir() -> str:
    if sys.platform == "win32":
        return os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "User Data")
    elif sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/Google/Chrome")
    return os.path.expanduser("~/.config/google-chrome")

def _default_edge_user_data_dir() -> str:
    if sys.platform == "win32":
        return os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "User Data")
    elif sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/Microsoft Edge")
    return os.path.expanduser("~/.config/microsoft-edge")

# ── Executable discovery ──────────────────────────────────────────────────────

def _find_chrome_exe() -> str:
    if sys.platform == "win32":
        candidates = [
            os.path.join(os.environ.get("PROGRAMFILES", ""),      "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""),      "Google", "Chrome", "Application", "chrome.exe"),
        ]
    elif sys.platform == "darwin":
        candidates = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    else:
        candidates = ["/usr/bin/google-chrome", "/usr/bin/chromium-browser", "/usr/bin/chromium"]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    raise FileNotFoundError("Chrome executable not found.")

def _find_edge_exe() -> str:
    if sys.platform == "win32":
        candidates = [
            os.path.join(os.environ.get("PROGRAMFILES", ""),      "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""),      "Microsoft", "Edge", "Application", "msedge.exe"),
        ]
    elif sys.platform == "darwin":
        candidates = ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    else:
        candidates = ["/usr/bin/microsoft-edge", "/usr/bin/microsoft-edge-stable"]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    raise FileNotFoundError("Edge executable not found.")

# ── Kill helpers ──────────────────────────────────────────────────────────────

_KILL_NAMES = {
    "chrome": {"win32": ["chrome.exe"],  "darwin": ["Google Chrome"],  "linux": ["chrome", "chromium"]},
    "edge":   {"win32": ["msedge.exe"],  "darwin": ["Microsoft Edge"], "linux": ["microsoft-edge"]},
}

def _kill_existing_browser(browser_type: str) -> None:
    platform_key = "linux" if sys.platform not in ("win32", "darwin") else sys.platform
    names = _KILL_NAMES.get(browser_type, {}).get(platform_key, [])

    for name in names:
        try:
            if sys.platform == "win32":
                subprocess.call(["taskkill", "/F", "/IM", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                subprocess.call(["pkill", "-9", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

    deadline = time.time() + 10.0
    while time.time() < deadline:
        alive = False
        for name in names:
            try:
                if sys.platform == "win32":
                    out = subprocess.check_output(["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"]).decode(errors="ignore")
                    if name.lower() in out.lower(): alive = True; break
                else:
                    ret = subprocess.call(["pgrep", "-f", name], stdout=subprocess.DEVNULL)
                    if ret == 0: alive = True; break
            except Exception: pass
        if not alive: break
        time.sleep(0.4)
    time.sleep(1.0)
    print(f"[Browser] All {browser_type} processes confirmed dead.")

# ── Port / debug endpoint polling ────────────────────────────────────────────

def _wait_for_devtools(host: str, port: int, timeout: float = 20.0) -> bool:
    import urllib.request
    url = f"http://{host}:{port}/json/version"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as resp:
                if resp.status == 200: return True
        except Exception: pass
        time.sleep(0.5)
    return False

# ── Main class ────────────────────────────────────────────────────────────────

class BrowserLauncher:
    DEBUGGING_PORT = 9222

    def __init__(self):
        self.driver: Optional[Any] = None
        self.browser_type: Optional[str] = None
        self.current_url: Optional[str] = None
        self._browser_process: Optional[subprocess.Popen] = None

    def launch(
        self,
        browser: str,
        url: str,
        profile_directory: str = "Default",
        user_data_dir: Optional[str] = None,
        chrome_exe: Optional[str] = None,
        edge_exe: Optional[str] = None,
        port_timeout: float = 30.0,
        **kwargs  # Handle legacy args like extension_path, headless
    ) -> bool:
        self.browser_type = browser.lower()
        self.current_url = url

        try:
            _kill_existing_browser(self.browser_type)

            if self.browser_type == "chrome":
                exe = chrome_exe or _find_chrome_exe()
                real_profile_root = user_data_dir or _default_chrome_user_data_dir()
            elif self.browser_type == "edge":
                exe = edge_exe or _find_edge_exe()
                real_profile_root = user_data_dir or _default_edge_user_data_dir()
            else:
                return False

            self._browser_process = self._start_browser_process(
                exe, url, real_profile_root, profile_directory
            )

            print(f"[Browser] Waiting for DevTools on port {self.DEBUGGING_PORT}…")
            if not _wait_for_devtools("127.0.0.1", self.DEBUGGING_PORT, timeout=port_timeout):
                print(f"[Browser] Timed out — DevTools port {self.DEBUGGING_PORT} never responded.")
                return False

            if self.browser_type == "chrome":
                self.driver = self._attach_chrome()
            else:
                self.driver = self._attach_edge()

            self.driver.maximize_window()
            print(f"[Browser] {browser.capitalize()} ready.")
            return True

        except Exception as e:
            print(f"Error launching browser: {e}")
            return False

    def _start_browser_process(self, exe: str, url: str, user_data_dir: str, profile_directory: str) -> subprocess.Popen:
        # --- CRITICAL FIX: Clear SingletonLock ---
        # Chrome creates this file to prevent multiple instances from using the same profile.
        # If it's left behind after a crash/kill, port 9222 will NOT open.
        lock_path = os.path.join(user_data_dir, profile_directory, "SingletonLock")
        if os.path.exists(lock_path):
            try:
                os.remove(lock_path)
                print(f"[Browser] Removed stale lock: {lock_path}")
            except: pass

        cmd = [
            exe,
            f"--user-data-dir={user_data_dir}",
            f"--profile-directory={profile_directory}",
            f"--remote-debugging-port={self.DEBUGGING_PORT}",
            "--remote-allow-origins=*",
            "--remote-debugging-address=127.0.0.1",
            "--no-first-run",
            "--no-default-browser-check",
            "--start-maximized",
            url,
        ]
        
        launch_kwargs = {}
        if sys.platform == "win32":
            launch_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
            
        return subprocess.Popen(cmd, **launch_kwargs)

    def _attach_chrome(self) -> webdriver.Chrome:
        options = ChromeOptions()
        options.add_experimental_option("debuggerAddress", f"127.0.0.1:{self.DEBUGGING_PORT}")
        service = ChromeService(ChromeDriverManager().install())
        return webdriver.Chrome(service=service, options=options)

    def _attach_edge(self) -> webdriver.Edge:
        options = EdgeOptions()
        options.add_experimental_option("debuggerAddress", f"127.0.0.1:{self.DEBUGGING_PORT}")
        service = EdgeService(EdgeChromiumDriverManager().install())
        return webdriver.Edge(service=service, options=options)

    def close(self) -> None:
        if self.driver:
            try: self.driver.quit()
            except: pass
            self.driver = None
        if self._browser_process:
            try: self._browser_process.terminate()
            except: pass
            self._browser_process = None

    def is_open(self) -> bool:
        if not self.driver: return False
        try:
            _ = self.driver.current_url
            return True
        except: return False