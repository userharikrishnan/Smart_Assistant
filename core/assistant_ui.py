"""
Assistant UI v2 — Dedicated management window for a single assistant.
"""

import datetime
import json
import os
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox, scrolledtext
from typing import Callable, Dict, List, Optional

from .workflow_manager import WorkflowManager
from .scheduler_manager import SchedulerManager
from .state_manager import StateManager
from .executor_generator import ExecutorGenerator

# ── Colours ────────────────────────────────────────────────────────────────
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

TYPE_COLORS = {
    "text":     ("#58a6ff", "#0d1117"),
    "select":   ("#3fb950", "#0d1117"),
    "radio":    ("#d29922", "#0d1117"),
    "checkbox": ("#f0883e", "#0d1117"),
    "click":    ("#7c6af7", "#ffffff"),
}

def _badge_colors(node_type: str, input_type: str = "") -> tuple:
    if node_type == "click":
        return TYPE_COLORS["click"]
    return TYPE_COLORS.get(input_type, ("#6c7086", "#cdd6f4"))


class AssistantUI:
    """Toplevel window managing a single assistant."""

    def __init__(
        self,
        parent: tk.Widget,
        assistant_name: str,
        assistants_dir: str,
        workflow_manager: WorkflowManager,
        recorder_engine=None,
        on_close_callback: Optional[Callable] = None,
    ):
        self.parent            = parent
        self.assistant_name    = assistant_name
        self.assistants_dir    = assistants_dir
        self.workflow_manager  = workflow_manager
        self.recorder_engine   = recorder_engine
        self.on_close_callback = on_close_callback
        self._standalone_server = None
        self._scroll_handler_id = None

        self.assistant_dir = os.path.join(assistants_dir, assistant_name)
        self.workflow_path = os.path.join(
            self.assistant_dir, f"{assistant_name}_workflow.json"
        )

        self.scheduler    = SchedulerManager(self.assistant_dir, assistant_name)
        self.state_mgr    = StateManager(self.assistant_dir, assistant_name)
        self.executor_gen = ExecutorGenerator(assistants_dir)
        self.workflow: Dict = workflow_manager.load_workflow(self.workflow_path) or {}

        self._build_window()
        self._render_nodes()
        self._load_schedule_values()

    # ── Window construction ────────────────────────────────────────────────

    def _build_window(self):
        self.window = tk.Toplevel(self.parent)
        parts = self.assistant_name.rsplit("_", 1)
        display = parts[0] if len(parts) == 2 and len(parts[1]) == 6 else self.assistant_name
        self.window.title(f"Assistant — {display}")
        self.window.geometry("740x700")
        self.window.resizable(True, True)
        self.window.configure(bg=C_BG)
        self.window.protocol("WM_DELETE_WINDOW", self._on_close)

        # Header
        hdr = tk.Frame(self.window, bg=C_ACCENT)
        hdr.pack(fill=tk.X)
        browser   = self.workflow.get("browser", "?").capitalize()
        url_raw   = self.workflow.get("url", "")
        url_short = url_raw[:55] + ("..." if len(url_raw) > 55 else "")
        tk.Label(hdr, text=f"  {display}   [{browser}]",
                 bg=C_ACCENT, fg="#ffffff",
                 font=("Segoe UI", 12, "bold")).pack(side=tk.LEFT, padx=12, pady=8)
        tk.Label(hdr, text=url_short,
                 bg=C_ACCENT, fg="#ddd8ff",
                 font=("Segoe UI", 8)).pack(side=tk.RIGHT, padx=12, pady=8)

        # Main pane
        pane = tk.Frame(self.window, bg=C_BG)
        pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)

        # ── Left: node list ──────────────────────────────────────────
        left = tk.Frame(pane, bg=C_BG)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        nodes_hdr = tk.Frame(left, bg=C_BG)
        nodes_hdr.pack(fill=tk.X, pady=(0, 4))
        tk.Label(nodes_hdr, text="WORKFLOW NODES", bg=C_BG, fg=C_MUTED,
                 font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
        count = len(self.workflow.get("actions", []))
        self.count_lbl = tk.Label(nodes_hdr, text=f"{count} nodes",
                                   bg=C_BG, fg=C_MUTED, font=("Segoe UI", 8))
        self.count_lbl.pack(side=tk.RIGHT)

        node_outer = tk.Frame(left, bg=C_BG)
        node_outer.pack(fill=tk.BOTH, expand=True)

        self.node_canvas = tk.Canvas(node_outer, bg=C_BG, highlightthickness=0)
        node_scroll = tk.Scrollbar(node_outer, orient=tk.VERTICAL,
                                    command=self.node_canvas.yview)
        self.node_frame = tk.Frame(self.node_canvas, bg=C_BG)
        self.node_frame.bind(
            "<Configure>",
            lambda e: self.node_canvas.configure(
                scrollregion=self.node_canvas.bbox("all"))
        )
        self.node_canvas.create_window((0, 0), window=self.node_frame,
                                        anchor=tk.NW, width=450)
        self.node_canvas.configure(yscrollcommand=node_scroll.set)
        self.node_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        node_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        # Bind mousewheel to THIS window only — unbind on close to prevent
        # "invalid command name" errors after the Toplevel is destroyed
        def _on_scroll(e):
            try:
                self.node_canvas.yview_scroll(-1 * (e.delta // 120), "units")
            except Exception:
                pass

        self._scroll_handler_id = self.window.bind_all("<MouseWheel>", _on_scroll)

        # ── Right: play + schedule ───────────────────────────────────
        right = tk.Frame(pane, bg=C_BG, width=230)
        right.pack(side=tk.RIGHT, fill=tk.Y, padx=(10, 0))
        right.pack_propagate(False)
        self._build_right_panel(right)

    def _build_right_panel(self, parent: tk.Frame):
        # Play Once
        tk.Button(
            parent, text="Play Once",
            bg=C_GREEN, fg="#0d1117",
            font=("Segoe UI", 11, "bold"),
            relief=tk.FLAT, cursor="hand2",
            activebackground="#2ea043",
            padx=10, pady=8,
            command=self._on_play,
        ).pack(fill=tk.X, pady=(0, 8))

        # Status
        self.status_var = tk.StringVar(value=f"Status: {self.state_mgr.get_status()}")
        tk.Label(parent, textvariable=self.status_var,
                 bg=C_BG, fg=C_MUTED,
                 font=("Segoe UI", 8)).pack(anchor=tk.W, pady=(0, 10))

        # Schedule panel
        sched = tk.LabelFrame(parent, text="Schedule",
                               bg=C_PANEL, fg=C_TEXT,
                               font=("Segoe UI", 9, "bold"),
                               padx=8, pady=8)
        sched.pack(fill=tk.X)

        self.sched_enabled = tk.BooleanVar(value=self.scheduler.is_enabled())
        tk.Checkbutton(sched, text="Enable",
                       variable=self.sched_enabled,
                       bg=C_PANEL, fg=C_TEXT, selectcolor=C_ACTIVE,
                       activebackground=C_PANEL,
                       font=("Segoe UI", 9)).pack(anchor=tk.W)

        for lbl_text, attr in (("Time (HH:MM)", "sched_time"),
                                ("Start date",  "sched_start"),
                                ("End date",    "sched_end")):
            tk.Label(sched, text=lbl_text, bg=C_PANEL, fg=C_MUTED,
                     font=("Segoe UI", 8)).pack(anchor=tk.W, pady=(4, 0))
            var = tk.StringVar()
            setattr(self, attr, var)
            tk.Entry(sched, textvariable=var,
                     bg=C_ACTIVE, fg=C_TEXT,
                     insertbackground=C_TEXT,
                     relief=tk.FLAT,
                     font=("Segoe UI", 9)).pack(fill=tk.X)

        tk.Label(sched, text="Days", bg=C_PANEL, fg=C_MUTED,
                 font=("Segoe UI", 8)).pack(anchor=tk.W, pady=(4, 0))
        days_row = tk.Frame(sched, bg=C_PANEL)
        days_row.pack(fill=tk.X)
        self.day_vars = []
        for day in ["M", "T", "W", "T", "F", "S", "S"]:
            v = tk.BooleanVar(value=True)
            self.day_vars.append(v)
            tk.Checkbutton(days_row, text=day, variable=v,
                           bg=C_PANEL, fg=C_TEXT, selectcolor=C_ACTIVE,
                           activebackground=C_PANEL,
                           font=("Segoe UI", 7)).pack(side=tk.LEFT)

        tk.Button(sched, text="Save Schedule",
                  bg=C_ACCENT, fg="#fff",
                  relief=tk.FLAT, font=("Segoe UI", 9), cursor="hand2",
                  command=self._save_schedule).pack(fill=tk.X, pady=(8, 0))

        # Logs + delete
        tk.Button(parent, text="[L] View Logs",
                  bg=C_PANEL, fg=C_TEXT,
                  relief=tk.FLAT, font=("Segoe UI", 9), cursor="hand2",
                  command=self._view_logs).pack(fill=tk.X, pady=(10, 0))

        tk.Button(parent, text="[D] Delete Assistant",
                  bg=C_BG, fg=C_RED,
                  relief=tk.FLAT, font=("Segoe UI", 9), cursor="hand2",
                  command=self._delete_assistant).pack(fill=tk.X, pady=(6, 0))

    # ── Node list ──────────────────────────────────────────────────────────

    def _render_nodes(self):
        for w in self.node_frame.winfo_children():
            w.destroy()

        actions = self.workflow.get("actions", [])
        if not actions:
            tk.Label(self.node_frame,
                     text="No nodes recorded yet.",
                     bg=C_BG, fg=C_MUTED,
                     font=("Segoe UI", 9)).pack(pady=20)
            return

        for idx, action in enumerate(actions):
            self._make_node_row(idx + 1, action)

        self.count_lbl.config(text=f"{len(actions)} nodes")

    def _make_node_row(self, num: int, action: dict):
        node_type  = action.get("type", "click")
        input_type = action.get("input_type", "")
        node_id    = action.get("id", "")
        description = action.get("description", f"{node_type} action")
        options    = action.get("options", [])
        selected   = action.get("selected_option", "")
        bg_c, fg_c = _badge_colors(node_type, input_type)

        row = tk.Frame(self.node_frame, bg=C_PANEL, padx=8, pady=6)
        row.pack(fill=tk.X, pady=2)

        left_col = tk.Frame(row, bg=C_PANEL)
        left_col.pack(side=tk.LEFT, fill=tk.X, expand=True)

        top_line = tk.Frame(left_col, bg=C_PANEL)
        top_line.pack(fill=tk.X)

        tk.Label(top_line, text=f"#{num}",
                 bg=C_PANEL, fg=C_MUTED,
                 font=("Segoe UI", 8), width=3).pack(side=tk.LEFT)

        badge = node_type.upper() if node_type == "click" else input_type.upper() or "INPUT"
        tk.Label(top_line, text=badge,
                 bg=bg_c, fg=fg_c,
                 font=("Segoe UI", 7, "bold"),
                 padx=4, pady=1).pack(side=tk.LEFT, padx=(4, 6))

        tk.Label(top_line, text=description[:55],
                 bg=C_PANEL, fg=C_TEXT,
                 font=("Segoe UI", 9),
                 anchor=tk.W).pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Value picker for selection types
        if node_type == "input" and input_type in ("select", "radio", "checkbox") and options:
            sel_line = tk.Frame(left_col, bg=C_PANEL)
            sel_line.pack(fill=tk.X, pady=(3, 0))
            tk.Label(sel_line, text="  Value:",
                     bg=C_PANEL, fg=C_MUTED,
                     font=("Segoe UI", 8)).pack(side=tk.LEFT)

            option_display = [o.get("text", o.get("value", "")) for o in options]
            combo_var = tk.StringVar(value=selected or (option_display[0] if option_display else ""))
            combo = tk.OptionMenu(sel_line, combo_var, *option_display)
            combo.config(bg=C_ACTIVE, fg=C_TEXT, relief=tk.FLAT,
                         font=("Segoe UI", 8), activebackground=C_HOVER,
                         highlightthickness=0)
            combo["menu"].config(bg=C_ACTIVE, fg=C_TEXT)
            combo.pack(side=tk.LEFT, padx=(4, 0))

            def _save_sel(v=combo_var, nid=node_id, opts=options):
                txt = v.get()
                val = next((o.get("value", txt) for o in opts
                            if o.get("text") == txt or o.get("value") == txt), txt)
                self.workflow_manager.update_node_selection(self.workflow_path, nid, val)
                self._reload_workflow()

            combo_var.trace_add("write", lambda *a, sv=combo_var: _save_sel(sv))

        # Action buttons
        btn_col = tk.Frame(row, bg=C_PANEL)
        btn_col.pack(side=tk.RIGHT)

        tk.Label(btn_col, text="[R]", bg=C_PANEL, fg=C_AMBER,
                 font=("Segoe UI", 12), cursor="hand2").pack(side=tk.LEFT, padx=4)
        btn_col.winfo_children()[-1].bind(
            "<Button-1>", lambda e, nid=node_id, a=action: self._on_rerecord_node(nid, a)
        )

        tk.Label(btn_col, text="[D]", bg=C_PANEL, fg=C_RED,
                 font=("Segoe UI", 11), cursor="hand2").pack(side=tk.LEFT, padx=4)
        btn_col.winfo_children()[-1].bind(
            "<Button-1>", lambda e, nid=node_id: self._on_delete_node(nid)
        )

    # ── Play ───────────────────────────────────────────────────────────────

    def _on_play(self):
        """Collect runtime text-field values then run the executor."""
        actions = self.workflow.get("actions", [])
        if not actions:
            messagebox.showwarning("Empty", "No actions recorded yet.", parent=self.window)
            return

        text_fields = [
            a.get("label") for a in actions
            if a.get("type") == "input" and a.get("input_type") == "text"
            and a.get("label")
        ]

        input_values: Dict[str, str] = {}
        if text_fields:
            dlg = InputValuesDialog(self.window, text_fields)
            self.window.wait_window(dlg)
            if dlg.result is None:
                return
            input_values = dlg.result

        # Generate executor
        executor_path = os.path.join(
            self.assistant_dir, f"{self.assistant_name}_executor.py"
        )
        try:
            self.executor_gen.generate_executor(
                self.assistant_name,
                self.workflow.get("browser", "chrome"),
                self.workflow.get("url", ""),
                actions,
            )
        except Exception as e:
            messagebox.showerror(
                "Executor Error",
                f"Could not generate executor:\n{e}\n\nExpected:\n{executor_path}",
                parent=self.window,
            )
            return

        if not os.path.exists(executor_path):
            messagebox.showerror(
                "Error",
                f"Executor not created at:\n{executor_path}",
                parent=self.window,
            )
            return

        input_json = json.dumps(input_values)
        cmd = [sys.executable, executor_path, "--once", "--input", input_json]

        self.status_var.set("Status: running")
        self.state_mgr.set_status("running")

        def _worker():
            try:
                subprocess.run(cmd, capture_output=False)
            except Exception as exc:
                print(f"Executor error: {exc}")
            self.window.after(0, lambda: self.status_var.set("Status: idle"))
            self.state_mgr.set_status("idle")

        threading.Thread(target=_worker, daemon=True).start()
        messagebox.showinfo(
            "Running",
            "Assistant is running in a browser window.\n"
            "Logs will be written to the assistant folder.",
            parent=self.window,
        )

    # ── Node actions ───────────────────────────────────────────────────────

    def _on_delete_node(self, node_id: str):
        if not messagebox.askyesno("Delete Node",
                                    "Remove this node from the workflow?",
                                    parent=self.window):
            return
        if self.workflow_manager.delete_node(self.workflow_path, node_id):
            self._reload_workflow()
            self._render_nodes()
        else:
            messagebox.showerror("Error", "Could not delete node.", parent=self.window)

    def _on_rerecord_node(self, node_id: str, action: dict):
        """Activate re-record mode for a single node without needing RecorderEngine."""
        node_url = action.get("url", self.workflow.get("url", ""))
        if not node_url:
            messagebox.showerror("Error", "No URL stored for this node.", parent=self.window)
            return

        server = self._get_or_create_server()
        if server is None:
            return

        server.rerecord_state = {
            "active": True,
            "assistant_name": self.assistant_name,
            "node_id": node_id,
        }
        webbrowser.open(node_url)

        messagebox.showinfo(
            "Re-record Node",
            f"Browser opened at:\n{node_url}\n\n"
            "Click the element you want to replace, then return here.\n"
            "The panel will refresh automatically.",
            parent=self.window,
        )
        self.window.after(1500, lambda: self._poll_rerecord(node_id, server))

    def _get_or_create_server(self):
        """Return a running WebhookServer, reusing recorder_engine's if available."""
        if self.recorder_engine is not None:
            try:
                ws = self.recorder_engine.webhook_server
                if not ws.is_running:
                    ws.start()
                if ws.on_rerecord_element_received is None:
                    try:
                        ws.set_rerecord_callback(
                            self.recorder_engine._on_rerecord_element_received
                        )
                    except AttributeError:
                        ws.set_rerecord_callback(self._handle_rerecord_payload)
                return ws
            except Exception:
                pass

        try:
            from .webhook_server import WebhookServer
            ws = WebhookServer(5000)
            ws.set_rerecord_callback(self._handle_rerecord_payload)
            ws.start()
            self._standalone_server = ws
            return ws
        except Exception as e:
            messagebox.showerror("Error", f"Could not start webhook server:\n{e}",
                                 parent=self.window)
            return None

    def _handle_rerecord_payload(self, data: dict):
        """Fallback handler — replaces node directly via workflow_manager."""
        try:
            node_id = data.get("rerecord_node_id")
            if not node_id:
                return
            existing = self.workflow_manager.load_workflow(self.workflow_path) or {}
            original = next(
                (a for a in existing.get("actions", []) if a.get("id") == node_id), {}
            )
            new_action = dict(original)
            new_action["selectors"]  = data.get("selectors", {})
            new_action["url"]        = data.get("page_url", original.get("url", ""))
            new_action["timestamp"]  = datetime.datetime.now().isoformat()
            if data.get("input_type"):
                new_action["input_type"] = data["input_type"]
            if data.get("options"):
                new_action["options"] = data["options"]
            if data.get("selected_option") is not None:
                new_action["selected_option"] = data["selected_option"]
            self.workflow_manager.update_node(self.workflow_path, node_id, new_action)
            print(f"Re-record fallback: node {node_id} updated.")
        except Exception as e:
            print(f"Re-record fallback error: {e}")

    def _poll_rerecord(self, node_id: str, server=None, attempts: int = 0):
        if server is None:
            if self.recorder_engine:
                try:
                    server = self.recorder_engine.webhook_server
                except Exception:
                    return
            elif self._standalone_server:
                server = self._standalone_server
            else:
                return
        try:
            state = server.rerecord_state
        except Exception:
            return

        if not state.get("active"):
            self._reload_workflow()
            self._render_nodes()
            messagebox.showinfo("Done", "Node successfully re-recorded!", parent=self.window)
        elif attempts < 120:
            self.window.after(500, lambda: self._poll_rerecord(node_id, server, attempts + 1))
        else:
            server.rerecord_state = {"active": False, "assistant_name": None, "node_id": None}
            messagebox.showwarning("Timeout", "Re-record timed out.", parent=self.window)

    # ── Schedule ───────────────────────────────────────────────────────────

    def _load_schedule_values(self):
        s = self.scheduler.get_schedule()
        self.sched_enabled.set(s.get("enabled", False))
        self.sched_time.set(s.get("time", "18:30"))
        self.sched_start.set(s.get("start_date", ""))
        self.sched_end.set(s.get("end_date", ""))
        days = s.get("days_of_week", list(range(7)))
        for i, var in enumerate(self.day_vars):
            var.set(i in days)

    def _save_schedule(self):
        try:
            days = [i for i, v in enumerate(self.day_vars) if v.get()]
            self.scheduler.set_schedule(
                enabled=self.sched_enabled.get(),
                time_str=self.sched_time.get(),
                start_date=self.sched_start.get() or None,
                end_date=self.sched_end.get() or None,
                days_of_week=days,
            )
            try:
                self.executor_gen.generate_executor(
                    self.assistant_name,
                    self.workflow.get("browser", "chrome"),
                    self.workflow.get("url", ""),
                    self.workflow.get("actions", []),
                )
            except Exception:
                pass
            messagebox.showinfo("Saved", "Schedule saved.", parent=self.window)
        except Exception as e:
            messagebox.showerror("Error", str(e), parent=self.window)

    # ── Logs ───────────────────────────────────────────────────────────────

    def _view_logs(self):
        log_file = os.path.join(self.assistant_dir, f"{self.assistant_name}_logs.txt")
        if not os.path.exists(log_file):
            messagebox.showinfo("Logs", "No logs yet.", parent=self.window)
            return
        LogsDialog(self.window, log_file)

    # ── Delete ─────────────────────────────────────────────────────────────

    def _delete_assistant(self):
        if not messagebox.askyesno(
            "Delete", f"Delete '{self.assistant_name}'?\nThis cannot be undone.",
            parent=self.window
        ):
            return
        self.workflow_manager.delete_assistant(self.assistant_name)
        self._on_close()

    # ── Helpers ────────────────────────────────────────────────────────────

    def _reload_workflow(self):
        self.workflow = self.workflow_manager.load_workflow(self.workflow_path) or {}

    def _on_close(self):
        # Unbind the global MouseWheel handler so it doesn't fire on destroyed canvas
        try:
            self.window.unbind_all("<MouseWheel>")
        except Exception:
            pass
        if self._standalone_server:
            try:
                self._standalone_server.stop()
            except Exception:
                pass
        if self.on_close_callback:
            self.on_close_callback()
        try:
            self.window.destroy()
        except Exception:
            pass


# ── Dialogs ────────────────────────────────────────────────────────────────

class InputValuesDialog(tk.Toplevel):
    """Collect runtime values for text-type input fields."""

    def __init__(self, parent: tk.Widget, fields: List[str]):
        super().__init__(parent)
        self.title("Enter Input Values")
        self.configure(bg=C_BG)
        self.resizable(False, False)
        self.fields  = fields
        self.entries: Dict[str, tk.Entry] = {}
        self.result: Optional[Dict[str, str]] = None
        self._build()
        self.transient(parent)
        self.grab_set()
        self.focus_set()

    def _build(self):
        frame = tk.Frame(self, bg=C_BG, padx=20, pady=20)
        frame.pack()
        tk.Label(frame, text="Input Field Values",
                 bg=C_BG, fg=C_TEXT,
                 font=("Segoe UI", 11, "bold")).pack(anchor=tk.W, pady=(0, 12))

        for field in self.fields:
            tk.Label(frame, text=f"{field}:",
                     bg=C_BG, fg=C_TEXT,
                     font=("Segoe UI", 9)).pack(anchor=tk.W)
            entry = tk.Entry(frame, width=40,
                              bg=C_ACTIVE, fg=C_TEXT,
                              insertbackground=C_TEXT,
                              relief=tk.FLAT,
                              font=("Segoe UI", 9))
            entry.pack(fill=tk.X, pady=(2, 8))
            self.entries[field] = entry

        btn_row = tk.Frame(frame, bg=C_BG)
        btn_row.pack(fill=tk.X, pady=(4, 0))
        tk.Button(btn_row, text="Cancel",
                  bg=C_ACTIVE, fg=C_TEXT, relief=tk.FLAT,
                  command=self._cancel).pack(side=tk.RIGHT, padx=(6, 0))
        tk.Button(btn_row, text="Run",
                  bg=C_GREEN, fg="#0d1117", relief=tk.FLAT,
                  font=("Segoe UI", 9, "bold"),
                  command=self._confirm).pack(side=tk.RIGHT)

    def _confirm(self):
        self.result = {f: e.get() for f, e in self.entries.items()}
        self.destroy()

    def _cancel(self):
        self.result = None
        self.destroy()


class LogsDialog(tk.Toplevel):
    def __init__(self, parent: tk.Widget, log_file: str):
        super().__init__(parent)
        self.title("Assistant Logs")
        self.geometry("700x500")
        self.configure(bg=C_BG)

        frame = tk.Frame(self, bg=C_BG, padx=10, pady=10)
        frame.pack(fill=tk.BOTH, expand=True)

        self.text = scrolledtext.ScrolledText(
            frame, wrap=tk.WORD,
            bg=C_PANEL, fg=C_TEXT,
            font=("Courier New", 9),
            insertbackground=C_TEXT,
        )
        self.text.pack(fill=tk.BOTH, expand=True)

        btn_row = tk.Frame(frame, bg=C_BG)
        btn_row.pack(fill=tk.X, pady=(8, 0))
        tk.Button(btn_row, text="Close",
                  bg=C_ACTIVE, fg=C_TEXT, relief=tk.FLAT,
                  command=self.destroy).pack(side=tk.RIGHT)
        tk.Button(btn_row, text="Refresh",
                  bg=C_ACTIVE, fg=C_TEXT, relief=tk.FLAT,
                  command=lambda: self._load(log_file)).pack(side=tk.RIGHT, padx=(0, 6))

        self._load(log_file)

    def _load(self, log_file: str):
        try:
            with open(log_file, "r", encoding="utf-8") as f:
                content = f.read()
            self.text.delete(1.0, tk.END)
            self.text.insert(tk.END, content)
            self.text.see(tk.END)
        except Exception as e:
            self.text.insert(tk.END, f"Error reading logs: {e}")