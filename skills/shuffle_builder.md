# Skill: Shuffle Layer Builder

Triggers:
* shuffle layer
* shuffle channels
* split layers
* extract pass
* extract channel
* layer to rgba
* channel shuffle
* split aov
* isolate channel

Behavior:
Create Shuffle2 nodes to isolate specific EXR layers/channels into RGBA streams. Can build one or multiple shuffle nodes depending on the request. Always label the shuffle clearly.

Tool:
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Shuffle Layer'):\n    sel = nuke.selectedNode() if nuke.selectedNodes() else None\n    base_x = sel.xpos() if sel else 0\n    base_y = (sel.ypos() + 100) if sel else 0\n\n    # Get available layers from the selected node\n    if sel:\n        channels = sel.channels()\n        layers = sorted(set(c.split('.')[0] for c in channels if '.' in c))\n    else:\n        layers = ['rgba']\n\n    sh = nuke.createNode('Shuffle2', inpanel=False)\n    sh['label'].setValue('Layer Shuffle')\n    sh.setXpos(base_x)\n    sh.setYpos(base_y)\n    if sel:\n        sh.setInput(0, sel)\n\n    if sel and layers:\n        __result__ = f'Shuffle created. Available layers: {layers[:20]}. Set in1 to desired layer.'\n    else:\n        __result__ = f'Shuffle created: {sh.name()}. Connect input and set layer.'"
  }
}

Multi-layer split pattern (creates one shuffle per layer):
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Split All Layers'):\n    sel = nuke.selectedNode() if nuke.selectedNodes() else None\n    if not sel:\n        __result__ = 'Error: Select a Read node with multi-channel EXR first.'\n    else:\n        channels = sel.channels()\n        layers = sorted(set(c.split('.')[0] for c in channels if '.' in c))\n        layers = [l for l in layers if l != 'rgba']  # skip default rgba\n\n        created = []\n        for i, layer in enumerate(layers[:12]):\n            sh = nuke.createNode('Shuffle2', inpanel=False)\n            sh['label'].setValue(layer)\n            sh.setInput(0, sel)\n            sh.setXpos(sel.xpos() + i * 120)\n            sh.setYpos(sel.ypos() + 120)\n            created.append(layer)\n\n        __result__ = f'Split {len(created)} layers: {created}'"
  }
}
