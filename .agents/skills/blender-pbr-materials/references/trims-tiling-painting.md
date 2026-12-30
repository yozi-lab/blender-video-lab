# Trim sheets, tiling and paint masks

Adapted for the BVL material workflow from the MIT-licensed upstream notes. These are authoring techniques for a trusted Blender copy.

## Repeated architectural elements

- Group horizontal strips by physical use, such as fasteners, frame edges and metal rails. Let U repeat along the length. Keep every face inside its strip in V.
- Pick one texel density for adjacent pieces. Reserve gutters between strips, then test the result at the actual camera distance and mip level. Small details need enough pixels after filtering.
- Map an island's old V range into the chosen interval. If the old range has zero height, repair the UVs first. Preview the seam using a checker before painting. Leave unique hero details on their own UVs.

## Blend materials on large surfaces

Use a color attribute to blend damp and dry areas or rock and moss. Paint or derive the mask from slope and sheltered areas. If a height map is available, use it to place the second layer in recesses. Reuse the same physical scale across nearby objects. At a glTF boundary, verify the active color attribute and rebuild unsupported graph logic in the target.

## Texture painting

Work on a separate image and material. In Blender select the intended image node, confirm the active UV layer, activate the brush and check occlusion and seam bleed on a small patch. Save to a new image explicitly. Repack and reopen the copy to catch missing external files. The command-line material stage only tests shading. Interactive brush strokes need a suitable viewport.
