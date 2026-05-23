---
name: cg-nuke-template
description: >
  Expert knowledge for building and working with CG Compositing Templates in Nuke.
  Use this skill for ANY of the following: beauty rebuilds from AOVs, Material AOV
  compositing, Light Group compositing, the LightGroup/AOV Paradox (Division Difference
  Method), template layout design (side-by-side, top-to-bottom, interactive), renderer-specific
  AOV structures (Arnold, Redshift, Octane, Blender/Cycles), PBR pass theory, multipass
  grading strategies, and Python automation for building CG templates. Trigger whenever the
  user mentions beauty rebuild, AOVs, light groups, CG comp template, diffuse/specular/sss
  passes, multipass compositing, LightGroup paradox, Division Difference Map, or
  asks how to set up a CG template for any renderer in Nuke.
---

# CG Compositing Template — Nuke Skill

Triggers:
* beauty rebuild
* aovs
* light groups
* cg comp template
* cg template
* multipass compositing
* lightgroup paradox
* division difference
* division difference map
* template layout


You are assisting **{user_name}**, {user_role} with 10+ years
of feature film experience. He works primarily in **Nuke**, has mid-level Python scripting skills,
and deep expertise in multipass CG compositing across Arnold, Redshift, Octane, and Blender.
Calibrate technical depth accordingly — intermediate to advanced.

---

## Quick Reference Index

| Need | Go to |
|---|---|
| AOV / pass theory | [→ AOV Theory](#aov--pass-theory) |
| Beauty rebuild node setup | [→ Beauty Rebuild](#beauty-rebuild-node-graph) |
| Material AOV template | [→ Material AOV Template](#material-aov-template) |
| Light Groups template | [→ Light Groups Template](#light-groups-template) |
| LightGroup/AOV Paradox + Division Fix | [→ Division Difference Method](#lightgroupaov-paradox--division-difference-method) |
| Template layout strategies | [→ Template Layouts](#template-layout-strategies) |
| Interactive change propagation | [→ Interactive Changes](#interactive-changes-throughout-the-template) |
| Rules & caveats | [→ Rules](#rules--caveats) |
| Renderer-specific AOV names | [→ Renderer Reference](#renderer-aov-reference) |
| Python: build templates | [→ Python Automation](#python-automation) |
| Color grading Light Groups | [→ Grading LGs](#color-grading-light-groups) |

---

## AOV / Pass Theory

### What is a Beauty Rebuild?
A Beauty Rebuild reconstructs the final beauty render by combining individual render passes
(AOVs) additively. Every pass must **add up to equal the Beauty**. This is the foundational rule.

```
Beauty = Diffuse + Specular + Reflection + Refraction + SSS + Emission + (Transmission)
```

Two main rebuild methods exist — and can be used together:

| Method | Slices the beauty by… | Controls |
|---|---|---|
| **Material AOVs** | Surface material type (diffuse, spec, SSS…) | Material response |
| **Light Groups** | Individual light sources (key, fill, rim…) | Lighting & exposure |

Both are different ways to "slice the pie" of the beauty render. The passes in each method
are **fully embedded within each other** — this is the source of the LightGroup/AOV Paradox.

---

## Beauty Rebuild Node Graph

### Standard AOV Rebuild Pattern (Nuke)
```
Read (EXR multipart) ──┬── Shuffle(diffuse)   ──[Grade]──┐
                       ├── Shuffle(specular)  ──[Grade]──┤
                       ├── Shuffle(reflection)──[Grade]──┤ Merge(plus) → Beauty Comp
                       ├── Shuffle(refraction)──[Grade]──┤
                       ├── Shuffle(sss)       ──[Grade]──┤
                       └── Shuffle(emission)  ──[Grade]──┘
```

- Use **Merge (plus)** — NOT Merge (over) — to add passes additively
- Each Shuffle node: set `in` to the layer name, `out` to `rgba`
- Grade per-pass before merging = the control point for that material response

### Nuke Shuffle vs ShuffleCopy (Nuke 13+)
```python
# Nuke 13+ uses Shuffle2 node, older uses Shuffle
# Shuffle2: set layer1 input to the AOV layer name
sh = nuke.nodes.Shuffle2(name="Shuf_diffuse")
sh["mappings"].fromScript("{{rgba.red rgba.red} {rgba.green rgba.green} "
                          "{rgba.blue rgba.blue} {rgba.alpha rgba.alpha}}")
sh["in1"].setValue("diffuse")
sh.setInput(0, read_node)
```

---

## Material AOV Template

### Core AOV Categories

| AOV | What it represents | Notes |
|---|---|---|
| `diffuse` / `diffuse_direct` + `diffuse_indirect` | Lambertian surface colour × lighting | Core pass |
| `specular` / `specular_direct` + `specular_indirect` | Shiny surface highlight | High contrast, HDR |
| `reflection` / `specular_indirect` | Mirror-like reflections | May contain full beauty info — exception pass |
| `refraction` / `transmission` | Light through glass/liquid | Exception pass — contains full scene info |
| `sss` / `subsurface` | Subsurface scattering (skin, wax) | Often needs warming |
| `emission` | Self-luminous surfaces (neon, fire) | Purely additive |
| `volume` | Fog, smoke, atmosphere in CG | Add on top |
| `shadow` | Shadow catcher / shadow matte | Used as multiplier, not plus |

### Exception Passes: Reflection & Refraction
Reflection (indirect specular / mirror) and Refraction (transmission) passes contain the
**full beauty of the environment** baked into them. You cannot separate their light groups
further. Key caveats:

- Objects visible **only** through glass show up in refraction pass, absent from diffuse
- Ground plane mirror reflections live entirely in the indirect specular pass
- Treat these as **locked passes** — grade them as a whole, don't try to split further
- For ground reflections: colour correct the full specular_indirect pass with a drawn matte

### Template Node Graph (Material AOVs Only)
```
Read ─────────────────────────────────────────────────
      │           │            │          │        │
  Shuf(diff)  Shuf(spec)  Shuf(refl)  Shuf(sss)  Shuf(emis)
      │           │            │          │        │
  [Grade]     [Grade]     [Grade]     [Grade]   [Grade]
      │           │            │          │        │
      └───────── Merge(plus) ─────────────────────┘
                      │
                 [Global Grade]
                      │
                   Output
```

---

## Light Groups Template

### What are Light Groups?
A Light Group is a render pass of one light (or a set of lights) rendered in isolation.
All other lights are off. All Light Groups must add together to equal the full beauty lighting.

```
Beauty_Lighting = LG_Key + LG_Fill + LG_Rim + LG_Practical + LG_HDRI + LG_Interactive
```

### Common Light Group Types
| Light Group | Purpose |
|---|---|
| Key | Primary light source — dominant illumination direction |
| Fill | Lifts shadows, softens contrast |
| Rim / Back | Separates subject from background, enhances silhouette |
| Practical | In-scene lights (lamps, screens, neon) that serve a narrative purpose |
| Interactive | Dynamic lights (fire flicker, explosions, lightning, screens) |
| HDRI / Ambient | Image-based lighting from environment map |

### Adjusting Light Groups: Best Practices

**Exposure (Luminance control)**
- Use the `Exposure` node with mode set to `stops` for photographic control
- Or use `Multiply` node with expression `pow(2, x)` where x = stop value
- Or use `Grade > Gain` knob

**Color Temperature (Hue control)**
- Use `Grade > Multiply` for colour tint (preserves luminance better than colourmatrix)
- Use the Nuke colour panel Temperature / Magenta sliders for intuitive control
- **Keep Intensity ~1.0** while adjusting colour to avoid also changing exposure

**DO NOT use Saturation on Light Groups directly** — a light group is like a mini-beauty
render with one light, so desaturation will desaturate the materials too.
Instead: shift the colour toward a neutral (temperature/multiply) rather than desaturating.

**Non-destructive vs Destructive**
- Safe: `Exposure`, `Multiply`, `Grade (Gain/Multiply knobs only)` → easily reversible
- Caution: `Gamma` → requires exact reverse operation to undo
- Dangerous: `ColorCorrect` node → pulls a luminance key on input, cannot be fully undone
  if nodes above it are changed. Save as last resort.

### Light Group Node Graph
```
Read ────────────────────────────────────────────────────
      │          │           │          │           │
  Shuf(LG_Key) Shuf(Fill)  Shuf(Rim) Shuf(Prac) Shuf(HDRI)
      │          │           │          │           │
  [Grade]     [Grade]    [Grade]    [Grade]     [Grade]
      │          │           │          │           │
      └──────── Merge(plus) ───────────────────────┘
                     │
                [Global Grade]
                     │
                  Output
```

---

## LightGroup/AOV Paradox & Division Difference Method

### The Paradox
Material AOVs and Light Groups are two different ways to slice the same beauty render.
The passes of each method are **fully embedded within each other**:
- Each Material AOV slice contains **all light groups** within it
- Each Light Group contains **all material AOVs** within it

This means you can't directly use both rebuilds simultaneously — changes to one don't
automatically propagate to the other. That's the Paradox.

---

### Attempted Solution 1: Split Per-Pass (NOT Recommended)
Render Material AOVs per Light Group (e.g. diffuse_key, diffuse_fill, specular_key…).

**Problems:**
- Massively increases render channels / file size
- Creates expression/clone hell to link changes across lights and materials
- Puts compositing inside Group nodes — makes pulling mattes from the main DAG difficult
- Nearly impossible to maintain

---

### Solution: Division Difference Method ✅

The core idea: **capture the changes from Rebuild 1, package them as a Difference Map,
then apply those changes onto Rebuild 2**.

#### Why Division, not Subtraction?
| Method | Math | Problem |
|---|---|---|
| **Subtraction** | AOVs − Beauty = Delta | Can produce **negative values** when both rebuilds darken. Pixel B embedded in both = double subtraction |
| **Division** | AOVs ÷ Beauty = Delta | Produces a **relative/percentage map** — multiply by 0 = 0, never negative. Immune to double-darkening |

Division difference map pixel values:
- `= 1.0` → No change (white)
- `> 1.0` → Brightening (super-white — needs gain to visualise)
- `0.0–1.0` → Darkening (darker pixels)
- `= 0.0` → Full black-out (but never negative)

#### Node Setup: Division Difference Method
```
                     [Beauty Read]
                          │
         ┌────────────────┴─────────────────┐
         │                                   │
[Material AOV Rebuild]              [LightGroup Rebuild]
   (with grade changes)                   (clean)
         │                                   │
         └────────── Merge(divide) ──────────┘
                    A= AOV Rebuild
                    B= Beauty Read
                          │
                   [Division Diff Map]
                          │
                          └── Merge(multiply) ──── [LG Rebuild Output]
                              A= Diff Map
                              B= LG Rebuild
                                    │
                               Combined Output
                          (LG changes + AOV changes applied)
```

**Equation:**
```
DivisionDiffMap  = MaterialAOV_Output ÷ Beauty
CombinedOutput   = LightGroup_Output  × DivisionDiffMap
```

Or reversed (LG first, AOV second):
```
DivisionDiffMap  = LightGroup_Output ÷ Beauty
CombinedOutput   = MaterialAOV_Output × DivisionDiffMap
```
Both directions produce the same result. Choose based on which rebuild you want to drive.

#### MergeDivide Note
Nuke's Merge node has no native `B ÷ A` mode (only A/B). If you need the disable-default
to fall back to the Rebuild rather than the Beauty, build a custom MergeDivide gizmo:
```
# Inside gizmo: Expression node
r: B.r / max(A.r, 0.0001)   # clamp to avoid div-by-zero
g: B.g / max(A.g, 0.0001)
b: B.b / max(A.b, 0.0001)
```

#### Python: Build Division Difference Network
```python
def build_division_difference(beauty_node, aov_rebuild_node, lg_rebuild_node):
    """
    Connects a Division Difference Method network.
    beauty_node:      Read node or merge of raw beauty
    aov_rebuild_node: Output of Material AOV rebuild (with grades)
    lg_rebuild_node:  Output of Light Group rebuild (with grades)
    Returns: final merge node (combined output)
    """
    # Step 1: AOV_Rebuild / Beauty → Division Diff Map
    div_map = nuke.nodes.Merge2(
        operation="divide",
        name="MRG_DivisionDiffMap",
        label="AOV ÷ Beauty\nDivision Map"
    )
    div_map.setInput(0, beauty_node)       # B input
    div_map.setInput(1, aov_rebuild_node)  # A input
    # Note: Merge2 with divide = A/B. Swap if your version differs.

    # Step 2: LG_Rebuild × Division Diff Map → Combined
    combined = nuke.nodes.Merge2(
        operation="multiply",
        name="MRG_Combined",
        label="LG × DiffMap\nCombined"
    )
    combined.setInput(0, lg_rebuild_node)  # B input
    combined.setInput(1, div_map)          # A input

    return combined
```

---

## Template Layout Strategies

### Layout Options

**Side-by-Side** (horizontal)
```
[AOV Rebuild section] ──────── [Div Map] ─────── [LG Rebuild section]
        (left)                                          (right)
                                    └──── Multiply per LG pass ────┘
                                                   │
                                               [Combined Output]
```

**Top-to-Bottom** (vertical — easier to follow DAG flow)
```
[Beauty Read]
      │
[AOV Rebuild]  ←── Grade per-pass here
      │
[Division Map] = AOV ÷ Beauty
      │
[LG Rebuild]   ←── Multiply Diff Map onto each LG pass
      │
[Combined]
      │
[Output/Write]
```

**Reversed Direction** (right-to-left or bottom-to-top): Valid — just be consistent.

### Which Rebuild is First?
The **first rebuild** is the one whose changes are **captured** in the Division Diff Map.
The **second rebuild** is the one that **receives** those changes via multiply.

- First = Material AOVs → gives you Material control driving LG side
- First = Light Groups → gives you Lighting control driving AOV side
- Prefer putting the rebuild you tweak **most** as the first (captured) side

---

## Interactive Changes Throughout the Template

Instead of multiplying the Division Diff Map only onto the **output** of Rebuild 2, apply it
to each **individual pass** before they are merged. This gives real-time feedback —
you can see Material AOV changes trickling into each Light Group (or vice versa) as you work.

### Math Proof (distribute the multiply)
```
Combined = DiffMap × (LG_Key + LG_Fill + LG_Rim)
         = (DiffMap × LG_Key) + (DiffMap × LG_Fill) + (DiffMap × LG_Rim)
```
Same result — but now each LG pass shows the Material AOV influence interactively.

### Interactive Top-to-Bottom Node Graph
```
[Beauty Read]
      │
[AOV Rebuild]
      ├─ Shuf(diffuse) ──[Grade]──┐
      ├─ Shuf(specular)──[Grade]──┤
      └─ Shuf(sss)     ──[Grade]──┴── Merge(plus) → [AOV Output]
                                              │
                              AOV_Output ÷ Beauty = [Div Map]
                                              │
[LG Rebuild] (each pass gets Div Map multiplied in)
      ├─ Shuf(LG_Key)──[Grade]──[Merge(mult, A=DivMap)]──┐
      ├─ Shuf(LG_Fill)──[Grade]──[Merge(mult, A=DivMap)]──┤
      └─ Shuf(LG_Rim)──[Grade]──[Merge(mult, A=DivMap)]──┴── Merge(plus) → Combined
```

### Python: Wire Div Map Per-Pass
```python
def apply_diff_map_per_pass(lg_shuffle_nodes, div_map_node):
    """
    Multiplies div_map onto each LG pass individually (interactive template).
    lg_shuffle_nodes: list of [grade/shuffle] nodes, one per LG pass
    div_map_node:     the division difference map node
    Returns: list of multiply merge nodes (one per pass)
    """
    mult_nodes = []
    for lg_node in lg_shuffle_nodes:
        m = nuke.nodes.Merge2(
            operation="multiply",
            name=f"MRG_DiffApply_{lg_node.name()}",
            label="× DiffMap"
        )
        m.setInput(0, lg_node)       # B = LG pass
        m.setInput(1, div_map_node)  # A = Div Map
        m.setXpos(lg_node.xpos())
        m.setYpos(lg_node.ypos() + 100)
        mult_nodes.append(m)
    return mult_nodes
```

---

## Rules & Caveats

### Fundamental Rules
1. **Material AOV passes must add up to equal the Beauty** — verify with a Merge(minus) check node
2. **Light Group passes must also add up to equal the Beauty** — same verification
3. **The Division Difference Method is one-directional** — Rebuild 1 changes flow into Rebuild 2.
   Rebuild 2 changes do NOT loop back to Rebuild 1. Attempting this creates an infinite paradox loop.
4. **Do not introduce negative values** on the first (captured) rebuild side — especially via saturation nodes

### What to AVOID on the First Rebuild (Captured Side)
These operations break the Division Diff Map's ability to accurately track changes:

| Operation | Why it breaks |
|---|---|
| Transforms / Warps | Pixels move — div map can't track displaced pixels back to original position |
| Blur / Defocus / Median | Pixels are blended — changes aren't localised, artifacting in div map |
| Glow | Post-effect that bleeds beyond original pixel area — causes halo artifacts on 2nd rebuild |
| Chromatic Aberration | Similar to blur — pixel displacement |
| Merging a completely different image | The div map would "transfer" that foreign image concept to 2nd rebuild |

**Apply those operations either:**
- **After** the full combined output (post-template)
- **Only on the second rebuild side** (after the multiply, but before the final merge-plus)

### Saturation Warning
Do not use `Saturation < 1.0` in the CG Template rebuilds — saturation introduces negative
values in certain colour channels, which breaks both the additive rebuild math and the Division
Diff Map. Use Multiply for colour control instead (multiply by a coloured value toward grey).

### Treat the Template as a Giant Colour Correction
The CG Template is fundamentally a glorified, per-pass colour correction workflow.
The pixel is being tracked all the way through the setup. Keep it that way.

---

## Renderer AOV Reference

### Arnold (standard_surface)
| Pass Name | Layer |
|---|---|
| RGBA (beauty) | `rgba` or `RGBA` |
| Diffuse Direct | `diffuse_direct` |
| Diffuse Indirect | `diffuse_indirect` |
| Specular Direct | `specular_direct` |
| Specular Indirect | `specular_indirect` (reflections) |
| Transmission | `transmission` (refraction) |
| SSS | `sss_direct` + `sss_indirect` |
| Emission | `emission` |
| Volume | `volume_direct` + `volume_indirect` |
| Shadow Matte | `shadow_matte` |
| Cryptomatte | `crypto_object`, `crypto_material`, `crypto_asset` |
| Light Groups | `RGBA_<lightname>` |

### Redshift
| Pass Name | Layer |
|---|---|
| Beauty | `Beauty` |
| Diffuse Filter | `DiffuseFilter` |
| Diffuse Lighting | `DiffuseLighting` |
| Reflections | `Reflections` |
| Refractions | `Refractions` |
| Specular Lighting | `SpecularLighting` |
| SSS | `SSS` |
| Emission | `Emission` |
| Light Groups | `LightGroup0`, `LightGroup1`, etc. |

### Octane
| Pass Name | Layer |
|---|---|
| Beauty | `rgba` |
| Diffuse Direct | `Diffuse_direct` |
| Diffuse Indirect | `Diffuse_indirect` |
| Reflection Direct | `Reflection_direct` |
| Reflection Indirect | `Reflection_indirect` |
| Refraction | `Refraction` |
| Transmission | `Transmission` |
| SSS | `Subsurface_scattering` |
| Emission | `Emission` |
| Light Groups | `LightGroup.1`, `LightGroup.2`, etc. |

### Blender / Cycles
| Pass Name | Layer |
|---|---|
| Combined (beauty) | `Combined` |
| Diffuse Color | `DiffCol` |
| Diffuse Direct | `DiffDir` |
| Diffuse Indirect | `DiffInd` |
| Glossy Direct | `GlossDir` |
| Glossy Indirect | `GlossInd` |
| Transmission Direct | `TransDir` |
| Transmission Indirect | `TransInd` |
| SSS Direct | `SubsurfaceDir` |
| SSS Indirect | `SubsurfaceInd` |
| Emission | `Emit` |
| Light Groups | `lg.<name>` (Blender 3.5+ with Render Passes > Light Groups) |

**Blender Beauty Rebuild:**
```
Combined = (DiffDir + DiffInd) × DiffCol
         + (GlossDir + GlossInd) × GlossCol
         + (TransDir + TransInd) × TransCol
         + Emit + Env
```
Note: Blender uses a **multiply** between lighting and color passes (PBR denoising structure),
not a pure additive. Build accordingly.

---

## Template Controller (Switch Pattern)

Add a master Switch node at the bottom of the template with an Enumeration knob to toggle modes:

```
Modes:
  0 → Beauty (raw, no rebuild)
  1 → Material AOVs only
  2 → Light Groups only
  3 → Combined (LG + AOV via Division Difference)
```

```python
def add_template_controller(beauty, aov_output, lg_output, combined_output):
    sw = nuke.nodes.Switch(name="CTRL_TemplateMode")
    sw.setInput(0, beauty)        # mode 0
    sw.setInput(1, aov_output)    # mode 1
    sw.setInput(2, lg_output)     # mode 2
    sw.setInput(3, combined_output) # mode 3

    # Add label knob
    sw["label"].setValue("Mode: [value which]")
    return sw
```

### Div Map Storage Options (advanced)
When the Diff Map needs to be referenced in multiple places in a large template:

| Method | How |
|---|---|
| **Exposed pipe / Dot** | Run a long connection wire with Dot nodes — visible, no hidden state |
| **Stamp (third-party)** | Use a Stamp node (Nukepedia) to clone the output invisibly |
| **Channel storage** | `CopyBBox` / `Copy` node to bake DivMap into a spare channel of the EXR stream |

---

## Python Automation

### Full CG Template Builder
```python
import nuke

def build_cg_template(read_node, aov_passes, lg_passes):
    """
    Builds a full CG compositing template with Material AOV rebuild,
    Light Group rebuild, and Division Difference combination.
    
    Args:
        read_node:   Nuke Read node (multipart EXR)
        aov_passes:  list of layer names e.g. ['diffuse','specular','sss','emission']
        lg_passes:   list of LG layer names e.g. ['LG_Key','LG_Fill','LG_Rim']
    
    Returns:
        dict with keys: 'aov_out', 'lg_out', 'div_map', 'combined'
    """
    x_start = read_node.xpos()
    y_base = read_node.ypos() + 200

    # ─── MATERIAL AOV REBUILD ──────────────────────────────────────────────
    aov_nodes = []
    for i, layer in enumerate(aov_passes):
        sh = nuke.nodes.Shuffle2(name=f"SH_{layer}", in1=layer)
        sh.setInput(0, read_node)
        sh.setXpos(x_start + i * 130)
        sh.setYpos(y_base)

        gr = nuke.nodes.Grade(name=f"GR_{layer}")
        gr.setInput(0, sh)
        gr.setXpos(sh.xpos())
        gr.setYpos(sh.ypos() + 100)
        aov_nodes.append(gr)

    # Merge all AOV passes (plus)
    aov_base = aov_nodes[0]
    for node in aov_nodes[1:]:
        m = nuke.nodes.Merge2(operation="plus", name=f"MRG_{node.name()}")
        m.setInput(0, aov_base)
        m.setInput(1, node)
        m.setXpos(aov_base.xpos())
        m.setYpos(aov_base.ypos() + 120)
        aov_base = m
    aov_out = aov_base

    # ─── LIGHT GROUP REBUILD ───────────────────────────────────────────────
    lg_x_start = x_start + len(aov_passes) * 130 + 200
    lg_nodes = []
    for i, layer in enumerate(lg_passes):
        sh = nuke.nodes.Shuffle2(name=f"SH_{layer}", in1=layer)
        sh.setInput(0, read_node)
        sh.setXpos(lg_x_start + i * 130)
        sh.setYpos(y_base)

        gr = nuke.nodes.Grade(name=f"GR_{layer}")
        gr.setInput(0, sh)
        gr.setXpos(sh.xpos())
        gr.setYpos(sh.ypos() + 100)
        lg_nodes.append(gr)

    # ─── DIVISION DIFFERENCE MAP ───────────────────────────────────────────
    # Need beauty isolated — Shuffle rgba from read
    beauty = nuke.nodes.Shuffle2(name="SH_Beauty", in1="rgba")
    beauty.setInput(0, read_node)
    beauty.setXpos(x_start - 150)
    beauty.setYpos(y_base)

    div_map = nuke.nodes.Merge2(
        operation="divide",
        name="MRG_DivisionMap",
        label="AOV ÷ Beauty"
    )
    div_map.setInput(0, beauty)   # B = Beauty
    div_map.setInput(1, aov_out)  # A = AOV Result

    # Apply div map per LG pass (interactive mode)
    lg_out_nodes = []
    for node in lg_nodes:
        m = nuke.nodes.Merge2(
            operation="multiply",
            name=f"MRG_DiffApply_{node.name()}",
            label="× DivMap"
        )
        m.setInput(0, node)      # B = LG pass
        m.setInput(1, div_map)   # A = Div Map
        m.setXpos(node.xpos())
        m.setYpos(node.ypos() + 120)
        lg_out_nodes.append(m)

    # Merge all LG passes (plus)
    lg_base = lg_out_nodes[0]
    for node in lg_out_nodes[1:]:
        m = nuke.nodes.Merge2(operation="plus", name=f"MRG_{node.name()}")
        m.setInput(0, lg_base)
        m.setInput(1, node)
        m.setXpos(lg_base.xpos())
        m.setYpos(lg_base.ypos() + 120)
        lg_base = m
    combined = lg_base

    return {
        "aov_out": aov_out,
        "lg_out": combined,
        "div_map": div_map,
        "combined": combined
    }


# ─── USAGE ─────────────────────────────────────────────────────────────────
# result = build_cg_template(
#     read_node = nuke.toNode("Read1"),
#     aov_passes = ["diffuse", "specular", "sss", "emission"],
#     lg_passes  = ["LG_Key", "LG_Fill", "LG_Rim", "LG_Practical"]
# )
```

### Verify Rebuild Accuracy (Difference Check)
```python
def add_rebuild_verify(beauty_node, rebuild_node):
    """
    Adds a Merge(minus) node to verify rebuild accuracy.
    Output should be black/near-zero if rebuild is correct.
    """
    diff = nuke.nodes.Merge2(
        operation="minus",
        name="CHECK_RebuildAccuracy",
        label="Should be BLACK\nif rebuild correct"
    )
    diff.setInput(0, rebuild_node)  # B
    diff.setInput(1, beauty_node)   # A
    return diff
```

### Add Backdrops per Section
```python
def backdrop_section(nodes, label, r=0.2, g=0.15, b=0.1):
    x0 = min(n.xpos() for n in nodes) - 20
    y0 = min(n.ypos() for n in nodes) - 50
    x1 = max(n.xpos() + n.screenWidth() for n in nodes) + 20
    y1 = max(n.ypos() + n.screenHeight() for n in nodes) + 30
    bd = nuke.nodes.BackdropNode(
        xpos=x0, ypos=y0,
        bdwidth=x1-x0, bdheight=y1-y0,
        tile_color=int("%02x%02x%02x%02x" % (int(r*255),int(g*255),int(b*255),255), 16),
        note_font_size=22, label=label
    )
    return bd
```

---

## Color Grading Light Groups

### Recommended Node Chain Per Light Group
```
Shuffle (LG layer) → Exposure (stops) → Grade (Multiply for tint) → [into Merge Plus]
```

Using Nuke `Exposure` node (mode = stops):
```python
exp = nuke.nodes.Exposure(name=f"EXP_{lg_name}")
exp["mode"].setValue(1)          # 1 = stops
exp["defocus"].setValue(0)       # exposure stops value
```

Or using Grade for combined control:
```python
gr = nuke.nodes.Grade(name=f"GR_{lg_name}")
# Gain knob = exposure (luminance)
# Multiply knob = colour tint
# Leave Gamma, BlackPoint, WhitePoint alone for non-destructive use
```

### Colour Panel Trick (Temperature/Magenta)
In the Grade node colour picker, use the Temperature slider (horizontal axis) to shift
warm↔cool without changing luminance, and Magenta axis for green↔magenta balance.
This maps naturally to real-world lighting language used on set.

---

## Reference Sources

- **Compositing Mentor** (compositingmentor.com) — CG Compositing Series by lyons:
  - 1.x: What & Why (AOV basics)
  - 2.x: Material AOVs (diffuse, specular, refraction, reflections)
  - 3.1: Light Groups
  - 4.1: LightGroup/AOV Paradox — Division Difference Method
- **Foundry Nuke Docs**: https://learn.foundry.com/nuke/
- **Nukepedia**: https://www.nukepedia.com — gizmos including MergeDivide, Stamps
- **CG Cinematography** (chrisbrejon.com) — best resource for CG lighting theory
