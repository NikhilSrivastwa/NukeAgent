# Nuke Automation Agent v2.0

A tool-calling automation agent that bridges a local/cloud LLM with Foundry Nuke. The LLM generates structured JSON tool calls, and the agent executes them inside Nuke in real-time — creating nodes, setting knobs, building setups, and automating compositing workflows.

## Architecture

```
┌─────────────┐     ┌──────────────────────────────────────────────────┐     ┌──────────────┐
│   User CLI  │────▶│  Agent (main.py)                                 │     │  Nuke App    │
│  (terminal) │     │                                                  │     │              │
│             │◀────│  ┌──────────┐  ┌──────────┐  ┌───────────────┐  │     │  ┌────────┐  │
│             │     │  │ Backend  │  │ Manager  │  │ JSON Parser   │  │     │  │ Bridge │  │
│             │     │  │ (LLM)   │──│ (loop)   │──│ (extraction)  │  │────▶│  │ HTTP   │  │
│             │     │  └──────────┘  └──────────┘  └───────────────┘  │     │  │ Server │  │
│             │     │                ┌──────────┐  ┌───────────────┐  │     │  │ :9876  │  │
│             │     │                │ Executor │  │ Skill Manager │  │     │  └────────┘  │
│             │     │                │ (safety) │  │ (matching)    │  │     │              │
│             │     │                └──────────┘  └───────────────┘  │     └──────────────┘
│             │     └──────────────────────────────────────────────────┘
└─────────────┘
```

**Flow**: User prompt → Skill matching → System prompt + context → LLM → JSON tool call → Safety check → Execute via HTTP bridge → Result fed back to LLM → Repeat or Done.

## Setup

### 1. Start the Bridge in Nuke

Open Nuke's **Script Editor** and run (replace `<PROJECT_ROOT>` with your actual install path):

```python
exec(open("<PROJECT_ROOT>/nuke_bridge.py").read())
```

> **Tip:** If you launched via `nuke_AI_assistant.bat`, the exact command is printed for you automatically.

You should see: `[NukeMCP] Bridge listening on 127.0.0.1:9876`

### 2. Install Dependencies

```bash
pip install httpx
```

### 3. Run the Agent

Double-click `nuke_AI_assistant.bat` (auto-detects its own location) or run:

```bash
cd /d "<PROJECT_ROOT>"
python main.py
```

### 4. Choose Backend & Mode

- **Backends**: Ollama (local), Gemini, Claude, OpenAI
- **Modes**:
  - **Auto Execute** — Tools run immediately, nodes appear in Nuke
  - **Preview** — Shows proposed JSON, no execution
  - **Explain** — Conversational mode, no JSON
  - **Copilot** — Conversational mode with step-by-step auto-execution and GUI approval prompts

### 5. Native Nuke GUI Chat Panel Integration (Auto-Startup)

Instead of running a separate console terminal, you can run NukeAgent as a dockable panel directly inside Nuke's user interface. It will automatically start the bridge server and register the chat panel whenever Nuke launches.

#### Installation:
1. Append the following line to your Nuke user configuration file (usually `~/.nuke/init.py` or `init.py` in your studio plugin path):
   ```python
   nuke.pluginAddPath("/path/to/NukeAgent")
   ```
   *(Replace `/path/to/NukeAgent` with the absolute path to this project directory).*

2. Restart Nuke.
3. In Nuke's menu, go to **Pane** -> **Nuke Agent Chat** to open the panel.
4. Dock the chat panel anywhere in your workspace (e.g. next to the Node Graph or Properties panel).
5. Chat, switch modes, and approve Nuke script operations directly within the GUI!

## Directory Structure

```
NukeAgent/
├── main.py                  # Entry point + CLI
├── nuke_bridge.py           # HTTP server (runs INSIDE Nuke)
├── nuke_AI_assistant.bat    # Windows launcher
├── core/
│   ├── __init__.py
│   ├── backend.py           # LLM adapters (Ollama/Claude/Gemini/OpenAI)
│   ├── bridge.py            # HTTP client for Nuke bridge
│   ├── executor.py          # Tool execution, safety, logging
│   ├── json_parser.py       # Robust JSON extraction from LLM output
│   └── manager.py           # Orchestration, skills, prompts, agent loop
├── skills/                  # Skill files (.md) for specific tasks
│   ├── foundry-nuke-llm-knowledge.md  # Base Nuke knowledge (auto-injected)
│   ├── chromatic_aberration.md
│   ├── lens_blur.md
│   ├── relight_setup.md
│   ├── aov_rebuild.md
│   ├── deep_comp.md
│   ├── shuffle_builder.md
│   ├── tracker_setup.md
│   ├── camera_projection.md
│   ├── expression_linker.md
│   ├── backdrop_organizer.md
│   ├── auto_layout.md
│   └── gizmo_builder.md
└── logs/
    ├── tool_calls/          # Raw LLM JSON responses
    ├── executions/          # Tool execution results
    └── conversations/       # Full conversation history
```

## How to Add New Skills

Create a `.md` file in the `skills/` directory following this template:

```markdown
# Skill: Your Skill Name

Triggers:
* keyword one
* keyword two
* multi word trigger

Behavior:
Describe what the skill does and how the agent should approach it.

Tool:
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Skill Action'):\n    # Your Nuke Python code here\n    __result__ = 'Description of what was created'"
  }
}
```

**Rules:**
- `Triggers:` must be bullet points (`*` or `-`) — these are matched against user queries
- Always use `nuke.Undo()` for undoable operations
- Set `__result__` to return feedback to the agent
- Use `nuke.createNode('Class', inpanel=False)` to avoid opening panels
- The base knowledge file (`foundry-nuke-llm-knowledge.md`) is injected separately

## Safety

- **Import whitelist**: Only `nuke`, `nukescripts`, `json`, `math`, `re`, `time`, `datetime`, `random`, `collections`, `functools`, `itertools`, `copy`
- **Blocked patterns**: `subprocess`, `shutil.rmtree`, `socket`, `__import__`, `eval()`, `compile()`
- **AST validation**: Imports are checked via Python AST parsing (not substring matching)
- **Execution logging**: Every tool call and result is saved to `logs/`

## Troubleshooting

| Problem | Solution |
|---------|----------|
| "Cannot connect to Nuke bridge" | Run `nuke_bridge.py` inside Nuke's Script Editor first |
| "Failed after 3 retries" | Model is struggling with JSON — try a larger/different model |
| "Import not allowed" | Add the module to `allowed_imports` in `core/executor.py` |
| Agent creates wrong nodes | Add/improve a skill file for that specific task |
| Context too large for local model | The system auto-condenses knowledge for local models |
