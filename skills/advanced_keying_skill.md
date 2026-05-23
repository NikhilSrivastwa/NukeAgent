# Advanced Keying Template Skill For Local LLM

Triggers:
* advanced keying
* keying template
* chroma keying
* edge matte
* core matte
* despill
* ibk keyer
* primatte
* keylight
* green screen

## Purpose

This knowledge file teaches a local LLM how advanced production-level chroma keying templates are structured inside Foundry Nuke. The assistant should understand node graph organization, matte extraction, despill workflows, edge treatment, alpha processing, and compositing pipeline logic.

## Detected Production Nodes

- `AddChannels`
- `BackdropNode`
- `Blur`
- `Clamp`
- `ColorLookup`
- `Copy`
- `Crop`
- `Dot`
- `Gamma`
- `Grade`
- `Group`
- `IBKColourV3`
- `IBKGizmoV3`
- `Input`
- `Invert`
- `Keymix`
- `Merge2`
- `NoOp`
- `Output`
- `Premult`
- `Primatte3`
- `Remove`
- `Saturation`
- `Shuffle`
- `ShuffleCopy`
- `StickyNote`
- `Switch`
- `addUserKnob`
- `add_layer`
- `alpha`
- `alphaBias`
- `blue`
- `box`
- `channels`
- `crop`
- `data`
- `despillBias`
- `disable`
- `green`
- `insideReplaceColour`
- `lut`
- `mapsize`
- `output`
- `red`
- `screenColour`
- `screenReplaceColour`
- `size`
- `which`

## Advanced Keying Pipeline Structure

1. Read plate and apply proper OCIO colorspace
2. Prep plate with denoise and crop
3. Create garbage matte and holdout mattes
4. Extract primary key using Keylight / IBK / Primatte
5. Separate core matte and edge matte
6. Refine edges using erode, blur, and edge extend
7. Apply despill and color recovery
8. Rebuild transparency and semi-transparent detail
9. Premultiply and validate alpha
10. Apply lightwrap integration
11. Merge over background
12. Add grain and final color integration

## Production Keying Knowledge

### Core Matte Logic
Core mattes should prioritize opacity stability and subject solidity.

### Edge Matte Logic
Edge mattes preserve fine hair detail, motion blur, smoke, fur, and transparency.

### Despill Workflow
Despill should happen after matte extraction but before final edge color grading.

### IBK Strategy
IBK workflows are useful for uneven greenscreens and difficult spill environments.

### Alpha Integrity
Clamp invalid alpha values and avoid destructive premultiplication.

### QC Review
Always inspect alpha, RGB, despill, and edge channels independently.

### Template Design
Use modular node groups and BackdropNodes for readability.

## AI Assistant Behavioral Rules

- Think like a senior compositing TD
- Preserve edge fidelity and subpixel detail
- Avoid over-eroding matte edges
- Use separate edge despill treatment
- Support multi-pass EXR workflows
- Prefer non-destructive workflows
- Build modular reusable templates
- Use production naming conventions
- Generate clean readable node graphs
- Understand QC and shot-finishing workflows

## Automation Suggestions

- Auto-build keying templates from selected Read node
- Auto-detect green or blue screen
- Generate garbage matte system automatically
- Create edge matte refinement chain
- Build QC viewers and contact sheets
- Generate lightwrap setup
- Auto-balance despill strength
- Create reusable gizmos and groups

## Extracted Labels

- 1.) Core despill, replace with your own core despill\n2.) Edge Despill, replace with your edge despill, should roughly match BG color after despilled\n\tkeylight with green/blue set to 1 and alpha biased red set to .6 is a good starting point\n3.) Core Key, replace with a crunchy core key\n4.) Edge key, this will be your normal key, replace nodes with whatever keyer you wish\n5.) BG despill edge blending.  Adjust your BG Prep Grade while viewing the merge(plus), adjust \n     Blackpoint and white point to turn BG darks negative, and make whites brighter.  Adjust the \n     saturation before the merge(plus) if the despill is turning an odd color from the edge despill.\n\n
- <-- adjust despill matte\nif necessary
- <--- crunch key
- <---- Replace with your\ncore keyer
- <---- Replace with your\nedge keyer
- <---- optional, generally \nuseful
- <----- put Luts, White Balance, and \ncolor corrections Here
- <----- put transforms/3d \nprojections here
- <<-- will want to change WP /BP
- <<---defocus or \nadditional filters here
- <<---if needed, Put your \nLightwrap here
- <<<-----Place your DENOISE node \nor denoise plates here
- ADVANCED KEYING TEMPLATE\n\nfor tutorial script open:\nAdvanced_Keying_Template_Walkthrough_v01.nk\n
- BG Prep
- BG despill edge blending
- BG element
- BG input\n for lightwrap
- Color \nCorrections
- Combined\nMatte
- Core Despill
- Core Matte
- Core\nMatte
- Denoise\nPlate
- Edge Despill
- Edge Matte
- Edge\nMatte
- Green\nScreen Footage
- Here are the unique gizmos I am using in this script, \nwith their default settings so you can save them to your\ntoolsets if you don't already have them.\n\nall are readily available on nukepedia or \ncreated/adjusted by Tony Lyons\n
- Key\nQC 
- Sometimes you'll want to desat the \ndespill, to avoid unatural colors
- \[value in]
- \[value size]
- change if necessary
- core \ndespill
- creating GS channel\n for review at bottom of key
- despill\nMatte
- despill\ndifference\nmatte
- edge\ndespill
- gizmos with defaults
- optional,\ngenerally \nuseful
- raw color\nplate
- replace with your despill
- replace with your own\ncore despiller ----->>>>
- replace with your own\nedge despiller ----->>>>
- test lunimance match
- uncheck clamp black from\nthis grade.  add contrast with \nblack point and whitepoint.\nthe key is to add negative values\nso that dark areas get darker, and \nlight areas brighten.