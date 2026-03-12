"""
UI Controller v2

Main application window. Uses standard tk.Button throughout for full
Windows / macOS / Linux compatibility. No Canvas widgets, no emoji.
"""

import json
import os
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog
from typing import Dict, Optional

from .recorder_engine import RecorderEngine
from .workflow_manager import WorkflowManager
from .executor_generator import ExecutorGenerator
from .assistant_ui import AssistantUI


# Colour palette
C_BG    = "#1e1e2e"
C_PANEL = "#2a2a3e"
C_ACCENT = "#7c6af7"
C_GREEN  = "#3fb950"
C_RED    = "#f85149"
C_AMBER  = "#d29922"
C_TEXT   = "#cdd6f4"
C_MUTED  = "#6c7086"
C_ACTIVE = "#45475a"
C_HOVER  = "#313244"


def _btn(parent, text, command, bg, fg=C_TEXT, width=10, font_size=9, bold=False, pady=5):
    weight = "bold" if bold else "normal"
    return tk.Button(
        parent, text=text, command=command,
        bg=bg, fg=fg, activebackground=bg, activeforeground=fg,
        relief=tk.FLAT, bd=0, padx=6, pady=pady,
        font=("Segoe UI", font_size, weight),
        cursor="hand2", width=width,
    )


class UIController:
    """Main Smart Assist v2 application window."""

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Smart Assist v2")
        self.root.geometry("400x580")
        self.root.resizable(False, False)
        self.root.configure(bg=C_BG)

        self.is_recording      = False
        self.click_mode_active = False
        self.input_mode_active = False
        self.selected_browser  = tk.StringVar(value="chrome")
        self.target_url        = tk.StringVar(
            value="https://dev.azure.com/Digital-Worker-Services/Bots.services"
        )

        self.workflow_manager   = WorkflowManager("Assistants")
        self.executor_generator = ExecutorGenerator("Assistants")
        self.recorder_engine: Optional[RecorderEngine] = None
        self._assistant_windows: Dict[str, AssistantUI] = {}

        self._build_ui()
        self.refresh_assistants()

    # ------------------------------------------------------------------ build

    def _build_ui(self):
        root = self.root

        # Header
        hdr = tk.Frame(root, bg=C_ACCENT)
        hdr.pack(fill=tk.X)
        tk.Label(hdr, text="Smart Assist  v2",
                 bg=C_ACCENT, fg="#ffffff",
                 font=("Segoe UI", 14, "bold")).pack(pady=10)

        # Recording panel
        rec = tk.Frame(root, bg=C_PANEL, padx=12, pady=10)
        rec.pack(fill=tk.X, padx=10, pady=(10, 4))

        tk.Label(rec, text="RECORDING", bg=C_PANEL, fg=C_MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor=tk.W)

        # URL row
        url_row = tk.Frame(rec, bg=C_PANEL)
        url_row.pack(fill=tk.X, pady=(6, 0))
        tk.Label(url_row, text="URL:", bg=C_PANEL, fg=C_TEXT,
                 font=("Segoe UI", 9)).pack(side=tk.LEFT)
        tk.Entry(
            url_row, textvariable=self.target_url,
            bg=C_ACTIVE, fg=C_TEXT, insertbackground=C_TEXT,
            relief=tk.FLAT, font=("Segoe UI", 9),
            highlightthickness=1, highlightbackground=C_ACTIVE,
            highlightcolor=C_ACCENT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0))

        # Browser radio
        br_row = tk.Frame(rec, bg=C_PANEL)
        br_row.pack(fill=tk.X, pady=(8, 0))
        tk.Label(br_row, text="Browser:", bg=C_PANEL, fg=C_TEXT,
                 font=("Segoe UI", 9)).pack(side=tk.LEFT)
        for val, lbl in (("chrome", "Chrome"), ("edge", "Edge")):
            tk.Radiobutton(
                br_row, text=lbl,
                variable=self.selected_browser, value=val,
                bg=C_PANEL, fg=C_TEXT, selectcolor=C_ACTIVE,
                activebackground=C_PANEL, activeforeground=C_TEXT,
                font=("Segoe UI", 9),
            ).pack(side=tk.LEFT, padx=(10, 0))

        # Action buttons
        btn_row = tk.Frame(rec, bg=C_PANEL)
        btn_row.pack(fill=tk.X, pady=(10, 4))

        self.capture_btn = _btn(btn_row, "Capture", self._on_capture_click,
                                bg=C_GREEN, fg="#0d1117", width=10, bold=True)
        self.capture_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.click_btn = _btn(btn_row, "Click", self._on_click_toggle,
                              bg=C_ACTIVE, fg=C_TEXT, width=8)
        self.click_btn.config(state=tk.DISABLED)
        self.click_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.input_btn = _btn(btn_row, "Input", self._on_input_toggle,
                              bg=C_ACTIVE, fg=C_TEXT, width=8)
        self.input_btn.config(state=tk.DISABLED)
        self.input_btn.pack(side=tk.LEFT)

        # Status
        self.status_var = tk.StringVar(value="Idle")
        tk.Label(rec, textvariable=self.status_var,
                 bg=C_PANEL, fg=C_MUTED, font=("Segoe UI", 8)
                 ).pack(anchor=tk.W, pady=(4, 0))

        # Assistants header
        asst_hdr = tk.Frame(root, bg=C_BG)
        asst_hdr.pack(fill=tk.X, padx=10, pady=(10, 2))
        tk.Label(asst_hdr, text="ASSISTANTS", bg=C_BG, fg=C_MUTED,
                 font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
        tk.Button(asst_hdr, text="Refresh",
                  bg=C_BG, fg=C_MUTED, activebackground=C_BG,
                  relief=tk.FLAT, font=("Segoe UI", 8), cursor="hand2",
                  command=self.refresh_assistants).pack(side=tk.RIGHT)

        # Scrollable list
        list_outer = tk.Frame(root, bg=C_BG)
        list_outer.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        self.list_canvas = tk.Canvas(list_outer, bg=C_BG, highlightthickness=0)
        scrollbar = tk.Scrollbar(list_outer, orient=tk.VERTICAL,
                                  command=self.list_canvas.yview)
        self.asst_inner = tk.Frame(self.list_canvas, bg=C_BG)

        self.asst_inner.bind(
            "<Configure>",
            lambda e: self.list_canvas.configure(
                scrollregion=self.list_canvas.bbox("all"))
        )
        self.list_canvas.create_window((0, 0), window=self.asst_inner,
                                        anchor=tk.NW, width=358)
        self.list_canvas.configure(yscrollcommand=scrollbar.set)
        self.list_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.list_canvas.bind_all(
            "<MouseWheel>",
            lambda e: self.list_canvas.yview_scroll(-1*(e.delta//120), "units")
        )

    # ----------------------------------------------------------- recording

    def _on_capture_click(self):
        if not self.is_recording:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self):
        self._set_status("Launching browser...")
        self.capture_btn.config(text="Launching...", state=tk.DISABLED,
                                bg=C_MUTED, fg=C_TEXT)
        self.root.config(cursor="wait")
        self.root.update()

        browser = self.selected_browser.get()
        url     = self.target_url.get()

        def worker():
            try:
                recorder = RecorderEngine(self.workflow_manager)
                success  = recorder.start_recording(browser=browser, url=url)
            except Exception as exc:
                success, recorder = False, None
                self.root.after(0, lambda: messagebox.showerror(
                    "Error", f"Failed to start recording:\n{exc}"))
            self.root.after(0, lambda: self._on_launch_done(recorder, success))

        threading.Thread(target=worker, daemon=True).start()

    def _on_launch_done(self, recorder, success):
        self.root.config(cursor="")
        if success and recorder:
            self.recorder_engine = recorder
            self.is_recording    = True
            self.capture_btn.config(text="Stop", state=tk.NORMAL,
                                    bg=C_RED, fg="#ffffff",
                                    activebackground=C_RED)
            self.click_btn.config(state=tk.NORMAL)
            self.input_btn.config(state=tk.NORMAL)
            self._set_status("Recording  -  choose Click or Input mode")
        else:
            self.capture_btn.config(text="Capture", state=tk.NORMAL,
                                    bg=C_GREEN, fg="#0d1117",
                                    activebackground=C_GREEN)
            self._set_status("Launch failed - check browser installation")

    def _stop_recording(self):
        assistant_name = simpledialog.askstring(
            "Save Assistant", "Enter a name for this assistant:",
            parent=self.root)
        if not assistant_name:
            return

        if self.recorder_engine:
            self.recorder_engine.stop_recording()

        workflow_path = self.workflow_manager.save_workflow(assistant_name)
        if workflow_path:
            workflow = self.workflow_manager.load_workflow(workflow_path)
            if workflow:
                full_name = workflow["assistant_name"]
                self._create_support_files(full_name, workflow)
                messagebox.showinfo("Saved",
                    f"Assistant '{assistant_name}' saved with "
                    f"{len(workflow['actions'])} actions.")

        self.is_recording      = False
        self.click_mode_active = False
        self.input_mode_active = False
        self.capture_btn.config(text="Capture", state=tk.NORMAL,
                                bg=C_GREEN, fg="#0d1117",
                                activebackground=C_GREEN)
        self.click_btn.config(state=tk.DISABLED, bg=C_ACTIVE, fg=C_TEXT,
                               activebackground=C_ACTIVE)
        self.input_btn.config(state=tk.DISABLED, bg=C_ACTIVE, fg=C_TEXT,
                               activebackground=C_ACTIVE)
        self._set_status("Idle")
        self.refresh_assistants()

    def _on_click_toggle(self):
        if not self.is_recording or not self.recorder_engine:
            return
        self.click_mode_active = not self.click_mode_active
        self.input_mode_active = False

        if self.click_mode_active:
            self.recorder_engine.set_mode("click")
            self.click_btn.config(bg=C_ACCENT, fg="#ffffff",
                                   activebackground=C_ACCENT)
            self.input_btn.config(bg=C_ACTIVE, fg=C_TEXT,
                                   activebackground=C_ACTIVE)
            self._set_status("Click mode  -  click elements in the browser")
        else:
            self.recorder_engine.set_mode(None)
            self.click_btn.config(bg=C_ACTIVE, fg=C_TEXT,
                                   activebackground=C_ACTIVE)
            self._set_status("Recording  -  choose a mode")

    def _on_input_toggle(self):
        if not self.is_recording or not self.recorder_engine:
            return
        self.input_mode_active = not self.input_mode_active
        self.click_mode_active = False

        if self.input_mode_active:
            self.recorder_engine.set_mode("input")
            self.input_btn.config(bg=C_AMBER, fg="#0d1117",
                                   activebackground=C_AMBER)
            self.click_btn.config(bg=C_ACTIVE, fg=C_TEXT,
                                   activebackground=C_ACTIVE)
            self._set_status("Input mode  -  click input fields in the browser")
        else:
            self.recorder_engine.set_mode(None)
            self.input_btn.config(bg=C_ACTIVE, fg=C_TEXT,
                                   activebackground=C_ACTIVE)
            self._set_status("Recording  -  choose a mode")

    def _set_status(self, msg: str):
        self.status_var.set(msg)

    # -------------------------------------------------- support file creation

    def _create_support_files(self, full_name: str, workflow: dict):
        import datetime
        assistant_dir = os.path.join("Assistants", full_name)
        os.makedirs(assistant_dir, exist_ok=True)

        sf = os.path.join(assistant_dir, f"{full_name}_schedule.json")
        if not os.path.exists(sf):
            with open(sf, "w", encoding="utf-8") as f:
                json.dump({"enabled": False, "start_date": "", "end_date": "",
                            "time": "18:30", "days_of_week": list(range(7))},
                          f, indent=2)

        stf = os.path.join(assistant_dir, f"{full_name}_state.json")
        if not os.path.exists(stf):
            with open(stf, "w", encoding="utf-8") as f:
                json.dump({"status": "idle", "last_run": "", "pid": None},
                          f, indent=2)

        lf = os.path.join(assistant_dir, f"{full_name}_logs.txt")
        if not os.path.exists(lf):
            with open(lf, "w", encoding="utf-8") as f:
                f.write(f"# Smart Assist Logs for {full_name}\n")
                f.write(f"# Created: {datetime.datetime.now().isoformat()}\n\n")

        try:
            self.executor_generator.generate_executor(
                full_name,
                workflow.get("browser", "chrome"),
                workflow.get("url", ""),
                workflow.get("actions", []),
            )
        except Exception as e:
            print(f"Executor generation error: {e}")

    # -------------------------------------------------------- assistants list

    def refresh_assistants(self):
        for widget in self.asst_inner.winfo_children():
            widget.destroy()

        assistants = self.workflow_manager.list_assistants()
        if not assistants:
            tk.Label(self.asst_inner, text="No assistants recorded yet",
                     bg=C_BG, fg=C_MUTED, font=("Segoe UI", 9)).pack(pady=20)
            return

        for asst in assistants:
            self._make_tile(asst)

    def _make_tile(self, asst: dict):
        name    = asst["name"]
        display = asst["display_name"]
        count   = asst["action_count"]
        browser = asst["browser"]

        tile = tk.Frame(self.asst_inner, bg=C_PANEL, padx=10, pady=8,
                        cursor="hand2")
        tile.pack(fill=tk.X, pady=3)

        left = tk.Frame(tile, bg=C_PANEL)
        left.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(left, text=display, bg=C_PANEL, fg=C_TEXT,
                 font=("Segoe UI", 10, "bold")).pack(anchor=tk.W)
        tk.Label(left, text=f"{browser.capitalize()}  |  {count} actions",
                 bg=C_PANEL, fg=C_MUTED, font=("Segoe UI", 8)).pack(anchor=tk.W)

        open_lbl = tk.Label(tile, text="Open ->", bg=C_PANEL, fg=C_ACCENT,
                             font=("Segoe UI", 9, "bold"), cursor="hand2")
        open_lbl.pack(side=tk.RIGHT)

        for w in (tile, left, open_lbl):
            w.bind("<Button-1>", lambda e, n=name: self._open_assistant(n))
            w.bind("<Enter>",    lambda e, t=tile: t.configure(bg=C_HOVER))
            w.bind("<Leave>",    lambda e, t=tile: t.configure(bg=C_PANEL))

    def _open_assistant(self, assistant_name: str):
        if assistant_name in self._assistant_windows:
            try:
                self._assistant_windows[assistant_name].window.lift()
                return
            except tk.TclError:
                pass

        def on_close():
            self._assistant_windows.pop(assistant_name, None)
            self.refresh_assistants()

        ui = AssistantUI(
            self.root, assistant_name, "Assistants",
            self.workflow_manager, self.recorder_engine,
            on_close_callback=on_close,
        )
        self._assistant_windows[assistant_name] = ui

    # ------------------------------------------------------------------ run

    def run(self):
        self.root.mainloop()