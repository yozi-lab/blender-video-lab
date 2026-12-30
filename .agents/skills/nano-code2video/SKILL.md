---
name: nano-code2video
description: Plan reproducible Blender shots, compare camera motion and verify real frames in Blender Video Lab. Use for procedural cinematography, FPV flight, bank-angle drift, 运镜试验、飞行预演和同帧测角.
license: Apache-2.0
---

# Nano Code2Video · Blender Video Lab

Project adaptation of [NVlabs' skill](https://github.com/NVlabs/nanolize/tree/6d45b185aeb4d3417d129741882842042037fa01/nano-code2video/skill). Changes for BVL include local CLI commands, independent review, preserved runs and motion checks. See [LICENSE](LICENSE). Read the repository's [assistant guide](../../../AGENTS.md) for install and authorization boundaries.

## Pick the right evidence

- For ordinary shots, use the [Blender notes](references/blender.md). Plan frame ranges, lens, subject position, gaze, action and risk frames together. Keep object motion separate from the camera rig. Freeze random seeds and the motion clock when comparing revisions.
- For an FPV comparison, first run `python3 -m bvl flight example --trace examples/flight/north.json` from the repository root. Windows may use `py -3`. This only evaluates motion curves. Each extreme gives a one-based within-take `frame`, plus `level_frame` (A, no extra roll) and `banked_frame` (B, bank applied) in the combined timeline. For this sample compare 22 ↔ 106 and 70 ↔ 154, then inspect the cut at 84 → 85. Only the B frames use the reported bank. Do not describe it as a render or collision test. Use [the seven source studies](../../../docs/nano-code2video.md) when selecting a technique.
- For actual flight, follow [flight](../../../docs/flight.md). Prepare a verified static study, clone its plan into your own writable project and replace the study ID, geometry, named obstacles, units and starting frame. Use the trace's peak frames plus events specific to the shot. Compare two takes with the same position, focal length, gaze and timing. Vary only roll.
- Keep neutral lighting probes out of the camera's ray path. A hidden clearance proxy can still intercept a ray. Inspect the hit object and distance when a white-model frame goes black. Validate both integer frames and travel between samples. Report what is outside the clearance model.
- Bind the actual scene to [clearance](../../../docs/clearance.md), [reference review](../../../docs/critique.md) and [look-study](../../../docs/look.md). Supply only the current blind packet to a fresh reviewer. A missing reviewer leaves the gate pending. Never submit a fabricated score or change a receipt.
- Only after the approved file passes `look-study STUDY --check FILE.blend`, run the requested preview. Verify the preview receipt, inspect the turn peaks, the cut and near obstacles, and compare pixel-derived roll to the planned bank. Low texture or rotational symmetry may leave a frame unverified. A matched roll angle does not establish comfort, real aircraft dynamics or final approval.

Keep the original scene, notes and render history. No upstream cluster, external models, destructive cleanup, remote submission or private example files are needed for the trajectory check.
