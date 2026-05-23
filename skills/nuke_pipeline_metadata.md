# Skill: Nuke Pipeline & Metadata Expert

Triggers:
* metadata
* modify metadata
* read metadata
* exr metadata
* write metadata
* metadata keys
* timecode
* camera metadata
* camera data
* focal length
* nuke pipeline
* pipeline callback
* filename filter
* custom menu icon
* Viewer Lock
* VL
* bake camera

Behavior:
Guide the user and write Python/TCL code to interact with Nuke's metadata, manage render/read pipelines, and build custom GUI elements like toolbar menu icons (e.g. for Viewer Lock / VL utility). Always use proper error handling, fraction/matrix parsing, and ensure DAG layout standards are met.

---

## 1. Accessing & Reading Metadata

In Nuke, metadata is accessed via the `.metadata()` method on any node that processes image data (most commonly `Read` nodes).

### List All Metadata Keys
To print all metadata keys and values to the script editor:
```python
node = nuke.selectedNode()
metadata = node.metadata()
for key in sorted(metadata.keys()):
    print(f"{key}: {metadata[key]}")
```

### Accessing Specific Keys
```python
# Access a specific key at the current frame
focal = node.metadata("exr/nuke/camera/focal")

# Access metadata at a specific frame
timecode = node.metadata("input/timecode", frame=1001)
```

### Parsing Fractional & List Values
Metadata keys sometimes return strings, fractions, or stringified lists. Use the helper below to parse them:
```python
import ast

def parse_metadata_value(val):
    if val is None:
        return None
    # 1. Handle standard numbers
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        # 2. Handle stringified lists/matrices (e.g., "[1, 0, 0, 0, 0, 1, 0, 0]")
        if val.strip().startswith("[") and val.strip().endswith("]"):
            try:
                return ast.literal_eval(val)
            except Exception:
                pass
        # 3. Handle fractions (e.g., "50/1" or "35/2")
        if "/" in val:
            try:
                num, denom = val.split("/")
                return float(num) / float(denom)
            except (ValueError, ZeroDivisionError):
                pass
        # 4. Clean units (e.g., "50mm" or "18.6inches")
        clean_val = val.replace("mm", "").replace("inches", "").strip()
        try:
            return float(clean_val)
        except ValueError:
            return val
    return val
```

---

## 2. Modifying & Injecting Metadata

Nuke does not allow direct python dictionary modification of the stream metadata. You must insert a `ModifyMetaData` node to modify or inject metadata.

### Setting/Removing Keys Programmatically
The `ModifyMetaData` node's `metadata` knob accepts TCL-formatted instructions:
*   `{set key value}`: Adds or updates a key.
*   `{remove key}`: Deletes a key from the stream.

```python
import nuke

def apply_metadata_modifications(node, data_to_set=None, keys_to_remove=None):
    """
    Creates a ModifyMetaData node downstream of the given node.
    """
    mmd = nuke.createNode("ModifyMetaData", inpanel=False)
    mmd.setInput(0, node)
    
    script_lines = []
    
    # Add set instructions
    if data_to_set:
        for key, value in data_to_set.items():
            # Ensure values with spaces are wrapped in quotes
            script_lines.append(f'{{set "{key}" "{value}"}}')
            
    # Add remove instructions
    if keys_to_remove:
        for key in keys_to_remove:
            script_lines.append(f'{{remove "{key}"}}')
            
    # Apply script to the metadata knob
    mmd["metadata"].fromScript("\n".join(script_lines))
    return mmd

# Example Usage:
# read_node = nuke.toNode("Read1")
# apply_metadata_modifications(
#     node=read_node,
#     data_to_set={"exr/artist": "{user_name}", "exr/shot": "SH010"},
#     keys_to_remove=["exr/nuke/camera/matrix"]
# )
```

---

## 3. Creating a Camera Node from Metadata

You can bake camera transform matrices, focal length, and aperture from EXR metadata into a animated Camera node.

```python
import nuke
import ast

def bake_camera_from_metadata(read_node, first_frame=None, last_frame=None):
    if first_frame is None:
        first_frame = int(read_node.firstFrame())
    if last_frame is None:
        last_frame = int(read_node.lastFrame())
        
    # Create the Camera node
    cam = nuke.createNode("Camera2", inpanel=False)
    cam["useMatrix"].setValue(True)
    
    # Animate knobs
    cam["matrix"].setAnimated()
    cam["focal"].setAnimated()
    cam["haperture"].setAnimated()
    cam["vaperture"].setAnimated()
    
    for frame in range(first_frame, last_frame + 1):
        # 1. Set the transform matrix
        matrix_val = read_node.metadata("exr/nuke/camera/matrix", frame)
        if matrix_val:
            if isinstance(matrix_val, str):
                matrix_list = ast.literal_eval(matrix_val)
            else:
                matrix_list = list(matrix_val)
                
            for i, val in enumerate(matrix_list):
                cam["matrix"].setValueAt(val, frame, i)
                
        # 2. Set the focal length
        focal_val = read_node.metadata("exr/nuke/camera/focal", frame)
        if focal_val is not None:
            # Handle fraction parsing
            focal_parsed = parse_metadata_value(str(focal_val))
            cam["focal"].setValueAt(float(focal_parsed), frame)
            
        # 3. Set apertures
        hap_val = read_node.metadata("exr/nuke/camera/haperture", frame)
        if hap_val is not None:
            hap_parsed = parse_metadata_value(str(hap_val))
            cam["haperture"].setValueAt(float(hap_parsed), frame)
            
        vap_val = read_node.metadata("exr/nuke/camera/vaperture", frame)
        if vap_val is not None:
            vap_parsed = parse_metadata_value(str(vap_val))
            cam["vaperture"].setValueAt(float(vap_parsed), frame)
            
    __result__ = f"Baked camera {cam.name()} from frame {first_frame} to {last_frame}"
    return cam
```

---

## 4. Custom Menu Icons & Viewer Lock (VL)

You can customize Nuke's UI to add icons or scripts (like a custom **Viewer Lock / VL** tool) to run Python, TCL, or clear inputs.

### Registering custom icons in `menu.py`
To add custom icons/menu items that run Python scripts or TCL commands:
```python
import nuke

# 1. Get the Nodes toolbar (left sidebar)
toolbar = nuke.menu("Nodes")

# 2. Create a custom sub-menu with an icon
# Nuke searches for icon files in its plugin paths (e.g. .nuke/icons/)
custom_menu = toolbar.addMenu("StudioTools", icon="StudioTools.png")

# 3. Add a command running Python
custom_menu.addCommand(
    "Setup Viewer Lock (VL)",
    "import viewer_lock; viewer_lock.toggle_lock()",
    icon="VL_lock.png",
    shortcut="Shift+V"
)

# 4. Add a command running TCL expression (or a blank script setup)
custom_menu.addCommand(
    "Create Empty Script Node",
    "nuke.createNode('NoOp', 'name VL_Script label {[value this.name]}')",
    icon="VL_empty.png"
)
```

### Implementing a Python-based Viewer Lock (VL)
This script locks or unlocks a viewer's inputs:
```python
# Save this file as viewer_lock.py in your .nuke/ or plugin path
import nuke

def toggle_lock():
    viewer = nuke.activeViewer()
    if not viewer:
        nuke.message("No active viewer found!")
        return
        
    v_node = viewer.node()
    
    # Check if a custom lock knob already exists
    if "vl_locked" not in v_node.knobs():
        # Create a boolean checkbox knob
        lock_knob = nuke.Boolean_Knob("vl_locked", "Viewer Input Lock", False)
        v_node.addKnob(lock_knob)
        
    # Toggle the value
    current_state = v_node["vl_locked"].value()
    new_state = not current_state
    v_node["vl_locked"].setValue(new_state)
    
    if new_state:
        # Save current input connections to lock them
        locked_inputs = {}
        for i in range(10):
            input_node = v_node.input(i)
            locked_inputs[i] = input_node.name() if input_node else None
        
        # Store locked inputs in a hidden knob or string knob
        if "vl_data" not in v_node.knobs():
            data_knob = nuke.String_Knob("vl_data", "Lock Data")
            data_knob.setVisible(False)
            v_node.addKnob(data_knob)
        v_node["vl_data"].setValue(str(locked_inputs))
        nuke.message("Viewer Lock Enabled (VL)")
    else:
        nuke.message("Viewer Lock Disabled (VL)")
```

---

## 5. Pipeline Callbacks & Path Mapping

Callbacks automate critical actions across the studio pipeline:

### Filename Filter Callback (`addFilenameFilter`)
Useful for cross-platform rendering (Windows <-> Linux/macOS) or replacing pipeline env vars:
```python
import os
import nuke

def pipeline_filename_filter(filename):
    # 1. Resolve environment variables
    filename = os.path.expandvars(filename)
    
    # 2. Translate paths between Windows and Linux
    if nuke.env["LINUX"]:
        filename = filename.replace("C:/projects/", "/mnt/projects/")
        filename = filename.replace("\\", "/")
    else:
        filename = filename.replace("/mnt/projects/", "C:/projects/")
        
    return filename

# Register filter
nuke.addFilenameFilter(pipeline_filename_filter)
```

### Validate Output Path (`addValidateFilename`)
Prevents rendering unless files conform to strict shot/naming standards:
```python
import re

def validate_render_path(filename):
    # Enforce standard name format: /renders/seq_shot/version/seq_shot_version.####.exr
    pattern = r"/renders/[A-Za-z0-9]+_[A-Za-z0-9]+/v\d+/[A-Za-z0-9]+_[A-Za-z0-9]+_v\d+\.\d+\.exr"
    if not re.search(pattern, filename, re.IGNORECASE):
        # Returning False blocks the render button
        nuke.message("Error: Render path does not match naming conventions!")
        return False
    return True

nuke.addValidateFilename(validate_render_path, nodeClass="Write")
```

---

## 6. Official Foundry Developer Resources

For official API reference guides and developer resources, visit the following links:
- **Nuke Python Developer Guide**: [https://learn.foundry.com/nuke/developers/](https://learn.foundry.com/nuke/developers/)
- **Nuke BlinkScript Guide & API Reference**: [https://learn.foundry.com/nuke/developers/17.0/BlinkUserGuide/BlinkKernelAPIReference.html](https://learn.foundry.com/nuke/developers/17.0/BlinkUserGuide/BlinkKernelAPIReference.html)
- **Nuke C++ NDK & Core Developer Hub**: [https://www.foundry.com/products/nuke/developers](https://www.foundry.com/products/nuke/developers)
- **Foundry Learn & Custom Tool Creation Courses**: [https://learn.foundry.com](https://learn.foundry.com)

