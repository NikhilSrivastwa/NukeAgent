# Skill: Gizmo Builder

Triggers:
* create gizmo
* build tool
* build gizmo
* group node
* wrap into gizmo
* make gizmo
* wrap nodes

Behavior:
Select nodes, copy them into a new Group, and add Input/Output nodes so the group functions as a reusable tool. Optionally add a custom tab with user-facing knobs.

Tool:
{
  "tool": "nuke_run_python",
  "params": {
    "code": "import nuke\nimport nukescripts\n\nwith nuke.Undo('Create Gizmo'):\n    selected = nuke.selectedNodes()\n    if not selected:\n        __result__ = 'Error: No nodes selected. Select nodes first.'\n    else:\n        # Copy selected nodes to clipboard\n        nuke.nodeCopy('%clipboard%')\n        \n        # Create a Group\n        group = nuke.createNode('Group', inpanel=False)\n        group['name'].setValue('CustomTool')\n        \n        # Enter the group and paste nodes\n        group.begin()\n        nuke.nodePaste('%clipboard%')\n        \n        # Make sure Input and Output exist\n        inp = None\n        out = None\n        for n in nuke.allNodes():\n            if n.Class() == 'Input':\n                inp = n\n            if n.Class() == 'Output':\n                out = n\n        \n        if not inp:\n            inp = nuke.createNode('Input', inpanel=False)\n        if not out:\n            out = nuke.createNode('Output', inpanel=False)\n        \n        nuke.autoplace_all()\n        group.end()\n        \n        # Add a custom tab\n        tab = nuke.Tab_Knob('custom_tab', 'Tool Controls')\n        group.addKnob(tab)\n        \n        __result__ = f'Created gizmo with {len(selected)} nodes wrapped inside.'"
  }
}
