# Skill: Relight Setup

Triggers:
* relight
* relighting
* light direction
* normal pass
* position pass
* relight using normals
* add light
* change lighting

Behavior:
Build a relight setup using N (normals) and P (position) AOV passes. Use a Grade or Expression node to simulate a directional light using dot product of normal and light direction.

Tool:
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Relight Setup'):\n    sel = nuke.selectedNode() if nuke.selectedNodes() else None\n    base_x = sel.xpos() if sel else 0\n    base_y = (sel.ypos() + 100) if sel else 0\n\n    # Shuffle normals to RGB\n    sh_n = nuke.createNode('Shuffle2', inpanel=False)\n    sh_n['label'].setValue('Normals')\n    sh_n.setXpos(base_x)\n    sh_n.setYpos(base_y)\n    if sel:\n        sh_n.setInput(0, sel)\n    # User should set in1 to their normal layer (N, normal, etc.)\n\n    # Expression node for directional light (dot product)\n    expr = nuke.createNode('Expression', inpanel=False)\n    expr['label'].setValue('Directional Light')\n    # Light direction: (0.5, 0.8, 0.3) normalized\n    expr['expr0'].setValue('clamp(r*0.5 + g*0.8 + b*0.3, 0, 1)')\n    expr['expr1'].setValue('clamp(r*0.5 + g*0.8 + b*0.3, 0, 1)')\n    expr['expr2'].setValue('clamp(r*0.5 + g*0.8 + b*0.3, 0, 1)')\n    expr.setInput(0, sh_n)\n    expr.setXpos(base_x)\n    expr.setYpos(base_y + 80)\n\n    # Grade to control light intensity and color\n    grade = nuke.createNode('Grade', inpanel=False)\n    grade['label'].setValue('Light Intensity')\n    grade['white'].setValue(1.5)\n    grade.setInput(0, expr)\n    grade.setXpos(base_x)\n    grade.setYpos(base_y + 160)\n\n    # Merge with original beauty\n    merge = nuke.createNode('Merge2', inpanel=False)\n    merge['operation'].setValue('multiply')\n    merge['label'].setValue('Apply Relight')\n    merge.setInput(1, grade)\n    if sel:\n        merge.setInput(0, sel)\n    merge.setXpos(base_x)\n    merge.setYpos(base_y + 240)\n\n    __result__ = 'Relight setup created: Normals > Dot Product > Grade > Multiply merge. Adjust light direction in Expression node.'"
  }
}
