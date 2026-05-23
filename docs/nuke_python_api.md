# Nuke Python API Reference Manual

This manual provides a detailed offline reference for the Nuke Python API (`nuke` and `nukescripts` modules). It is designed to guide both developers and autonomous agents in writing correct, safe, and efficient scripts for Nuke.

---

## 1. Importing the API
In any script executed inside Nuke, import the core modules:
```python
import nuke
import nukescripts
```

---

## 2. Node Graph Operations

### Creating Nodes
- **`nuke.createNode(node_class, knobs="", inpanel=True)`**: Interactive creation. Auto-connects to selected nodes, applies user knob defaults, and opens the properties panel.
- **`nuke.nodes.NodeClass(**knobs)`**: Headless creation. Best for batch scripts. Does not auto-connect, does not open panels, and ignores defaults.

```python
# Interactive (GUI-friendly)
blur = nuke.createNode("Blur", "size 10 name MyBlur", inpanel=False)

# Scripted (headless/pipeline)
grade = nuke.nodes.Grade(name="MyGrade", blackpoint=0.02)
```

### Retrieving Nodes
- **`nuke.allNodes(filter_type=None)`**: Returns a list of all nodes in the root context.
- **`nuke.toNode(node_name)`**: Finds a node by name. Returns `None` if not found.
- **`nuke.selectedNode()`**: Returns the primary selected node (raises `ValueError` if none/multiple selected).
- **`nuke.selectedNodes()`**: Returns a list of all selected nodes.

```python
# Iterate through all Read nodes
for node in nuke.allNodes("Read"):
    print(node["file"].value())
    
# Find specific node
write_node = nuke.toNode("Write1")
```

### Connecting Nodes
```python
# Connect input 0 of MyGrade to MyBlur
grade.setInput(0, blur)

# Clear input connection
grade.setInput(0, None)

# Get node connected to input 0
parent = grade.input(0)
```

### Node Position and DAG Layout
```python
# Get coordinates
x = node.xpos()
y = node.ypos()

# Set position
node.setXpos(x + 100)
node.setYpos(y + 50)
```

---

## 3. Working with Knobs (Node Attributes)

### Accessing Knobs
```python
# Get knob object
size_knob = node["size"]

# Get value (evaluated at current frame)
size_val = size_knob.value()

# Set value
size_knob.setValue(15.0)
```

### Common Knob Types & Value Formats
- **`Double_Knob` / `Int_Knob`**: Accepts floats/ints.
- **`String_Knob` / `File_Knob`**: Accepts strings.
- **`Boolean_Knob`**: Accepts `True` or `False`.
- **`Enumeration_Knob`**: Accepts string names or integer indices.
- **`XY_Knob` / `WH_Knob`**: Accepts list `[x, y]`.
- **`Color_Knob` / `AColor_Knob`**: Accepts list `[r, g, b, a]`.

```python
# Enumeration dropdown
node["filter"].setValue("Box")      # Set by name
node["filter"].setValue(0)          # Set by index

# Array knobs
node["translate"].setValue([10.0, -5.0])
```

### Knob Animations & Expressions
```python
# Set an expression on a knob
node["size"].setExpression("parent.Grade1.whitepoint")

# Remove expression
node["size"].clearAnimated()

# Animate knob values
knob = node["size"]
knob.setAnimated()
knob.setValueAt(5.0, 1001)   # value=5.0, frame=1001
knob.setValueAt(12.5, 1010)  # value=12.5, frame=1010

# Evaluate animated knob at specific frame
val_at_frame = knob.getValueAt(1005)
```

---

## 4. Channels, Layers & Formats

### Listing Channels and Layers
```python
# List all channels in the script
all_channels = nuke.channels()

# List all layers in the script
all_layers = nuke.layers()

# Get channels present on a specific node
node_channels = node.channels()
```

### Creating Custom Layers & Channels
```python
# Create a new layer with three channels
new_layer = nuke.Layer("my_layer", ["my_layer.red", "my_layer.green", "my_layer.blue"])
```

### Formats (Resolution settings)
```python
# Create a custom format
fmt = nuke.Format(1920, 1080, 1.0, "HD_1080_Custom")

# Get root format list
formats = nuke.formats()

# Set default format on root
nuke.root()["format"].setValue(fmt)
```

---

## 5. Script & Project Administration

### Root Node (Project Settings)
The `Root` node represents the project properties:
```python
root = nuke.root()

# Frame Range
root["first_frame"].setValue(1001)
root["last_frame"].setValue(1100)
root["fps"].setValue(24.0)

# Color Management (OCIO)
root["colorManagement"].setValue("OCIO")
root["OCIO_config"].setValue("aces_1.2")
```

### Saving, Loading & Copying
```python
# Save current script
nuke.scriptSaveAs("C:/path/to/my_script.nk")

# Import another script
nuke.nodePaste("C:/path/to/template.nk")

# Clear the current script
nuke.scriptClear()
```

### Rendering via Write Nodes
- **`nuke.execute(write_node, start, end, increment)`**: Renders frames.
- **`nuke.render(write_node, start, end)`**: Equivalent to `execute`.

```python
# Render frames 1001-1050 for Write1
nuke.execute("Write1", 1001, 1050, 1)
```
