# Skill: Lens Blur / Defocus

Triggers:
* lens blur
* defocus
* bokeh
* depth of field
* dof
* out of focus
* rack focus
* ZDefocus

Behavior:
Create a defocus/lens blur setup. For simple blur use a Defocus or ZDefocus node. For depth-based blur, use ZDefocus connected to a depth pass. Always use the correct depth channel.

Tool:
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Lens Blur Setup'):\n    sel = nuke.selectedNode() if nuke.selectedNodes() else None\n    base_x = sel.xpos() if sel else 0\n    base_y = (sel.ypos() + 100) if sel else 0\n\n    defocus = nuke.createNode('Defocus', inpanel=False)\n    defocus['defocus'].setValue(5.0)\n    defocus['ratio'].setValue(1.0)\n    defocus['label'].setValue('Lens Blur')\n    defocus.setXpos(base_x)\n    defocus.setYpos(base_y)\n    if sel:\n        defocus.setInput(0, sel)\n\n    __result__ = f'Created Defocus node: {defocus.name()} with size 5.0'"
  }
}

For depth-based defocus (Z-depth driven):
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('ZDefocus Setup'):\n    sel = nuke.selectedNode() if nuke.selectedNodes() else None\n    base_x = sel.xpos() if sel else 0\n    base_y = (sel.ypos() + 100) if sel else 0\n\n    zdef = nuke.createNode('ZDefocus2', inpanel=False)\n    zdef['math'].setValue('depth')\n    zdef['center'].setValue(0.5)\n    zdef['focal_point'].setValue(1.0)\n    zdef['max_size'].setValue(50)\n    zdef['label'].setValue('Z-Defocus')\n    zdef.setXpos(base_x)\n    zdef.setYpos(base_y)\n    if sel:\n        zdef.setInput(0, sel)\n\n    __result__ = f'Created ZDefocus2 node: {zdef.name()}'"
  }
}
