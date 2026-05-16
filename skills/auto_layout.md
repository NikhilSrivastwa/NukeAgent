# Skill: Auto Node Layout

Triggers:
* auto layout
* arrange nodes
* clean up dag
* organize layout
* autoplace
* tidy nodes
* align nodes
* node arrangement

Behavior:
Auto-arrange nodes in the DAG. Can autoplace all, align selected nodes vertically or horizontally, or distribute nodes evenly.

Tool (Autoplace all):
{
  "tool": "nuke_autoplace",
  "params": {}
}

Tool (Align selected vertically):
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Align Vertical'):\n    sel = nuke.selectedNodes()\n    if not sel:\n        __result__ = 'Error: Select nodes to align.'\n    else:\n        x = sel[0].xpos()\n        for i, n in enumerate(sorted(sel, key=lambda n: n.ypos())):\n            n.setXpos(x)\n            n.setYpos(sel[0].ypos() + i * 100)\n        __result__ = f'Aligned {len(sel)} nodes vertically.'"
  }
}

Tool (Align selected horizontally):
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Align Horizontal'):\n    sel = nuke.selectedNodes()\n    if not sel:\n        __result__ = 'Error: Select nodes to align.'\n    else:\n        y = sel[0].ypos()\n        for i, n in enumerate(sorted(sel, key=lambda n: n.xpos())):\n            n.setYpos(y)\n            n.setXpos(sel[0].xpos() + i * 120)\n        __result__ = f'Aligned {len(sel)} nodes horizontally.'"
  }
}
