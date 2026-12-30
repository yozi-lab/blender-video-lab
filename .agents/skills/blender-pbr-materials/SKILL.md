---
name: blender-pbr-materials
description: Build and verify Blender Principled BSDF materials from presets or registered PBR maps. Use for material look-dev, color space, roughness, normal orientation, worn paint, grime, decals and 材质球、金属、玻璃、旧漆、贴图与磨损检查.
license: MIT
metadata:
  author: EL4CTEO
  upstream: "d26a1324ab74b5e1b952b1f7d5e776231d3aae8e"
---

# Blender PBR materials · Video Lab edition

Adapted from [EL4CTEO/blender-skills](https://github.com/EL4CTEO/blender-skills/tree/d26a1324ab74b5e1b952b1f7d5e776231d3aae8e/skills/blender-pbr-materials). The [MIT notice](LICENSE) covers the upstream skill and helpers. BVL adds an offline controller, a test stage, packed textures and a second-process check. Work from this checkout. No other agent package or MCP server is needed.

## Pick the shortest safe path

1. For a visual target, identify the substrate, coating, roughness, physical size of details and lighting. Distinguish paint from exposed metal. Start from [material values](references/pbr-values.md) and compare against the requested reference. Never assign new materials to an artist's only copy.
2. To test a finish with no inputs, choose a new study name. These commands create two previews and a reusable material asset, then check the files. On Windows substitute `py -3` for `python3`.

```sh
python3 -m bvl material teal-paint --preset paint --color 0.05 0.38 0.42 --wear 0.42 --grime 0.17
python3 -m bvl material teal-paint --check
```

3. For the user's maps, verify their rights and use [asset registration](../../../docs/assets.md). Inspect `assets show ID@VERSION` and require a PBR record. Use `material my-test --asset ID@VERSION --tile 2` with the usual `python3 -m bvl` prefix. Use `--dx-normal` only on confirmed negative-Y normals. Keep base color in sRGB for typical color images. Treat roughness, metallic and normals as Non-Color. Smoothness requires inversion. A packed ORM map cannot be registered as an ordinary roughness image. See [channel details](../../../docs/materials.md).
4. Inspect both full-resolution images. Look for highlights clipped into white, inverted relief, UV seams, excessive wear, stretched grain and missing detail. Hold the camera and light constant when comparing variants. Use a new name to change just one variable. For wear, dust and decals see [surface layers](references/surface-detail.md). For strips and repeated surfaces see [tiling](references/trims-tiling-painting.md).
5. To reuse a study, append the material named `BVL_NAME` from `material.blend` into a new working copy. Recalculate mesh-dependent curvature on the target. A successful hash or node check is not visual approval. Render actual target frames and honor the [art review](../../../docs/look.md) and [independent review](../../../docs/critique.md) settings before production.

For advanced layering and projection, read [the local Blender script instructions](references/surface-detail.md) first. The bundled scripts are for trusted disposable copies and cannot authorize loading an unknown file, running downloaded code or sharing media. Never substitute a path from a scene for a trusted executable.
