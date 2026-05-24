# Skill: BlinkScript, Knob Creation & Gizmo Setup

Triggers:
* blinkscript
* blink script
* compile blink
* recompile blink
* rebuild blink
* create knob
* add knob
* Custom knobs
* Tab_Knob
* Double_Knob
* group to gizmo
* create gizmo
* anamorphic defocus

Behavior:
Guidelines and code templates for creating correct, compiler-valid BlinkScript nodes, handling spatial 2D ranged coordinate convolution (eAccessRanged2D), programmatically recompiling nodes, creating custom knobs, and exporting groups as gizmos.

## 1. BlinkScript 2D Convolution Kernel Template
When performing spatial coordinate lookups (like blurs, defocuses, or convolutions), you MUST use `eAccessRanged2D` (not `eAccessPoint`). You must define the range in the `init()` method and use relative offsets in the `process()` loop.

```cpp
kernel RangedConvolution : ImageComputationKernel<ePixelWise>
{
  // 1. Specify eAccessRanged2D for neighboring pixel lookups
  Image<eRead, eAccessRanged2D, eEdgeClamped> src;
  Image<eWrite> dst;

  param:
    float blurRadius;

  void define() {
    defineParam(blurRadius, "Blur Radius", 5.0f);
  }

  void init() {
    // 2. Set range dynamically in init() based on parameter ceil/abs values
    float absRadius = blurRadius < 0.0f ? -blurRadius : blurRadius;
    int r = (int)ceil(absRadius);
    src.setRange(-r, -r, r, r);
  }

  void process() {
    float4 sum = float4(0.0f, 0.0f, 0.0f, 0.0f);
    float totalWeight = 0.0f;

    float absRadius = blurRadius < 0.0f ? -blurRadius : blurRadius;
    int r = (int)ceil(absRadius);

    for (int j = -r; j <= r; ++j) {
      for (int i = -r; i <= r; ++i) {
        // Compute weight (e.g. Gaussian or box)
        float dist = (float)(i * i + j * j);
        float weight = exp(-dist / (2.0f * (absRadius + 0.001f) * (absRadius + 0.001f)));

        // 3. Access image pixels relative to current position
        sum += src(i, j) * weight;
        totalWeight += weight;
      }
    }

    dst() = sum / (totalWeight + 0.0001f);
  }
};
```

## 2. Programmatically Creating & Recompiling BlinkScript
When creating a BlinkScript node programmatically in Python, Nuke's compiler will not generate the UI knobs unless a recompile is forced. You must call `.execute()` on the `rebuild` knob.

```python
import nuke

with nuke.Undo("Create Blink Node"):
    node = nuke.createNode("BlinkScript", inpanel=False)
    node.setName("MyBlinkNode")
    node["kernelSource"].setValue(kernel_code)
    # CRITICAL: Recompile the node to bake knobs in the UI
    node["rebuild"].execute()
```

## 3. Creating Custom Knobs and Tabs on Nodes/Gizmos
To create custom controls (e.g. in a group or gizmo):

```python
import nuke

node = nuke.toNode("Group1") # or Group

# 1. Create a custom Tab
tab = nuke.Tab_Knob("custom_controls", "Controls")
node.addKnob(tab)

# 2. Add Double Knob (Float slider)
blur_size = nuke.Double_Knob("blur_size", "Blur Size")
blur_size.setRange(0.0, 100.0)
blur_size.setDefault([5.0])
node.addKnob(blur_size)

# 3. Add Int Knob
iterations = nuke.Int_Knob("iterations", "Iterations")
iterations.setRange(1, 10)
iterations.setDefault([3])
node.addKnob(iterations)

# 4. Add Link Knob (to link to internal node knob)
link = nuke.Link_Knob("linked_blur", "Linked Size")
link.setLink("Blur1.size")
node.addKnob(link)
```

## 4. Exporting Group as Gizmo
A gizmo is essentially a group exported to a `.gizmo` file.

```python
# To export selected group node:
node = nuke.selectedNode()
if node.Class() == "Group":
    # Copy node definition
    nuke.nodeCopy("/path/to/MyGizmo.gizmo")
```
