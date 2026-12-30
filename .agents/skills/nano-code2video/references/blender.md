# Blender production notes

Blender Video Lab adaptation of [NVlabs' Blender reference](https://github.com/NVlabs/nanolize/blob/6d45b185aeb4d3417d129741882842042037fa01/nano-code2video/skill/references/blender.md), under [Apache-2.0](../LICENSE). This version replaces the standalone render and cleanup example with the project's non-destructive pipeline.

## Shot list to verified scene

Use the [tiny two-shot project](../../../../examples/debut/project.json) as the format example. Run from the repository root. Set `RUN` to the actual ID from `build`.

```sh
python3 -m bvl plan examples/debut/project.json
python3 -m bvl build examples/debut/project.json
python3 -m bvl inspection RUN
python3 -m bvl render RUN --proof --keyframes --event sun:9 --event orbit:2
python3 -m bvl board RUN --keyframes --event sun:9 --event orbit:2
```

A frame number in an event is local to the named shot. At 12 fps, the tenth frame starts at 9/12 seconds and the second shot starts at 10/12 seconds. Verify both sides of a cut. Match the position, pose and direction of important objects in addition to frame counts.

Use shared geometry factories and a single time source. Put repeats into a data table. Record the actual Blender version and any external asset versions. A moving target and a moving camera can have different trajectories. See [camera controls](../../../../docs/camera.md) for the available parameters.

Use a new project version when geometry, timing or lighting changes. Keep factory startup, disabled auto-execution and a nonzero Python exit code in any new Blender worker. Reopen the packed copy in a second process. Verify actual PNGs and the decoded final streams. Preserve working frames and the creator's prior decisions.
