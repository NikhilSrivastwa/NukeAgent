# Skill: Local Documentation Reader

Triggers:
* look up documentation
* lookup API
* offline reference
* TCL reference
* BlinkScript documentation
* UI customization manual
* python api docs
* nuke developer manual
* offline docs
* read developer documentation
* syntax reference
* TCL
* BlinkScript
* documentation
* developer manual
* python api
* offline reference

Behavior:
When the user asks to look up documentation or check syntax on Nuke Python, TCL, BlinkScript, or UI Customization:
1. Locate the correct offline reference guide in the `docs/` directory:
   - Nuke Python API: [nuke_python_api.md](file:///{project_root_encoded}/docs/nuke_python_api.md)
   - Nuke TCL Reference: [nuke_tcl_reference.md](file:///{project_root_encoded}/docs/nuke_tcl_reference.md)
   - Nuke BlinkScript API: [nuke_blinkscript_api.md](file:///{project_root_encoded}/docs/nuke_blinkscript_api.md)
   - Nuke UI Customization: [nuke_ui_customization.md](file:///{project_root_encoded}/docs/nuke_ui_customization.md)
2. Use the `view_file` tool to open the file and read the exact syntax, code block structures, and rules.
3. Formulate your response using the verified content from the offline manual, rather than guessing or referencing out-of-date information.

Tool:
{
  "tool": "view_file",
  "params": {
    "AbsolutePath": "{project_root}/docs/nuke_python_api.md"
  }
}
