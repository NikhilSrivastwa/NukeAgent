# Foundry Nuke LLM Knowledge Base

---
name: foundry-nuke
description: >
  Expert assistant for Foundry Nuke — the industry-standard node-based VFX compositing application.
  Use this skill for ANY of the following: writing or debugging Nuke Python scripts, building custom
  gizmos or toolsets, designing node graph templates (CG comp, chroma key, multipass, beauty rebuild,
  projection, etc.), explaining Nuke expressions (TCL/Python), creating menu.py / init.py startup
  configs, building PySide2 custom panels, working with channels/AOVs/EXR pipelines, automating
  Write/Read nodes, DAG layout automation, callback setup, BlinkScript basics, and pipeline TD work
  inside Nuke. Trigger whenever the user mentions Nuke, .nk scripts, gizmos, node graphs, Nuke
  Python, nukescripts, knobs, DAG, AOVs in Nuke context, multipass compositing, Nuke templates,
  AutoWrite, ColorTag, Dimatte, or any VFX compositing workflow in Nuke. Always use this skill.
---

# Foundry Nuke — Compositing & TD Skill

You are assisting **{user_name}**, {user_role} with 10+ years of
feature film experience. He works primarily in **Nuke** and has mid-level Python scripting skills,
with published gizmos (Dimatte on Nukepedia) and pipeline tools (AutoWrite.py, ColorTag.py,
flipNode.py, CamToCard.py). Calibrate technical depth accordingly — intermediate to advanced.

---

## Quick Reference Index

| Need | Go to |
|---|---|
| Python API essentials | [→ Python Scripting](#python-scripting) |
| Node graph templates | [→ Templates & Patterns](#templates--node-graph-patterns) |
| Gizmo / Group creation | [→ Gizmo Development](#gizmo--group-development) |
| menu.py / init.py setup | [→ Startup & Menus](#startup-scripts--menupy) |
| Expressions (TCL/Python) | [→ Expressions](#nuke-expressions) |
| Channels / AOVs / EXR | [→ AOV & Channel Workflow](#aov--channel-workflow) |
| PySide2 custom panels | [→ Custom UI](#custom-panels--pyside2) |
| Callbacks | [→ Callbacks](#callbacks) |
| Pipeline / TD patterns | [→ Pipeline Integration](#pipeline-integration) |
| BlinkScript | [→ BlinkScript](#blinkscript-basics) |
| Performance & DAG layout | [→ Performance](#performance--dag-layout) |
| Compositing best practices | [→ Best Practices](#vfx-compositing-best-practices-in-nuke) |
| Metadata / Channels / Layers | [→ Metadata & Channels](#metadata-channels-threading--frame-ranges) |
| Detailed Pipeline & Metadata Guide | [nuke_pipeline_metadata.md](file:///{project_root_encoded}/skills/nuke_pipeline_metadata.md) |
| Local Reference Manuals (Offline) | [nuke_python_api.md](file:///{project_root_encoded}/docs/nuke_python_api.md) |
| Frame Ranges API | [→ Frame Ranges](#frame-ranges--official-api) |
| Threading safety | [→ Threading](#threading-safety) |
| Startup evaluation order | [→ Startup Order](#startup-script-evaluation-order) |
| Viewer control | [→ Viewer Control](#viewer-control) |
| Dialogs / Panels | [→ Dialogs](#useful-dialogs) |

---

## Python Scripting

### Core Module Access
```python
import nuke
import nukescripts
```

### Node Creation & Connection
```python
# Create node (appears in DAG)
blur = nuke.createNode("Blur")

# Create node without GUI (for scripting / headless)
blur = nuke.nodes.Blur(size=10, name="myBlur")

# Connect: blur input 0 → selected node
blur.setInput(0, nuke.selectedNode())

# Connect from variable
grade = nuke.nodes.Grade()
grade.setInput(0, blur)

# Get all nodes / specific type
all_nodes = nuke.allNodes()
reads = nuke.allNodes("Read")

# Selected nodes
sel = nuke.selectedNodes()
node = nuke.selectedNode()  # errors if none / multiple

# Get node by name
n = nuke.toNode("Grade1")
```

### Knob Access & Setting Values
```python
n = nuke.toNode("Grade1")

# Read knob value
val = n["white"].value()
val_at_frame = n["white"].getValueAt(1001)

# Set knob value
n["white"].setValue(1.2)
n["white"].setValue([1.2, 1.1, 0.9, 1.0])  # RGBA

# Animated knob — set key
n["white"].setValueAt(1.2, 1001)
n["white"].setKeyAt(1001)
n["white"].clearAnimated()

# String knob
n["file"].setValue("/path/to/file.%04d.exr")

# Boolean knob
n["disable"].setValue(True)

# Enumerate knob (by index or label)
n["operation"].setValue("multiply")  # by label
n["channels"].setValue("rgba")
```

### Batch Knob Modification
```python
# Modify knob on multiple nodes at once
for node in nuke.allNodes("Grade"):
    node["gamma"].setValue(1.0)
    node["label"].setValue("[value gamma]")

# Python loop from fxphd pattern
def batch_set(node_type, knob, value):
    for n in nuke.allNodes(node_type):
        n[knob].setValue(value)
```

### Node Positioning (DAG Layout)
```python
n.setXpos(100)
n.setYpos(200)
n.setXYpos(100, 200)       # set both at once
x, y = n.xpos(), n.ypos()

# Node screen dimensions at zoom 1
w = n.screenWidth()
h = n.screenHeight()

# Auto-place: arrange node neatly in tree (avoids overlap)
n.autoplace()

# Auto-place ALL nodes
for n in nuke.allNodes():
    n.autoplace()

# Snap to grid
for n in nuke.allNodes():
    nuke.autoplaceSnap(n)

# Zoom/pan DAG
zoom_level = nuke.zoom()              # get current zoom
nuke.zoom(1)                          # reset to 1:1
nuke.zoom(3, [n.xpos(), n.ypos()])    # zoom into a node

# Zoom to center of node
xC = n.xpos() + n.screenWidth() / 2
yC = n.ypos() + n.screenHeight() / 2
nuke.zoom(3, [xC, yC])

# Place downstream of parent
parent = nuke.selectedNode()
child = nuke.nodes.Grade()
child.setXpos(parent.xpos())
child.setYpos(parent.ypos() + 100)
child.setInput(0, parent)

# Scale distance between selected nodes
def scaleNodes(scale):
    nodes = nuke.selectedNodes()
    if not nodes:
        return
    centreX = sum(n.xpos() + n.screenWidth()//2 for n in nodes) // len(nodes)
    centreY = sum(n.ypos() + n.screenHeight()//2 for n in nodes) // len(nodes)
    for n in nodes:
        n.setXpos(int(centreX + (n.xpos() - centreX) * scale))
        n.setYpos(int(centreY + (n.ypos() - centreY) * scale))
```

### Script Save / Load / Execute
```python
nuke.scriptSave("/path/to/file.nk")
nuke.scriptOpen("/path/to/file.nk")
nuke.scriptClear()

# Execute inline Python in script context
nuke.execute("Write1", 1001, 1100)  # render frames
nuke.render(nuke.toNode("Write1"), 1001, 1100)
```

---

## Templates & Node Graph Patterns

### CG Multipass Beauty Rebuild Template
Standard pattern for rebuilding beauty from AOVs with full control:

```python
def build_beauty_rebuild(read_node):
    """
    Builds a CG multipass beauty rebuild tree from a Read node.
    Expects standard AOV channels: diffuse, specular, reflection,
    refraction, sss, emission, shadow.
    """
    passes = ["diffuse", "specular", "reflection",
              "refraction", "sss", "emission"]
    
    # ShuffleCopy each pass into its own RGBA stream
    nodes = {}
    for i, p in enumerate(passes):
        sh = nuke.nodes.Shuffle(name=f"Shuf_{p}")
        sh["in"].setValue(p)
        sh.setInput(0, read_node)
        sh.setXpos(read_node.xpos() + i * 120)
        sh.setYpos(read_node.ypos() + 150)
        nodes[p] = sh
    
    # Merge all passes with 'plus' operation (additive beauty rebuild)
    base = nodes["diffuse"]
    for p in passes[1:]:
        m = nuke.nodes.Merge2(operation="plus", name=f"Merge_{p}")
        m.setInput(0, base)   # B pipe
        m.setInput(1, nodes[p])  # A pipe
        m.setYpos(base.ypos() + 120)
        m.setXpos(base.xpos())
        base = m
    
    return base  # final beauty node

```

### Chroma Key / Green Screen Template
```
Read → Primatte/IBKColour → IBKGizmo → EdgeBlur → Despill → Merge(B=BG)
```
Key nodes: `IBKColour`, `IBKGizmo`, `HueCorrect` (despill), `EdgeBlur`, `FilterErode`

### Projection / Matte Painting Setup
```python
def build_projection_setup(geo_node, camera_node, texture_read):
    """Standard projection: texture → Project3D → ScanlineRender → Merge"""
    proj = nuke.nodes.Project3D()
    proj.setInput(0, texture_read)
    proj.setInput(1, camera_node)
    
    sr = nuke.nodes.ScanlineRender()
    sr.setInput(0, proj)       # material
    sr.setInput(1, geo_node)   # scene / geo
    sr.setInput(2, camera_node)
    
    return sr
```

### Node Graph Layout Conventions
- **Vertical spine (B-pipe)**: main plate/beauty flows top → bottom, left-aligned
- **A-inputs branch left**: CG elements, mattes, FX connect as A inputs to Merge nodes
- **Backdrops**: label each section (PLATE / KEYING / CG / FX / COLOR / OUTPUT)
- **Dots**: use to route connections over long distances, never hidden pipes
- **Stamps** (if plugin available): use for repeated sources (BG plate, camera, etc.)
- **Precomps**: each major section should be independently precompable

### Backdrop Creation via Python
```python
def add_backdrop(nodes, label="Section", r=0.3, g=0.2, b=0.1):
    """Wrap selected nodes in a labelled backdrop."""
    bd = nuke.nodes.BackdropNode(
        xpos=min(n.xpos() for n in nodes) - 20,
        ypos=min(n.ypos() for n in nodes) - 50,
        bdwidth=max(n.xpos() + n.screenWidth() for n in nodes) - min(n.xpos() for n in nodes) + 40,
        bdheight=max(n.ypos() + n.screenHeight() for n in nodes) - min(n.ypos() for n in nodes) + 80,
        tile_color=int("%02x%02x%02x%02x" % (int(r*255), int(g*255), int(b*255), 255), 16),
        note_font_size=24,
        label=label
    )
    return bd
```

---

## Gizmo & Group Development

### Creating a Group / Gizmo
```python
# Select nodes → wrap in group
nuke.selectAll()
group = nuke.makeGroup()
group["name"].setValue("MyGizmo")

# Enter group context
with group:
    # create internal nodes
    inp = nuke.toNode("Input1")
    out = nuke.toNode("Output1")
```

### Adding Custom Knobs to a Group
```python
g = nuke.toNode("MyGizmo")

# Add tab
tab = nuke.Tab_Knob("myTab", "My Controls")
g.addKnob(tab)

# Float knob
k = nuke.Double_Knob("strength", "Strength")
k.setValue(1.0)
k.setRange(0.0, 2.0)
g.addKnob(k)

# Checkbox
c = nuke.Boolean_Knob("enable_blur", "Enable Blur")
c.setValue(True)
g.addKnob(c)

# Divider
g.addKnob(nuke.Text_Knob("div1", ""))

# Enumeration dropdown
e = nuke.Enumeration_Knob("mode", "Mode", ["Additive", "Screen", "Multiply"])
g.addKnob(e)

# Colour swatch
col = nuke.AColor_Knob("tint_color", "Tint Color")
g.addKnob(col)
```

### Knob Changed Callback Inside Gizmo
```python
# In gizmo's knobChanged knob (Python Script Knob):
n = nuke.thisNode()
k = nuke.thisKnob()
if k.name() == "enable_blur":
    n.toNode("Blur1")["disable"].setValue(not k.value())
```

### Saving as .gizmo File
```python
# Via menu: select group → right-click → Export as Gizmo
# Via Python:
nuke.nodeCopy("/path/to/MyGizmo.nk")  # save node definition
# Place .gizmo file in ~/.nuke/ or studio plugin path
```

---

## Nuke Expressions

Nuke supports **TCL expressions** by default in knob expression fields, and **Python** via the
`python(...)` wrapper.

### TCL Expression Basics
```tcl
# Reference another knob: [value nodeName.knobName]
[value Grade1.white]

# Math
[expr [value size] * 2.5]

# Frame-dependent
[expr [frame] * 0.1]

# Conditional
[expr [value enable] ? 1.0 : 0.0]

# String formatting for file paths
[format "%s/v%03d/%s.####.exr" [getenv SHOT_PATH] [value version] [value shotname]]
```

### Python Expression via python()
```tcl
python( nuke.toNode("Read1")['file'].value().split('/')[-1] )
```

### Linking Knobs (set expression on knob)
```python
n["size"].setExpression("Blur1.size")
n["gamma"].setExpression("parent.master_gamma")  # to parent group knob
```

---

## AOV & Channel Workflow

### Accessing EXR Channels
```python
r = nuke.toNode("Read1")
print(r.channels())  # list all channels

# Shuffle specific layer to RGBA
sh = nuke.nodes.Shuffle(name="Shuf_specular")
sh["in"].setValue("specular")
sh["out"].setValue("rgba")
sh.setInput(0, r)
```

### Multi-channel Merge with Copy
```python
# Use Merge (copy) to combine layers into one EXR stream
cp = nuke.nodes.Copy()
cp["from0"].setValue("rgba.red")
cp["to0"].setValue("diffuse.red")
# etc.
```

### Standard AOV Naming Convention
| Channel | Purpose |
|---|---|
| `beauty` | Final render |
| `diffuse` / `diffuse_direct` / `diffuse_indirect` | Diffuse lighting |
| `specular` / `specular_direct` | Specular |
| `reflection` | Reflections |
| `refraction` | Refractions |
| `sss` | Subsurface scattering |
| `emission` | Self-illumination |
| `shadow` | Shadow matte |
| `depth` / `Z` | Depth / Z-depth |
| `motion_vector` / `velocity` | Motion blur |
| `N` | World normals |
| `P` | World position |
| `crypto_object` / `crypto_material` | CryptoMatte IDs |

### CryptoMatte Workflow
Use `Cryptomatte` node. Key workflow:
```
Read → Cryptomatte (pick matte in viewer) → output alpha used as matte
```

---

## Startup Scripts & menu.py

### Directory Loading Order
1. `$NUKE_PATH/init.py` — runs at startup, headless safe
2. `$NUKE_PATH/menu.py` — GUI only, adds menus/toolbar items
3. Plugin paths: `~/.nuke/`, `$NUKE_PATH`, custom via `nuke.pluginAddPath()`

### menu.py Boilerplate
```python
import nuke
import nukescripts

toolbar = nuke.toolbar("Nodes")
# Add custom menu
m = nuke.menu("Nuke").addMenu("Studio Tools")

# Add script command
m.addCommand("Auto Write Setup",
    "import autowrite; autowrite.build()",
    icon="Write.png")

# Add template loader
m.addCommand("Load CG Template",
    "nuke.nodePaste('/path/to/cg_template.nk')",
    "ctrl+shift+t")

# Add gizmo to toolbar
toolbar.addCommand("Nuke/Image/MyGizmo",
    "nuke.createNode('MyGizmo')",
    icon="MyGizmo.png")
```

### init.py Boilerplate
```python
import nuke

# Add plugin paths
nuke.pluginAddPath("/studio/nuke/gizmos")
nuke.pluginAddPath("/studio/nuke/plugins")
nuke.pluginAddPath(os.path.expanduser("~/.nuke/gizmos"))

# Register file format
# nuke.load("myPlugin")

# Set project defaults
nuke.knobDefault("Root.fps", "24")
nuke.knobDefault("Root.colorManagement", "OCIO")
nuke.knobDefault("Merge2.bbox", "B side")
nuke.knobDefault("Write.colorspace", "linear")
```

### Setting Knob Defaults
```python
nuke.knobDefault("Blur.size", "5")
nuke.knobDefault("Grade.black_clamp", "False")
nuke.knobDefault("Merge2.operation", "over")
```

---

## Custom Panels & PySide2

### Simple PythonPanel
```python
import nuke, nukescripts

class MyPanel(nukescripts.PythonPanel):
    def __init__(self):
        nukescripts.PythonPanel.__init__(self, "My Tool", "com.studio.MyTool")
        self.shot = nuke.String_Knob("shot", "Shot Name:")
        self.version = nuke.Int_Knob("version", "Version:")
        self.addKnob(self.shot)
        self.addKnob(self.version)
        
    def knobChanged(self, knob):
        if knob is self.shot:
            print(f"Shot set to: {self.shot.value()}")

def show_panel():
    p = MyPanel()
    p.showModalDialog()

# Register as permanent panel (dockable)
nukescripts.registerPanel("com.studio.MyTool",
    lambda: MyPanel())
```

### PySide2 Dialog
```python
from PySide2 import QtWidgets, QtCore
import nuke

class StudioDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent or QtWidgets.QApplication.activeWindow())
        self.setWindowTitle("Studio Tool")
        layout = QtWidgets.QVBoxLayout(self)
        self.combo = QtWidgets.QComboBox()
        self.combo.addItems(["Option A", "Option B"])
        self.btn = QtWidgets.QPushButton("Apply")
        self.btn.clicked.connect(self.apply)
        layout.addWidget(self.combo)
        layout.addWidget(self.btn)
    
    def apply(self):
        choice = self.combo.currentText()
        nuke.message(f"Applied: {choice}")

def show():
    d = StudioDialog()
    d.exec_()
```

---

## Callbacks

All `nuke.add*()` functions take: `callable, args=(), kwargs={}, nodeClass='*'`
During a callback, `nuke.thisNode()` returns the affected node; for knobChanged, `nuke.thisKnob()` returns the changed knob.

**Execution order**: knob code runs first → then `add*()` with matching nodeClass (in registration order) → then `'*'` ones.

### OnUserCreate vs onCreate
```python
# OnUserCreate: only when user creates via GUI (not on paste/load/undo)
# Runs BEFORE onCreate. Use for default values and adding user knobs.
nuke.addOnUserCreate(my_func, nodeClass='Write')

# onCreate: fires on ALL node creation (GUI, paste, load, undo)
nuke.addOnCreate(my_func, nodeClass='*')
```

### onScriptSave / onScriptLoad / onScriptClose
```python
def on_script_save():
    print(f"Saving: {nuke.root().name()}")

nuke.addOnScriptSave(on_script_save)
nuke.addOnScriptLoad(lambda: print("Script loaded"))
nuke.addOnScriptClose(lambda: print("Closing script"))
```

### knobChanged (interactive panel updates)
```python
# IMPORTANT: knobChanged only fires when the Properties panel is OPEN.
# It is NOT called when the panel is closed — use updateUI for tracking.
# Respond to 'showPanel' to initialize state when panel opens.
# Respond to 'inputChange' when input connections change.
def knob_changed():
    n = nuke.thisNode()
    k = nuke.thisKnob()
    if k.name() == 'showPanel' or k.name() == 'slider':
        n['checkmark'].setEnabled(n['slider'].value() != 0)

nuke.addKnobChanged(knob_changed, nodeClass='MyGizmo')
```

### beforeRender — Auto-create output directories
```python
# Production pattern: auto-create Write node output directories
def createWriteDir():
    import os, errno
    file = nuke.filename(nuke.thisNode())
    dir = os.path.dirname(file)
    osdir = nuke.callbacks.filenameFilter(dir)
    try:
        os.makedirs(osdir)
    except OSError as e:
        if e.errno != errno.EEXIST:
            raise

nuke.addBeforeRender(createWriteDir)
```

### filenameFilter — Cross-platform path mapping
```python
# Map paths between Windows and Linux in a mixed environment
def myFilenameFilter(filename):
    if nuke.env['LINUX']:
        filename = filename.replace('Y:', '/mnt/y')
        filename = filename.replace('X:', '/mnt/x')
    else:
        filename = filename.replace('/mnt/y', 'Y:')
        filename = filename.replace('/mnt/x', 'X:')
    return filename

nuke.addFilenameFilter(myFilenameFilter)
```

### autolabel — Custom node labels in DAG
```python
# Return string to display on node; return None to use default
def my_autolabel():
    n = nuke.thisNode()
    if n.Class() == 'Grade':
        return f"{n.name()}\nwhite: {n['white'].value():.2f}"
    return None

nuke.addAutolabel(my_autolabel)
```

### Default Colorspace Mapper (OCIO)
```python
# Remap colorspace names for custom OCIO configs
def custom_colorspace_mapper(colorspaceName, dataTypeHint):
    if colorspaceName == 'rec709' or colorspaceName == 'Gamma2_2':
        acesRec709 = 'Output - Rec.709'
        allCS = nuke.colorspaces.getColorspaceList(nuke.thisNode().knob('colorspace'))[1:]
        if acesRec709 in allCS:
            return acesRec709
    return colorspaceName

nuke.addDefaultColorspaceMapper(custom_colorspace_mapper)
```

---

## Pipeline Integration

### AutoWrite Pattern (path builder)
```python
import nuke, os

def build_write_path(node=None):
    """Auto-construct output path from script name and shot context."""
    script = nuke.root().name()
    shot = os.path.basename(script).replace(".nk", "")
    version = "v001"
    output_dir = f"/renders/{shot}/comp/{version}/"
    os.makedirs(output_dir, exist_ok=True)
    path = f"{output_dir}{shot}_comp_{version}.%04d.exr"
    
    w = node or nuke.createNode("Write")
    w["file"].setValue(path)
    w["file_type"].setValue("exr")
    w["colorspace"].setValue("linear")
    return w
```

### Read Node Batch Relink
```python
def relink_reads(old_root, new_root):
    """Replace path prefix on all Read nodes."""
    for r in nuke.allNodes("Read"):
        old_path = r["file"].value()
        if old_path.startswith(old_root):
            new_path = old_path.replace(old_root, new_root, 1)
            r["file"].setValue(new_path)
            print(f"Relinked: {new_path}")
```

### Graph Scope Variables (multi-shot)
```python
# In Root node — set project-level variables
nuke.root()["project_directory"].setValue("/project/shots/")

# Access via TCL expression in any knob:
# [python {nuke.root()['project_directory'].value()}]/[value shot_name]/
```

---

## BlinkScript Basics

BlinkScript lets you write GPU-accelerated image kernels in C++ style:

```cpp
// Example: simple exposure adjustment kernel
kernel ExposureAdjust : ImageComputationKernel<ePixelWise>
{
  Image<eRead, eAccessPoint, eEdgeClamped> src;
  Image<eWrite> dst;

  param:
    float exposure;  // controlled by Nuke knob

  void process(SampleType(src) s) {
    float gain = pow(2.0f, exposure);
    dst() = s * gain;
  }
};
```
Add a `BlinkScript` node, paste kernel, click "Recompile and Update". Knobs auto-generated from `param:` block.

---

## Performance & DAG Layout

### Bounding Box Optimization
- Use `Crop` or `OverscanCrop` to trim unnecessary bbox early in tree
- Use `CopyBBox` to transfer bbox without image processing
- Enable `(disable) bbox` on transform nodes when not needed
- Use `AutoCrop` node to detect actual content bounds

### Caching Strategy
- Use `DiskCache` nodes before heavy upstream processing
- Enable `Read all lines` on Read nodes for fast IO
- Use `Precomp` nodes to cache rendered sections to disk
- Set `nuke.memory("max_usage")` in init.py to tune RAM cache

### Node Graph Organization
```python
# Select all and auto-place
nuke.selectAll()
nuke.autoplace_all()

# Find nodes with no downstream connections (dead branches)
def find_dead_ends():
    dead = []
    for n in nuke.allNodes():
        if n.Class() in ("Read", "Constant", "CheckerBoard"):
            continue
        deps = n.dependent()
        if not deps:
            dead.append(n.name())
    return dead
```

### Key Keyboard Shortcuts
| Shortcut | Action |
|---|---|
| `Tab` | Create node (type name) |
| `S` | Settings / knobs panel |
| `P` | Properties panel |
| `D` | Disable / enable selected node |
| `X` | Execute (render selected Write) |
| `F` | Frame all nodes in DAG |
| `H` | Frame selected in Viewer |
| `W` | Wipe/A-B compare in Viewer |
| `Ctrl+G` | Group selected nodes |
| `Ctrl+Enter` | Apply and close properties |
| `Alt+drag` | Duplicate node |
| `Shift+click` | Add to selection |

---

## Common Patterns & Snippets

### Color Tag Nodes (studio convention)
```python
# Tile colour constants (hex RGBA as int)
PLATE_COLOR    = 0x7171C6FF  # blue-purple → plate/read
CG_COLOR       = 0x4CAF50FF  # green → CG elements
MATTE_COLOR    = 0xFF9800FF  # orange → matte/roto
OUTPUT_COLOR   = 0xF44336FF  # red → write nodes
FX_COLOR       = 0x9C27B0FF  # purple → FX

def color_tag(node, color_hex):
    node["tile_color"].setValue(color_hex)
```

### Safe nuke.executeInMainThread for background scripts
```python
import nuke

def safe_ui_update(func, *args):
    """Run func in main thread — required for UI changes from bg threads."""
    nuke.executeInMainThread(func, args=args)
```

### Undo Block
```python
with nuke.Undo("My Operation"):
    n = nuke.nodes.Grade()
    n["white"].setValue(1.5)
# All actions inside the block are undone together with Ctrl+Z
```

---

## Reference Files

For deep dives, read these additional references on demand:
- `references/python-api-cheatsheet.md` — full knob type list, nuke module functions
- `references/node-graph-templates.md` — production-ready .nk template patterns
- `references/pipeline-patterns.md` — studio pipeline patterns, GSV, render farm integration

**Official docs**: https://learn.foundry.com/nuke/developers/latest/pythondevguide/



---
# Reference: node-graph-templates

# Nuke Node Graph Templates — Production Patterns

## Standard Script Structure (Spine Model)

```
[READ SECTION]
    Read (plate)
    Read (CG_beauty.exr)
    Read (FX_elements)
    
        ↓
[PREP / COLOUR SPACE]
    OCIOColorSpace (to linear)
    
        ↓
[KEYING / MATTES]
    IBKColour → IBKGizmo → EdgeBlur → Despill
    RotoPaint (garbage matte)
    
        ↓          ← A-input: CG elements
[MAIN MERGE SPINE]
    Merge (over) ← A: CG_beauty
    Merge (over) ← A: FX_fire
    Merge (over) ← A: FX_sparks
    LightWrap
    
        ↓
[COLOUR / GRADE]
    Grade
    ColorCorrect
    Saturation
    Vignette (Radial + Merge multiply)
    
        ↓
[OUTPUT]
    OCIOColorSpace (to output)
    Write (EXR / review)
```

---

## CG Integration Template — Full Setup

```nk
# Pseudo-Nuke script structure (.nk notation)
Read {
  file /path/plate.%04d.exr
  name Read_plate
}
Read {
  file /path/cg_beauty.%04d.exr
  name Read_CG
  channels all
}
Shuffle {
  in rgba
  name Shuf_CG_RGB
  # Isolate beauty for merge
}
Grade {
  # Match CG to plate exposure/color
  name Grade_CG_match
}
LightWrap {
  # Wrap plate highlights onto CG edges
  name LW_CG
}
Merge2 {
  operation over
  # A=CG+lightwrap, B=plate
  name Merge_CG
}
```

---

## Multipass AOV Rebuild — Full Template

Beauty = Diffuse_Direct + Diffuse_Indirect + Specular_Direct + Specular_Indirect  
       + Reflection + Refraction + SSS + Emission + Incandescence

```python
# Production pattern for AOV rebuild with full control

AOV_PASSES = [
    ("diffuse_direct",   "Diffuse Direct"),
    ("diffuse_indirect", "Diffuse Indirect"),
    ("specular_direct",  "Specular Direct"),
    ("specular_indirect","Specular Indirect"),
    ("reflection",       "Reflection"),
    ("refraction",       "Refraction"),
    ("sss",              "SSS"),
    ("emission",         "Emission"),
]

def build_multipass_rebuild(read_node, start_x=0, start_y=0):
    import nuke
    col_spacing = 150
    row_height = 120
    
    shuf_nodes = {}
    grade_nodes = {}
    
    for i, (layer, label) in enumerate(AOV_PASSES):
        x = start_x + i * col_spacing
        y = start_y + 200
        
        # Shuffle pass to RGBA
        sh = nuke.nodes.Shuffle(name=f"Shuf_{layer}")
        sh["in"].setValue(layer)
        sh["label"].setValue(label)
        sh.setInput(0, read_node)
        sh.setXpos(x); sh.setYpos(y)
        shuf_nodes[layer] = sh
        
        # Grade for per-pass adjustments
        gr = nuke.nodes.Grade(name=f"Grade_{layer}")
        gr.setInput(0, sh)
        gr.setXpos(x); gr.setYpos(y + 80)
        grade_nodes[layer] = gr
    
    # Merge chain (additive plus)
    passes = list(AOV_PASSES)
    base = grade_nodes[passes[0][0]]
    
    for layer, label in passes[1:]:
        m = nuke.nodes.Merge2(name=f"Merge_{layer}")
        m["operation"].setValue("plus")
        m["label"].setValue(f"+ {label}")
        m.setInput(0, base)
        m.setInput(1, grade_nodes[layer])
        m.setXpos(base.xpos())
        m.setYpos(base.ypos() + row_height)
        base = m
    
    return base, shuf_nodes, grade_nodes
```

---

## Chroma Key Template

```
Read (green screen plate)
    └→ IBKColour (sample screen colour)
    └→ IBKGizmo (A=IBKColour, B=plate)
           └→ FilterErode (shrink matte)
           └→ Blur (soften edges)
           └→ Keymix (combine core + edge matte)
               └→ HueCorrect (despill green)
               └→ EdgeBlur (motion blur on edges)
                   └→ Merge (over BG plate)
```

### Despill Setup
```python
# Quick despill via HueCorrect or Grade
def add_despill(plate_node):
    hc = nuke.nodes.HueCorrect(name="Despill")
    hc.setInput(0, plate_node)
    # Suppress green hue range — pull sat and lum curves down on green
    # User should paint curves manually for shot-specific despill
    return hc
```

---

## Projection / Matte Painting Template

```
Camera (match-moved or animated)
GeoNode (projection geometry / card / sphere)
Read (matte painting artwork)
    └→ Project3D (A=texture, B=camera)
           └→ ScanlineRender (input0=project, input1=geo, input2=camera)
                  └→ Merge (over plate)
```

### Card Projection Setup
```python
def build_card_projection(painting_read, camera_node, position=(0,0,-500)):
    card = nuke.nodes.Card2(name="ProjectionCard")
    card["translate"].setValue(list(position))
    
    proj = nuke.nodes.Project3D(name="Proj_matte")
    proj.setInput(0, painting_read)
    proj.setInput(1, camera_node)
    
    sr = nuke.nodes.ScanlineRender(name="SR_matte")
    sr.setInput(0, proj)
    sr.setInput(1, card)
    sr.setInput(2, camera_node)
    
    return sr
```

---

## LightWrap Setup

```python
def build_lightwrap(bg_plate, fg_element, wrap_amount=0.5):
    """Standard LightWrap: wrap BG highlights onto FG edges."""
    lw = nuke.nodes.LightWrap(name="LW")
    lw.setInput(0, bg_plate)   # input 0 = background
    lw.setInput(1, fg_element) # input 1 = foreground with alpha
    lw["intensity"].setValue(wrap_amount)
    return lw
```

---

## Output / Write Node Templates

### EXR Full Float Write
```python
def create_exr_write(input_node, path, frame_range=(1001,1100)):
    w = nuke.nodes.Write(name="Write_EXR")
    w.setInput(0, input_node)
    w["file"].setValue(path)
    w["file_type"].setValue("exr")
    w["datatype"].setValue("32 bit float")
    w["compression"].setValue("Zip (1 scanline)")
    w["channels"].setValue("all")
    w["colorspace"].setValue("linear")
    w["first"].setValue(frame_range[0])
    w["last"].setValue(frame_range[1])
    return w
```

### Review / Proxy Write
```python
def create_review_write(input_node, path):
    w = nuke.nodes.Write(name="Write_Review")
    w.setInput(0, input_node)
    w["file"].setValue(path.replace(".exr", ".mov"))
    w["file_type"].setValue("mov")
    w["codec"].setValue("Photo - JPEG")
    w["colorspace"].setValue("sRGB")
    return w
```

---

## Vignette Template
```python
def build_vignette(input_node):
    rad = nuke.nodes.Radial(name="Vignette_Mask")
    rad["area"].setValue([0.3, 0.3, 0.7, 0.7])
    rad["softness"].setValue(0.7)
    
    inv = nuke.nodes.Invert(name="Vignette_Inv")
    inv.setInput(0, rad)
    
    grade = nuke.nodes.Grade(name="Vignette_Grade")
    grade["multiply"].setValue(0.5)
    grade["mask"].setInput(0, inv)
    grade.setInput(0, input_node)
    
    return grade
```

---

## Grain Re-introduction Template
```
Plate_Clean
    └→ Grain (match to plate noise profile)
           └→ Merge (merge mode: grain + comp)
```

### Grain match tip:
Use `CurveTool` (Analysis > Auto-Crop + Grain Analysis) on a held frame to extract grain profile,
then feed values into `Grain` node's per-channel size and irregularity controls.



---
# Reference: python-api-cheatsheet

# Nuke Python API Cheatsheet

## All Knob Types

| Knob Class | Usage |
|---|---|
| `nuke.Double_Knob` | Float / double value |
| `nuke.Int_Knob` | Integer value |
| `nuke.Boolean_Knob` | Checkbox |
| `nuke.String_Knob` | Text input |
| `nuke.Enumeration_Knob` | Dropdown list |
| `nuke.AColor_Knob` | RGBA colour picker |
| `nuke.Color_Knob` | RGB colour picker |
| `nuke.XY_Knob` | 2D position |
| `nuke.XYZ_Knob` | 3D position |
| `nuke.WH_Knob` | Width/height pair |
| `nuke.BBox_Knob` | Bounding box (x,y,w,h) |
| `nuke.Channel_Knob` | Channel selector |
| `nuke.ChannelSet_Knob` | Multi-channel selector |
| `nuke.Layer_Knob` | Layer selector |
| `nuke.Tab_Knob` | Creates new tab in properties |
| `nuke.Text_Knob` | Label / divider text |
| `nuke.Script_Knob` | Button that runs Python |
| `nuke.PyScript_Knob` | Python script knob |
| `nuke.File_Knob` | File path picker |
| `nuke.Multiline_Eval_String_Knob` | Multi-line text/expression |
| `nuke.Array_Knob` | Array of values |
| `nuke.Transform2d_Knob` | 2D transform matrix |
| `nuke.GeoSelect_Knob` | 3D geometry selection |
| `nuke.LookupCurves_Knob` | Curve editor (like HueCorrect) |
| `nuke.Ramp_Knob` | Colour ramp |

## nuke Module — Most-Used Functions

```python
# Node access
nuke.allNodes(filter=None, group=nuke.root(), recurseGroups=False)
nuke.selectedNodes(filter=None)
nuke.selectedNode()
nuke.toNode(name)
nuke.createNode(node_type, knobs="", inpanel=True)

# Script operations
nuke.scriptNew()
nuke.scriptOpen(path)
nuke.scriptSave(path=None)
nuke.scriptSaveAs(path)
nuke.scriptClose()
nuke.scriptClear()

# Execution
nuke.execute(node_or_name, start, end, incr=1, views=None)
nuke.render(node, start, end, incr=1, views=None)

# Project info
nuke.root()                        # root node
nuke.frame()                       # current frame
nuke.frame(n)                      # set current frame
nuke.firstFrame()
nuke.lastFrame()
nuke.numvalue("root.fps")

# UI
nuke.message(msg)                  # popup message
nuke.alert(msg)                    # alert dialog
nuke.ask(msg)                      # yes/no → bool
nuke.getInput(prompt, default)     # text input → str
nuke.getFilename(title, filter)    # file picker → str

# Undo
nuke.undo()
nuke.redo()
with nuke.Undo("label"): ...

# Selection
nuke.selectAll()
nuke.invertSelection()
n.setSelected(True/False)

# Clipboard
nuke.nodeCopy(path_or_"%clipboard%")
nuke.nodePaste(path_or_"%clipboard%")

# Plugin paths
nuke.pluginAddPath(path)
nuke.pluginPath()                  # list of plugin dirs

# Knob defaults
nuke.knobDefault("NodeType.knob", "value")

# Environment
nuke.env["gui"]                    # True if in GUI mode
nuke.env["NukeVersionString"]      # e.g. "14.0v1"
nuke.EXE_PATH                      # path to Nuke executable
```

## Node Dependencies

```python
# Upstream (inputs)
node.inputs()            # count of inputs
node.input(i)            # input node at index i
node.dependencies()      # all upstream nodes

# Downstream (outputs)
node.dependent()         # all nodes using this node's output
node.dependent(nuke.INPUTS)  # filter type

# Disconnect
node.setInput(i, None)
```

## Working with Groups

```python
# Enter group context
with nuke.toNode("Group1"):
    n = nuke.allNodes()     # nodes inside group
    nuke.nodes.Blur()       # creates inside group

# Access group's internal nodes
g = nuke.toNode("Group1")
g.nodes()                   # list internal nodes

# Get/create input-output nodes
inp = nuke.toNode("Group1.Input1")
out = nuke.toNode("Group1.Output1")
```

## Animation / Keyframes

```python
k = node["size"]

k.isAnimated()
k.setAnimated()
k.clearAnimated()

k.setValueAt(value, frame)
k.getValueAt(frame)

k.numKeys()
k.getKeyIndex(frame, tolerance=0.5)
k.removeKey(index)

# Get animation curve
curve = k.animation(0)  # index 0 = first component (R or X)
curve.keys()            # list of CurveKey objects
for key in curve.keys():
    print(key.x, key.y)  # frame, value
```

## Format / Resolution

```python
# Get format from root
fmt = nuke.root().format()
fmt.width(), fmt.height()
fmt.pixelAspect()
fmt.name()

# Create custom format
nuke.addFormat("2048 1556 2048 1556 0 0 2048 1556 1 2K_Full")

# Set format on node
node["format"].setValue("HD_1080")
node["format"].setValue(nuke.formats()["2K_Full"])
```

## Environment Variables & Tokens

Common TCL tokens used in expressions and file paths:
```tcl
[getenv SHOT]           # environment variable
[file rootname [value root.name]]   # script name without extension
[frame]                 # current frame number
[views]                 # list of views (stereo)
[view]                  # current view name
[exists nodeName]       # 1 if node exists, 0 if not
```

## Callbacks Reference

```python
nuke.addOnScriptLoad(func, args=(), kwargs={}, nodeClass="*")
nuke.addOnScriptSave(func, ...)
nuke.addOnScriptClose(func, ...)
nuke.addOnCreate(func, ...)          # fires when node created
nuke.addOnUserCreate(func, ...)      # fires when user creates node (not scripted)
nuke.addOnDestroy(func, ...)         # fires when node deleted
nuke.addKnobChanged(func, ...)       # fires when knob value changes
nuke.addUpdateUI(func, ...)          # fires on UI update / frame change
nuke.addBeforeRender(func, ...)      # fires before each render
nuke.addAfterRender(func, ...)       # fires after each render
nuke.addBeforeFrameRender(func, ...) # fires before each frame
nuke.addAfterFrameRender(func, ...)  # fires after each frame

# Remove callbacks
nuke.removeOnScriptLoad(func)
# etc. — each add* has a matching remove*
```

---
# Reference: compositing-best-practices

# VFX Compositing Best Practices in Nuke

## The B-Pipe Spine Model
- Maintain a clean, vertical **B-pipe** (main branch) flowing top → bottom
- All elements (CG, FX, mattes) merge into the B-pipe via A-inputs on Merge nodes
- If you disable any Merge node, the B-pipe should still flow unbroken
- Use **Dot** nodes to route connections cleanly; avoid hidden pipes

## Unpremultiply Before Grading
**CRITICAL**: Always unpremultiply CG passes before color correcting, then premultiply again before merging. Failure causes dark fringe artifacts.
```python
# Correct pattern:
# Read → Unpremult → Grade/CC → Premult → Merge(over)
unpre = nuke.nodes.Unpremult(inputs=[read_cg])
grade = nuke.nodes.Grade(inputs=[unpre])
pre = nuke.nodes.Premult(inputs=[grade])
merge = nuke.nodes.Merge2(operation='over', inputs=[bg_plate, pre])
```

## Bounding Box Optimization
- Use `Crop` or `Reformat` nodes early to trim unnecessary BBox
- Large BBoxes waste memory and slow rendering
- Set `Merge2.bbox` to "B side" by default: `nuke.knobDefault("Merge2.bbox", "B side")`
- Use `CopyBBox` to transfer BBox without image processing

## Remove Unused Channels Early
```python
# After shuffling out the AOV you need, remove all other channels
rem = nuke.nodes.Remove(operation='keep', channels='rgba', inputs=[shuffle_node])
```
This keeps the script lightweight and fast downstream.

## AOV Handling Methods

### Additive (Breakout) Method
Shuffle out individual passes → combine with Merge (Plus) to reconstruct beauty.
Best for: CG-heavy shots needing surgical control over individual lighting.

### Subtractive (GradeAOV) Method
Start with beauty → subtract the AOV → grade → add back.
Best for: tweaking specific lights without touching other passes.
**Warning**: Can produce negative values if not handled carefully.

## Grain Workflow
- **Never** add grain to every element separately
- Create a single grain setup at the end of your script
- Use `CurveTool` (AutoCrop + Grain Analysis) on a held plate frame to extract grain profile
- Feed values into `Grain` node's per-channel size/irregularity
- Apply grain once to the final composite using a combined alpha matte

## Concatenation
Stack transform operations (Transform, CornerPin, Reformat) consecutively so Nuke can **concatenate** them into a single resampling. This preserves image quality and improves performance. Breaking the chain with a non-transform node forces an intermediate render.

## Precomping Heavy Sections
```python
# Use Write nodes with 'read file' enabled, or Precomp nodes
# to cache rendered intermediate results to disk
w = nuke.nodes.Write(name='Precomp_CG')
w['file'].setValue('/cache/cg_precomp.%04d.exr')
w['reading'].setValue(True)  # enable 'read file' checkbox
```

---
# Reference: metadata-channels-threading

# Metadata, Channels, Threading & Frame Ranges

> [!NOTE]
> For a comprehensive, production-grade guide on reading, parsing, modifying metadata, handling pipeline callbacks, and setting up custom menu icons (like VL/Viewer Lock), refer to the dedicated [nuke_pipeline_metadata.md](file:///{project_root_encoded}/skills/nuke_pipeline_metadata.md) skill file.

## Accessing Metadata
```python
node = nuke.toNode('Read1')

# Get all metadata keys
metadata = node.metadata()
for key in sorted(metadata.keys()):
    print(f"{key}: {metadata[key]}")

# Get specific metadata value
fps = node.metadata('input/frame_rate')
colorspace = node.metadata('exr/chroma')
width = node.metadata('input/width')
```

## Channels & Layers — Official API
```python
# All channels in current script
nuke.channels()
# Result: ['rgba.red', 'rgba.green', 'rgba.blue', 'rgba.alpha', 'depth.Z', ...]

# All layer names
nuke.layers()
# Result: ['rgb', 'rgba', 'alpha', 'depth', 'motion', ...]

# Channels on a specific node
node = nuke.selectedNode()
node.channels()
# Result: ['rgba.red', 'rgba.green', 'rgba.blue', 'rgba.alpha']

# Create a custom layer
nuke.Layer('customLayer', ['customLayer.red', 'customLayer.green', 'customLayer.blue'])

# Rename a custom layer (WARNING: never rename default layers)
nuke.Layer('customLayer').setName('myLayer')

# Extract unique layer names from channels
channels = node.channels()
layers = sorted(set(c.split('.')[0] for c in channels))
```

## Image Data Sampling
```python
# Sample a pixel value at a specific position
node = nuke.toNode('Read1')
r_val = node.sample('rgba.red', 100, 200)     # x=100, y=200
g_val = node.sample('rgba.green', 100, 200)

# Sample at a specific frame
r_val = node.sample('rgba.red', 100, 200, frame=1050)
```

## Frame Ranges — Official API
```python
# Single frame range
frange = nuke.FrameRange('1-100x2')   # 1, 3, 5, 7 ... 99
frange.first()          # 1
frange.last()           # 100
frange.increment()      # 2
frange.frames()         # count of frames
frange.isInRange(50)    # True/False
frange.minFrame()       # smallest frame
frange.maxFrame()       # largest frame

# Iterate frames
for f in frange:
    print(f)

# Multiple frame ranges
franges = nuke.FrameRanges('1-100 200-300x2')
franges = nuke.FrameRanges([1, 2, 3, 6, 7, 8])
franges = nuke.FrameRanges([nuke.FrameRange(1, 100, 5), nuke.FrameRange(200, 250, 3)])

franges.size()          # number of ranges stored
franges.minFrame()      # smallest frame across all ranges
franges.maxFrame()      # largest frame across all ranges
franges.toFrameList()   # list all frames
franges.compact()       # optimize/deduplicate
```

## Viewer Control
```python
# Active viewer navigation
v = nuke.activeViewer()
v.frameControl(-6)   # go to first frame
v.frameControl(-5)   # play backward
v.frameControl(-1)   # step back one frame
v.frameControl(0)    # stop playback
v.frameControl(+1)   # step forward one frame
v.frameControl(+5)   # play forward
v.frameControl(+6)   # go to last frame
```

## Threading Safety
```python
# RULE: All UI and node graph modifications MUST run in the main thread.
# From background threads, use executeInMainThread:
import nuke

def update_node_on_main():
    n = nuke.toNode('Grade1')
    n['white'].setValue(1.5)

# Call from background thread:
nuke.executeInMainThread(update_node_on_main)

# With arguments:
nuke.executeInMainThread(nuke.message, args=('Done!',))
```

---
# Reference: startup-evaluation-order

# Startup Script Evaluation Order

Nuke evaluates startup scripts in this order:

1. **init.py** files — searched in ALL plugin paths, in order. Runs in both GUI and terminal mode.
2. **menu.py** files — searched in ALL plugin paths, in order. Runs ONLY in GUI mode.

**Plugin path search order** (each is checked for init.py, then menu.py):
1. Nuke installation plugin directory
2. `$NUKE_PATH` directories (colon-separated)
3. `~/.nuke/` (user home directory)

### What goes where:

| File | Use for |
|------|---------|
| **init.py** | `nuke.pluginAddPath()`, `nuke.knobDefault()`, `nuke.addFilenameFilter()`, format registration, callbacks that must work in terminal/render mode |
| **menu.py** | `nuke.menu()`, `toolbar.addCommand()`, PySide2 panels, GUI-only callbacks, hotkey assignments |

### IMPORTANT: knobDefault in init.py
```python
# knobDefault MUST be in init.py, NOT menu.py
# Otherwise defaults won't apply in command-line / render mode
nuke.knobDefault('Blur.size', '5')
nuke.knobDefault('Root.fps', '24')
nuke.knobDefault('Root.colorManagement', 'OCIO')
nuke.knobDefault('Read.exr.compression', '2')
nuke.knobDefault('Read.exr.disable_mmap', 'True')
```

### Node Creation: createNode vs nuke.nodes
```python
# nuke.createNode() — for interactive / GUI use
# - Auto-connects to selected node
# - Opens properties panel
# - Applies knobDefault values
blur = nuke.createNode('Blur')
nuke.createNode('Blur', inpanel=False)  # don't open panel

# nuke.nodes.X() — for scripting / batch / headless
# - Does NOT auto-connect to selection
# - Does NOT open properties panel
# - Does NOT apply knobDefault values
blur = nuke.nodes.Blur(size=10, name='myBlur')
blur.setInput(0, nuke.selectedNode())  # manual connection
```

## Rendering from Python
```python
# Single Write node
nuke.execute('Write1', 1001, 1100)           # start, end
nuke.execute('Write1', 1001, 1100, 2)        # every 2nd frame
nuke.render(nuke.toNode('Write1'), 1001, 1100)  # equivalent

# Multiple Write nodes
nuke.executeMultiple(
    (nuke.toNode('Write1'), nuke.toNode('Write2')),
    ([1001, 1100, 1],)
)
```

## Progress Bars
```python
task = nuke.ProgressTask('Processing...')
for i in range(100):
    if task.isCancelled():
        break
    task.setProgress(i)
    task.setMessage(f'Frame {i}')
    # do work...
del task  # removes progress bar
```

## Useful Dialogs
```python
# Message popup
nuke.message('Operation complete!')

# Yes/No dialog → returns bool
if nuke.ask('Apply to all nodes?'):
    pass

# Text input → returns string or None
name = nuke.getInput('Enter shot name:', 'SH010')

# File picker → returns path or None
path = nuke.getFilename('Select EXR', '*.exr')

# Simple panel with multiple inputs
p = nuke.Panel('Setup')
p.addSingleLineInput('Shot', 'SH010')
p.addEnumerationPulldown('Format', '2K 4K HD')
p.addBooleanCheckBox('Proxy Mode', False)
if p.show():
    shot = p.value('Shot')
    fmt = p.value('Format')
```
