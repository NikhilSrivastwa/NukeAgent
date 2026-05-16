# Skill: Tracker Setup

Triggers:
* tracker
* track point
* tracking
* stabilize
* matchmove
* motion track
* track setup
* planar track

Behavior:
Create a Tracker node configured for point tracking or stabilization. Set up tracking points and configure the reference frame. For stabilization, set the transform to stabilize mode.

Tool (Point Tracker):
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Tracker Setup'):\n    sel = nuke.selectedNode() if nuke.selectedNodes() else None\n    base_x = sel.xpos() if sel else 0\n    base_y = (sel.ypos() + 100) if sel else 0\n\n    tracker = nuke.createNode('Tracker4', inpanel=False)\n    tracker['label'].setValue('Point Tracker')\n    tracker['transform'].setValue('match-move')\n    tracker.setXpos(base_x)\n    tracker.setYpos(base_y)\n    if sel:\n        tracker.setInput(0, sel)\n        # Set reference frame to first frame\n        root = nuke.root()\n        tracker['reference_frame'].setValue(int(root['first_frame'].value()))\n\n    __result__ = f'Tracker node created: {tracker.name()}. Add tracking points in the Viewer and hit Track Forward.'"
  }
}

Tool (Stabilize):
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Stabilizer Setup'):\n    sel = nuke.selectedNode() if nuke.selectedNodes() else None\n    base_x = sel.xpos() if sel else 0\n    base_y = (sel.ypos() + 100) if sel else 0\n\n    tracker = nuke.createNode('Tracker4', inpanel=False)\n    tracker['label'].setValue('Stabilize')\n    tracker['transform'].setValue('stabilize')\n    tracker.setXpos(base_x)\n    tracker.setYpos(base_y)\n    if sel:\n        tracker.setInput(0, sel)\n        root = nuke.root()\n        tracker['reference_frame'].setValue(int(root['first_frame'].value()))\n\n    __result__ = f'Stabilize tracker created: {tracker.name()}. Add tracking points and track to stabilize.'"
  }
}
