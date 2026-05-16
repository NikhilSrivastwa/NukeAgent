# Skill: Backdrop Organizer

Triggers:
* backdrop
* organize nodes
* organize dag
* color code
* section label
* wrap in backdrop
* dag cleanup

Behavior:
Create labeled, color-coded backdrop nodes around selected nodes.

Color conventions:
- PLATE: 0x7171C6FF (blue-purple)
- CG: 0x4CAF50FF (green)
- MATTE/ROTO: 0xFF9800FF (orange)
- OUTPUT: 0xF44336FF (red)
- FX: 0x9C27B0FF (purple)

Tool:
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Create Backdrop'):\n    sel = nuke.selectedNodes()\n    if not sel:\n        __result__ = 'Error: Select nodes to wrap in a backdrop.'\n    else:\n        label = 'SECTION'\n        color = 0x7171C6FF\n        pad_x, pad_y = 40, 80\n        min_x = min(n.xpos() for n in sel) - pad_x\n        min_y = min(n.ypos() for n in sel) - pad_y\n        max_x = max(n.xpos() + n.screenWidth() for n in sel) + pad_x\n        max_y = max(n.ypos() + n.screenHeight() for n in sel) + pad_y\n        bd = nuke.nodes.BackdropNode(xpos=min_x, ypos=min_y, bdwidth=max_x-min_x, bdheight=max_y-min_y, tile_color=color, note_font_size=42, label=label)\n        __result__ = f'Backdrop created around {len(sel)} nodes.'"
  }
}
