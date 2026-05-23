# Nuke TCL Reference Manual

This manual provides an offline reference for using TCL (Tool Command Language) expressions inside Nuke. In Nuke, TCL is used for lightweight, real-time evaluations inside string/text knobs, file paths, and expressions.

---

## 1. Syntax Basics

In Nuke string knobs, any text wrapped in square brackets **`[...]`** is evaluated as a TCL command.

### Standard Commands
- **`[value knob_name]`**: Returns the value of a knob on the current node.
- **`[metadata key]`**: Retrieves a metadata key from the node stream.
- **`[frame]`**: Returns the current frame number as an integer.
- **`[getenv VAR_NAME]`**: Returns the value of an environment variable.

---

## 2. Dynamic Path Building (Read/Write Nodes)

Using TCL inside the `file` knob of Read or Write nodes is standard practice to automate shot directory paths.

### Standard Write Path Pattern
```tcl
[getenv PROJECT_DIR]/renders/[value root.name]/v[value root.version]/[value root.name]_v[value root.version].%04d.exr
```
*Evaluates to:* `/mnt/projects/SH010/renders/SH010_v01/SH010_v01.1001.exr`

### String Padding & Formatting
Use the **`format`** command to control digit padding:
- **`[format "%04d" [frame]]`**: Formats the current frame padded to 4 digits (e.g. `1001`).
- **`[format "%s/v%03d/%s.%04d.exr" [getenv SHOT_PATH] [value version] [value shotname] [frame]]`**

---

## 3. Node Context & Hierarchies

TCL evaluates expressions relative to the node on which the expression is set.

### Relative References
- **`[value this.knob]`**: Resolves a knob on the current node.
- **`[value parent.knob]`**: Resolves a knob on the parent group node (if inside a group/gizmo).
- **`[value input.knob]`**: Resolves a knob on the node connected to input 0.
- **`[value input1.knob]`**: Resolves input 1 (e.g., in a Merge node).
- **`[value topnode.knob]`**: Resolves the top-most node upstream (closest to the Read node).

### Named References
- **`[value Grade1.white]`**: Evaluates the `white` knob of a node named `Grade1`.

---

## 4. Metadata Expressions

To overlay metadata on screen using a Text node, use TCL metadata calls:

```tcl
Timecode: [metadata input/timecode]
Focal Length: [metadata exr/nuke/camera/focal] mm
Render software: [metadata exr/software]
```

### Conditional Fallbacks
If a key might not exist, use TCL `info exists` to avoid errors:
```tcl
[if {[exists input/timecode]} {return [metadata input/timecode]} {return "No Timecode"}]
```

---

## 5. Python Integration Inside TCL

You can run Python code within a TCL block using the **`python`** command:

```tcl
[python {nuke.toNode("Grade1")["white"].value() * 2}]
```

### Example: Dynamic Node Count
```tcl
Total Nodes: [python {len(nuke.allNodes())}]
```

### Script Directory Resolution
Retrieves the directory of the currently open `.nk` file:
```tcl
[python {os.path.dirname(nuke.root().name())}]
```
*(Requires `import os` inside Nuke's Python session, which is loaded by default).*
