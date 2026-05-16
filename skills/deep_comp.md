# Skill: Deep Compositing

Triggers:
* deep comp
* deep compositing
* deep merge
* deep holdout
* deep matte
* deep image
* DeepMerge
* DeepHoldout
* DeepRecolor

Behavior:
Set up deep compositing workflows. Deep comp preserves per-sample depth data for correct volumetric merging. Use DeepMerge to combine deep images, DeepHoldout for holdouts, DeepRecolor for relighting, and DeepToImage to flatten.

Tool:
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Deep Comp Setup'):\n    sel = nuke.selectedNodes()\n    base_x = sel[0].xpos() if sel else 0\n    base_y = (sel[0].ypos() + 150) if sel else 0\n\n    # DeepMerge — combines two deep streams\n    dm = nuke.createNode('DeepMerge', inpanel=False)\n    dm['label'].setValue('Deep Merge')\n    dm.setXpos(base_x)\n    dm.setYpos(base_y)\n    if len(sel) >= 2:\n        dm.setInput(0, sel[0])\n        dm.setInput(1, sel[1])\n    elif len(sel) == 1:\n        dm.setInput(0, sel[0])\n\n    # DeepToImage to flatten\n    d2i = nuke.createNode('DeepToImage', inpanel=False)\n    d2i['label'].setValue('Flatten Deep')\n    d2i.setInput(0, dm)\n    d2i.setXpos(base_x)\n    d2i.setYpos(base_y + 100)\n\n    __result__ = f'Deep comp setup created: DeepMerge > DeepToImage. Connect deep inputs to the merge node.'"
  }
}

Deep Holdout pattern:
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Deep Holdout'):\n    sel = nuke.selectedNode() if nuke.selectedNodes() else None\n    base_x = sel.xpos() if sel else 0\n    base_y = (sel.ypos() + 100) if sel else 0\n\n    dh = nuke.createNode('DeepHoldout', inpanel=False)\n    dh['label'].setValue('Deep Holdout')\n    dh.setXpos(base_x)\n    dh.setYpos(base_y)\n    if sel:\n        dh.setInput(0, sel)\n\n    __result__ = f'Deep Holdout node created: {dh.name()}'"
  }
}
