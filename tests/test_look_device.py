from unittest import TestCase
from unittest.mock import patch
from bvl.look import _trial_device


class DeviceTests(TestCase):
    def test_default_is_cpu_and_explicit_backends(self):
        with patch.dict('os.environ',{},clear=True):
            self.assertEqual(_trial_device(),'CPU')
        with patch.dict('os.environ',{'BVL_LOOK_DEVICE':'metal'}):
            self.assertEqual(_trial_device(),'METAL')
        with patch.dict('os.environ',{'BVL_LOOK_DEVICE':'CUDA'}):
            self.assertEqual(_trial_device(),'CUDA')
        with patch.dict('os.environ',{'BVL_LOOK_DEVICE':'UNSUPPORTED'}):
            self.assertRaises(ValueError,_trial_device)


class ModelVisibility(TestCase):
    def test_animated_lights_cannot_switch_back_on_after_frame_change(self):
        from types import SimpleNamespace as NS
        from unittest.mock import Mock
        from bvl.look_render import hide_for_trial
        lamp = NS(animation_data=object(),animation_data_clear=Mock(),hide_render=False)
        hide_for_trial(lamp)
        lamp.animation_data_clear.assert_called_once_with()
        self.assertTrue(lamp.hide_render)

    def test_only_volume_without_a_surface_is_a_container(self):
        from types import SimpleNamespace as NS
        from bvl.look_render import volume_only
        def slot(surface,volume):
            out=NS(type='OUTPUT_MATERIAL',is_active_output=True,
                   inputs={'Surface': NS(is_linked=surface),'Volume':NS(is_linked=volume)})
            return NS(material=NS(node_tree=NS(nodes=[out])))
        self.assertTrue(volume_only([slot(False,True)]))
        self.assertFalse(volume_only([slot(True,True)]))
        self.assertFalse(volume_only([slot(False,True),slot(True,False)]))
        self.assertFalse(volume_only([]))
        self.assertFalse(volume_only([NS(material=None)]))
