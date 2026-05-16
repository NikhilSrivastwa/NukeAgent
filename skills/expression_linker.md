# Skill: Expression Linker

Triggers:
* expression link
* link knobs
* expression
* drive knob
* knob expression
* tcl expression
* python expression
* connect knobs
* mirror knob
* link values

Behavior:
Set expressions on node knobs to link them to other knobs, create mathematical relationships, or add frame-dependent animations. Supports both TCL and Python expressions.

Tool (Link two knobs):
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Link Expressions'):\n    sel = nuke.selectedNodes()\n    if len(sel) < 2:\n        __result__ = 'Error: Select exactly 2 nodes. The first node\\'s knob will drive the second.'\n    else:\n        src = sel[0]\n        dst = sel[1]\n        __result__ = f'Ready to link. Source: {src.name()} ({src.Class()}), Target: {dst.name()} ({dst.Class()}). Tell me which knobs to link.'"
  }
}

Tool (Frame-based expression):
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Add Frame Expression'):\n    sel = nuke.selectedNode() if nuke.selectedNodes() else None\n    if not sel:\n        __result__ = 'Error: Select a node first.'\n    else:\n        # Example: set size to increase with frame\n        # User should specify the target knob and expression\n        __result__ = f'Selected: {sel.name()} ({sel.Class()}). Available knobs: {list(sel.knobs().keys())[:30]}. Tell me which knob and what expression to set.'"
  }
}

Common expression patterns:
- Link to parent group knob: `parent.knobName`
- Reference another node: `NodeName.knobName`
- Frame-dependent: `(frame - 1001) * 0.1`
- Conditional: `value > 0.5 ? 1 : 0`
- Sine wave: `sin(frame * 0.1) * 10`
- Clamp: `clamp(NodeName.size, 0, 100)`
