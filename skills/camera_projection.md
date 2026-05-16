# Skill: Camera Projection / Matte Painting

Triggers:
* camera projection
* projection setup
* matte painting
* project3d
* card projection
* Project3D
* projection mapping
* camera map

Behavior:
Build a projection setup: texture → Project3D → ScanlineRender. Requires a camera and geometry (Card2 or imported geo). The texture is projected through the camera onto the geometry.

Tool:
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\n\nwith nuke.Undo('Camera Projection Setup'):\n    base_x = 0\n    base_y = 0\n    sel = nuke.selectedNodes()\n    if sel:\n        base_x = sel[0].xpos()\n        base_y = sel[0].ypos() + 150\n\n    # Camera\n    cam = nuke.createNode('Camera2', inpanel=False)\n    cam['label'].setValue('Projection Camera')\n    cam.setXpos(base_x + 200)\n    cam.setYpos(base_y)\n\n    # Card (projection surface)\n    card = nuke.createNode('Card2', inpanel=False)\n    card['label'].setValue('Projection Card')\n    card['translate'].setValue([0, 0, -500])\n    card.setXpos(base_x + 400)\n    card.setYpos(base_y)\n\n    # Project3D\n    proj = nuke.createNode('Project3D2', inpanel=False)\n    proj['label'].setValue('Project Texture')\n    proj.setXpos(base_x)\n    proj.setYpos(base_y + 100)\n    # Input 0 = texture (connect selected Read if available)\n    if sel:\n        proj.setInput(0, sel[0])\n    proj.setInput(1, cam)\n\n    # ScanlineRender\n    sr = nuke.createNode('ScanlineRender', inpanel=False)\n    sr['label'].setValue('Render Projection')\n    sr.setInput(0, proj)      # bg / material\n    sr.setInput(1, card)      # geo\n    sr.setInput(2, cam)       # camera\n    sr.setXpos(base_x)\n    sr.setYpos(base_y + 200)\n\n    __result__ = 'Projection setup created: Camera > Project3D > Card > ScanlineRender. Connect your texture to Project3D input 0.'"
  }
}
