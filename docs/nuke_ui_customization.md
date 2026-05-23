# Nuke UI Customization & PySide2 Reference Manual

This manual provides an offline reference for modifying Nuke's user interface, creating custom buttons, configuring hotkeys, and building custom dialogs with PySide2.

---

## 1. Custom Toolbars & Menus (`menu.py`)

Menus are registered during GUI startup. They are defined in the `menu.py` file.

### Adding Menu Commands
```python
import nuke

# Retrieve primary menus
menubar = nuke.menu("Nuke")
toolbar = nuke.menu("Nodes")

# Create a sub-menu
custom_menu = menubar.addMenu("Studio Tools")

# Add a Python command
custom_menu.addCommand(
    "Set Frame Range to Selection",
    "import studio_utils; studio_utils.set_range_from_selected()",
    "ctrl+alt+f",
    icon="FrameRange.png"
)
```

### Context Menus (Right-Click in Node Graph)
```python
node_menu = nuke.menu("Node Graph")
node_menu.addCommand("My Tool/Color Tag Selection", "import colortag; colortag.tag()")
```

---

## 2. Dynamic Property Panels (`knobChanged`)

Use the `knobChanged` callback to change property panel properties dynamically when user inputs change (e.g. showing/hiding knobs based on a checkbox).

```python
import nuke

def handle_knob_changed():
    node = nuke.thisNode()
    knob = nuke.thisKnob()
    
    # Check if the user toggled the "use_custom" checkbox
    if knob.name() == "use_custom":
        is_custom = knob.value()
        # Toggle visibility of other knobs
        node["custom_value"].setVisible(is_custom)
        node["custom_label"].setEnabled(is_custom)

# Register the callback to run on a specific node class
nuke.addKnobChanged(handle_knob_changed, nodeClass="NoOp")
```

---

## 3. PythonPanel (Standard Dialogs)

`nuke.PythonPanel` is a convenient way to create simple, modal input forms without importing external GUI packages like PySide2.

```python
import nuke

class ProjectSetupPanel(nuke.PythonPanel):
    def __init__(self):
        super(ProjectSetupPanel, self).__init__("Project Setup")
        
        # Add Knobs
        self.shot_name = nuke.String_Knob("shot", "Shot Name", "SH010")
        self.fps = nuke.Double_Knob("fps", "Target FPS", 24.0)
        self.is_aces = nuke.Boolean_Knob("aces", "OCIO ACES Setup", True)
        
        self.addKnob(self.shot_name)
        self.addKnob(self.fps)
        self.addKnob(self.is_aces)
        
    def knobChanged(self, knob):
        # Interactive panel validation
        if knob == self.shot_name:
            self.shot_name.setValue(knob.value().upper())

# Show panel modal
panel = ProjectSetupPanel()
if panel.showModalDialog():
    shot = panel.shot_name.value()
    fps = panel.fps.value()
    print(f"Project Setup for {shot} completed.")
```

---

## 4. Advanced UI via PySide2

For complex widgets, panels, and custom stylesheet interfaces, use PySide2.

### Parenting PySide2 Windows to Nuke Main Window
To prevent dialogs from getting lost behind the Nuke application window, always parent PySide2 windows to the Nuke main window:

```python
from PySide2.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton, QApplication
from PySide2.QtCore import Qt

def get_nuke_main_window():
    """Returns Nuke's main window as a QWidget parent."""
    for widget in QApplication.topLevelWidgets():
        if widget.metaObject().className() == "Foundry::UI::MainWindow":
            return widget
    return None

class StudioDialog(QDialog):
    def __init__(self, parent=None):
        # Pass Nuke main window as parent
        super(StudioDialog, self).__init__(parent or get_nuke_main_window())
        self.setWindowTitle("Studio Tool")
        self.resize(300, 150)
        
        # Layout
        layout = QVBoxLayout(self)
        self.label = QLabel("Welcome to the pipeline!", self)
        self.btn = QPushButton("Submit", self)
        
        layout.addWidget(self.label)
        layout.addWidget(self.btn)
        
        self.btn.clicked.connect(self.accept)

# Launch dialog non-blocking
def launch_tool():
    dialog = StudioDialog()
    dialog.show() # show() makes it non-blocking; exec_() makes it modal
```
