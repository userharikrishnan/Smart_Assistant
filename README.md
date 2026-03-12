# Smart Assist v2 — Browser Workflow Automation

Production-grade browser automation tool for Azure DevOps (and any web app).
Records click + input sequences, stores them as self-contained **Assistants**, and replays them on demand or on a schedule.

---

## What's New in v2

| Feature | v1 | v2 |
|---|---|---|
| Toggle Click / Input mode | Single-click buttons | Active/inactive toggle with visual indicator |
| Input detection | All inputs treated as "type text" | Smart detection: text / select / radio / checkbox |
| Selection inputs | Not supported | Stores ALL options + pre-selected choice |
| Edit without re-recording | Not possible | Change selection value inline |
| Node-level re-recording | Not possible | 🖊 button per node → opens URL → replace just that element |
| Window size recording | Not recorded | Stored in JSON; executor matches viewport |
| URL per node | Not recorded | Each node stores its page URL for re-record navigation |
| Assistant UI | Inline tiles only | Dedicated window with node list + schedule panel |
| Play button | Opens browser only | Runs executor subprocess immediately, schedule untouched |
| Dark theme | Light Tkinter | Dark theme with accent colours |

---

## Architecture

```
main.py                     ← Entry point
core/
  ui_controller.py          ← Main window (recording + assistant tiles)
  assistant_ui.py           ← Dedicated assistant window (new)
  recorder_engine.py        ← Orchestrates recording + re-record
  webhook_server.py         ← Flask bridge (recording ↔ extension)
  workflow_manager.py       ← JSON read/write, node editing
  executor_generator.py     ← Generates standalone _executor.py
  scheduler_manager.py      ← Schedule config per assistant
  state_manager.py          ← Status / PID / last-run per assistant
  element_selector.py       ← Selector generation strategies
browser_extension/
  manifest.json
  content.js                ← Smart capture + execution engine
  popup.html / popup.js     ← Extension popup UI
Assistants/
  <name>_<uuid>/
    _workflow.json          ← Recorded actions (v2 schema)
    _schedule.json          ← Scheduling config
    _state.json             ← Current status
    _executor.py            ← Self-contained runnable
    _logs.txt               ← Execution log
```

---

## Installation

```bash
pip install -r requirements.txt
```

**Browser extension:**
1. Go to `chrome://extensions` or `edge://extensions`
2. Enable **Developer mode**
3. **Load unpacked** → select `browser_extension/` folder

---

## Recording a Workflow

1. Launch the app: `python main.py`
2. Enter the target URL and choose browser
3. Click **▶ Capture** — browser opens
4. Click **Click** (purple) to enter click-capture mode; click elements to record them.
   Click the button again to deactivate that mode.
5. Click **Input** (amber) to enter input-capture mode; click form fields.
   A popup asks you to label the field.
   - For **text / email / number / textarea**: value is entered at run time
   - For **select / radio / checkbox**: all options are captured and pre-selected value is stored
6. Click **■ Stop** → enter an assistant name → saved!

---

## Workflow JSON (v2 schema)

```json
{
  "assistant_name": "devops_entry_9d73e2",
  "browser": "chrome",
  "url": "https://dev.azure.com/...",
  "window_size": { "width": 1920, "height": 1080 },
  "created_at": "2025-01-15T10:30:00",
  "actions": [
    {
      "id": "a1b2c3d4",
      "type": "click",
      "url": "https://dev.azure.com/.../boards",
      "description": "Click: New Work Item",
      "selectors": { "xpath": "...", "css_selector": "...", "id": "..." },
      "timestamp": "..."
    },
    {
      "id": "e5f6g7h8",
      "type": "input",
      "input_type": "text",
      "label": "Work Description",
      "url": "https://dev.azure.com/.../edit",
      "description": "Text input: Work Description",
      "selectors": { "xpath": "...", "name": "description" },
      "options": [],
      "selected_option": null,
      "value": null,
      "timestamp": "..."
    },
    {
      "id": "i9j0k1l2",
      "type": "input",
      "input_type": "select",
      "label": "Priority",
      "url": "https://dev.azure.com/.../edit",
      "description": "Select input: Priority",
      "selectors": { "css_selector": "select[name='priority']" },
      "options": [
        { "value": "1", "text": "Critical" },
        { "value": "2", "text": "High" },
        { "value": "3", "text": "Medium" },
        { "value": "4", "text": "Low" }
      ],
      "selected_option": "2",
      "value": null,
      "timestamp": "..."
    }
  ]
}
```

---

## Managing Assistants

Click any assistant tile in the main window to open its dedicated UI:

- **Node list**: see every recorded action with type badges
- **Selection nodes**: change the pre-selected value without re-recording
- **🖊 Re-record**: click to open the node's original URL and replace just that element
- **🗑 Delete node**: remove a single step
- **Schedule panel**: enable/disable, set time, date range, days of week
- **▶ Play Once**: run immediately (separate from schedule; never modifies it)
- **📋 View Logs**: see full execution history

---

## Running an Assistant Standalone

Each assistant folder contains a self-contained `_executor.py`:

```bash
# Run once immediately (with optional input values)
python Assistants/devops_entry_9d73e2/devops_entry_9d73e2_executor.py --once

# Pass text-field values as JSON
python ...executor.py --once --input '{"Work Description": "Fix login bug"}'

# Run in scheduled loop (checks schedule.json every 30s)
python ...executor.py
```

The executor is **fully independent** — no need for the main app to be running.

---

## Selector Priority (execution)

1. XPath
2. CSS Selector
3. ID attribute
4. `name` attribute
5. First class name

Default element wait timeout: **15 seconds** (configurable in the executor script).

---

## Dependencies

- `flask` — webhook server
- `selenium` + `webdriver-manager` — browser automation
- `psutil`, `schedule`, `requests` — utilities

---

## Troubleshooting

| Problem | Fix |
|---|---|
| Extension not connecting | Make sure the app is running (starts webhook on port 5000) |
| Element not found | Page may have changed; use 🖊 to re-record that node |
| Select dropdown not capturing | Ensure you're clicking on a native `<select>` element; for custom dropdowns record as click actions |
| Re-record times out | The browser tab must load and you must click within 60 seconds |