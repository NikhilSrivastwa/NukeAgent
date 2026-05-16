# Skill: AOV Rebuild / Beauty Rebuild

Triggers:
* aov rebuild
* beauty rebuild
* multipass rebuild
* reconstruct beauty
* aov recombine
* pass rebuild
* rebuild from passes
* light pass rebuild

Behavior:
Build a CG multipass beauty rebuild tree. Shuffle each AOV pass (diffuse, specular, reflection, refraction, sss, emission) into separate RGBA streams, add a Grade node per pass for individual control, then merge all together with additive (plus) operations.

Tool:
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('AOV Beauty Rebuild'):\n    sel = nuke.selectedNode() if nuke.selectedNodes() else None\n    base_x = sel.xpos() if sel else 0\n    base_y = (sel.ypos() + 150) if sel else 0\n\n    passes = [\n        ('diffuse_direct', 'Diff Direct'),\n        ('diffuse_indirect', 'Diff Indirect'),\n        ('specular_direct', 'Spec Direct'),\n        ('specular_indirect', 'Spec Indirect'),\n        ('reflection', 'Reflection'),\n        ('refraction', 'Refraction'),\n        ('sss', 'SSS'),\n        ('emission', 'Emission'),\n    ]\n\n    spacing = 140\n    grade_nodes = []\n\n    for i, (layer, label) in enumerate(passes):\n        x = base_x + i * spacing\n\n        sh = nuke.createNode('Shuffle2', inpanel=False)\n        sh['label'].setValue(label)\n        sh.setXpos(x)\n        sh.setYpos(base_y)\n        if sel:\n            sh.setInput(0, sel)\n        # User sets in1 to their AOV layer name\n\n        gr = nuke.createNode('Grade', inpanel=False)\n        gr['label'].setValue(label)\n        gr.setInput(0, sh)\n        gr.setXpos(x)\n        gr.setYpos(base_y + 80)\n        grade_nodes.append(gr)\n\n    # Merge chain: plus all passes\n    current = grade_nodes[0]\n    for gr in grade_nodes[1:]:\n        m = nuke.createNode('Merge2', inpanel=False)\n        m['operation'].setValue('plus')\n        m['label'].setValue(f'+ {gr[\"label\"].value()}')\n        m.setInput(0, current)\n        m.setInput(1, gr)\n        m.setXpos(current.xpos())\n        m.setYpos(current.ypos() + 100)\n        current = m\n\n    __result__ = f'Beauty rebuild created with {len(passes)} AOV passes merged additively.'"
  }
}
