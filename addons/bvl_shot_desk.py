"""Shot navigation for Blender Video Lab. No network, handlers or file writes."""
import bpy

bl_info = {
    "name": "BVL Shot Desk", "author": "Blender Video Lab",
    "version": (1, 0, 0), "blender": (5, 2, 0),
    "location": "3D View > Sidebar > BVL", "category": "Animation",
    "description": "Review a shot at its first, middle and final frame",
}


class BVL_OT_review_frame(bpy.types.Operator):
    bl_idname = 'bvl.review_frame'
    bl_label = 'Review frame'
    bl_description = 'Move the playhead without changing the animation'

    where: bpy.props.EnumProperty(items=[('START', 'First', ''), ('MID', 'Middle', ''),
                                         ('END', 'Last', '')])

    def execute(self, context):
        scene = context.scene
        first, last = scene.frame_start, scene.frame_end
        scene.frame_set({'START': first, 'MID': (first+last)//2, 'END': last}[self.where])
        return {'FINISHED'}


class BVL_PT_shot_desk(bpy.types.Panel):
    bl_label = 'Shot Desk'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'BVL'

    def draw(self, context):
        scene = context.scene
        camera = scene.camera
        render = scene.render
        scale = render.resolution_percentage / 100
        fps = render.fps / render.fps_base
        count = scene.frame_end - scene.frame_start + 1
        layout = self.layout
        layout.label(text=camera.name if camera else 'No active camera', icon='CAMERA_DATA')
        if camera and camera.type == 'CAMERA' and camera.data.type == 'PERSP':
            layout.label(text=f'{camera.data.lens:g} mm')
        layout.label(text=f'{int(render.resolution_x*scale)} × {int(render.resolution_y*scale)}  ·  {fps:g} fps')
        layout.label(text=f'{count} frames  /  {count/fps:.2f} s')
        layout.separator()
        layout.label(text=f'Frame  {scene.frame_current:04d}', icon='TIME')
        row = layout.row(align=True)
        for where, title in (('START','First'), ('MID','Mid'), ('END','Last')):
            row.operator('bvl.review_frame', text=title).where = where
        if camera:
            layout.operator('view3d.view_camera', text='Toggle camera', icon='VIEW_CAMERA')


def register():
    bpy.utils.register_class(BVL_OT_review_frame)
    bpy.utils.register_class(BVL_PT_shot_desk)


def unregister():
    bpy.utils.unregister_class(BVL_PT_shot_desk)
    bpy.utils.unregister_class(BVL_OT_review_frame)
