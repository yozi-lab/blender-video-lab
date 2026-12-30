# Surface layers and decals

The BVL controller uses the adapted [builder](../scripts/build_pbr_material.py) and [layer tool](../scripts/smart_material.py) in an isolated Blender process. Use `python3 -m bvl material NAME --asset ID@VERSION` or `--preset PRESET` for new studies. The following advanced options are available through the included Blender scripts. No extra skill runner is needed.

## A controlled comparison

Choose a new name for each change. Base paint is dielectric. Tune the underlying metal only if it really becomes exposed.

```sh
python3 -m bvl material clear-coat --preset paint --color 0.05 0.38 0.42
python3 -m bvl material chipped --preset paint --color 0.05 0.38 0.42 --wear 0.42 --grime 0.17
```

Compare `neutral.png` to the other neutral frame first, then compare the two `grazing.png` images. Look for chipped edges at handling points, grime inside seams and dust on upper surfaces. Rust needs an exposed ferrous base. Preserve quiet areas. Noise with no relation to the form often reads as a uniform filter.

## Apply to an existing mesh

Use only a trusted editable copy in a new working folder. Replace paths and exact object names before executing. The examples use `blender` on PATH. Substitute the verified Blender executable if needed. Run from the repository root, with `--python-exit-code 1` and auto-execution disabled. Never write over a production file or use a script from inside the blend.

```sh
blender -b --factory-startup --offline-mode --disable-autoexec projects/prop/input.blend --python-exit-code 1 -P .agents/skills/blender-pbr-materials/scripts/build_pbr_material.py -- --name Enamel --preset paint --color 0.05 0.38 0.42 --objects Housing --save projects/prop/enamel.blend
blender -b --factory-startup --offline-mode --disable-autoexec projects/prop/enamel.blend --python-exit-code 1 -P .agents/skills/blender-pbr-materials/scripts/smart_material.py -- --objects Housing --wear 0.30 --grime 0.12 --edge-width 0.008 --save projects/prop/worn.blend
```

The builder assigns slot zero of each named object. Verify the intended faces actually use it. Keep the original node graph if only one input needs repair. For advanced texture sets, replace `--preset` and `--color` with `--textures` and an explicit list of locally authorized files. Confirm the reported map choices. Do not rely on filename guessing across variants. Use `--dx-normal` only once for negative-Y maps.

The smart layer inserts a node group before the Principled base color, roughness and metallic inputs. Its `TX_Curvature` point attribute comes from the *current mesh*. Recompute it after topology changes or when moving to a different object. Check `curvature` and any warning. Sparse meshes may spread wear over whole faces. A baked curvature map or AO map needs a valid UV set. Use `--under-metallic 0` for a nonmetallic substrate. `--remove` restores the recorded links on a new copy if the original graph is still intact.

## Place a projected decal

```sh
blender -b --factory-startup --offline-mode --disable-autoexec projects/prop/worn.blend --python-exit-code 1 -P .agents/skills/blender-pbr-materials/scripts/decal.py -- --target Housing --at 0 -0.1 1.5 --image projects/prop/label.png --size 0.4 --rotation 5 --save projects/prop/labelled.blend
```

Supply a world-space target near the surface. Inspect the projected plane and reported gaps from the side. Split a label when it lifts off a sharp corner. The standalone scripts are editing helpers. Their files can still reference external textures. Pack the final trusted copy and independently reopen it before [review](../../../../docs/look.md). Never treat a study or a successful script exit as production approval.

For repeated panel strips and paint masks, see [tiling](trims-tiling-painting.md).
