# Skill: Chromatic Aberration

Triggers:
* chromatic aberration
* RGB split
* lens fringing
* color fringing
* ca effect

Behavior:
Create a set of nodes that split R, G, B channels into separate streams, apply slightly different Transform scales to each, then merge them back together to simulate lens chromatic aberration.

Example implementation:
1. Create three Shuffle2 nodes to isolate R, G, B channels.
2. Apply Transform to R and B channels with slight scale offsets (e.g. R=1.002, B=0.998).
3. Merge R, G, B back using two Merge (plus) nodes.
4. Connect to selected node if one exists.

Tool:
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Chromatic Aberration Setup'):\n    sel = nuke.selectedNode() if nuke.selectedNodes() else None\n    base_x = sel.xpos() if sel else 0\n    base_y = (sel.ypos() + 100) if sel else 0\n\n    # Red channel\n    sh_r = nuke.createNode('Shuffle2', inpanel=False)\n    sh_r['in1'].setValue('rgba')\n    sh_r['mappings'].setValue([(0, 0, 0, 0), (0, 0, 0, 1), (0, 0, 0, 2), (0, 3, 0, 3)])\n    sh_r['label'].setValue('RED')\n    sh_r.setXpos(base_x - 150)\n    sh_r.setYpos(base_y)\n    if sel: sh_r.setInput(0, sel)\n\n    xf_r = nuke.createNode('Transform', inpanel=False)\n    xf_r['scale'].setValue(1.002)\n    xf_r['center'].setValue([nuke.root().width()/2, nuke.root().height()/2])\n    xf_r['label'].setValue('R scale')\n    xf_r.setInput(0, sh_r)\n    xf_r.setXpos(base_x - 150)\n    xf_r.setYpos(base_y + 80)\n\n    # Green channel (no transform — reference)\n    sh_g = nuke.createNode('Shuffle2', inpanel=False)\n    sh_g['in1'].setValue('rgba')\n    sh_g['mappings'].setValue([(0, 1, 0, 0), (0, 1, 0, 1), (0, 1, 0, 2), (0, 3, 0, 3)])\n    sh_g['label'].setValue('GREEN')\n    sh_g.setXpos(base_x)\n    sh_g.setYpos(base_y)\n    if sel: sh_g.setInput(0, sel)\n\n    # Blue channel\n    sh_b = nuke.createNode('Shuffle2', inpanel=False)\n    sh_b['in1'].setValue('rgba')\n    sh_b['mappings'].setValue([(0, 2, 0, 0), (0, 2, 0, 1), (0, 2, 0, 2), (0, 3, 0, 3)])\n    sh_b['label'].setValue('BLUE')\n    sh_b.setXpos(base_x + 150)\n    sh_b.setYpos(base_y)\n    if sel: sh_b.setInput(0, sel)\n\n    xf_b = nuke.createNode('Transform', inpanel=False)\n    xf_b['scale'].setValue(0.998)\n    xf_b['center'].setValue([nuke.root().width()/2, nuke.root().height()/2])\n    xf_b['label'].setValue('B scale')\n    xf_b.setInput(0, sh_b)\n    xf_b.setXpos(base_x + 150)\n    xf_b.setYpos(base_y + 80)\n\n    # Merge R + G\n    m1 = nuke.createNode('Merge2', inpanel=False)\n    m1['operation'].setValue('plus')\n    m1['label'].setValue('R + G')\n    m1.setInput(0, sh_g)\n    m1.setInput(1, xf_r)\n    m1.setXpos(base_x)\n    m1.setYpos(base_y + 180)\n\n    # Merge (R+G) + B\n    m2 = nuke.createNode('Merge2', inpanel=False)\n    m2['operation'].setValue('plus')\n    m2['label'].setValue('+ B = CA')\n    m2.setInput(0, m1)\n    m2.setInput(1, xf_b)\n    m2.setXpos(base_x)\n    m2.setYpos(base_y + 260)\n\n    __result__ = 'Chromatic aberration setup created with R/G/B split and scale offsets.'"
  }
}
