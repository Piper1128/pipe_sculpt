"""pytest config — block pytest from importing pipe_sculpt's __init__.py.

The addon's __init__.py imports bpy (and every operator module), so pytest
collecting it triggers a ModuleNotFoundError outside Blender. We work
around it by importing core modules directly via importlib's file loader,
bypassing the package machinery entirely.
"""
from __future__ import annotations

import importlib.util
import os
import sys


_ADDON_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_module_by_path(name: str, rel_path: str):
    """Load a single .py file as a top-level module, skipping any package init."""
    full_path = os.path.join(_ADDON_ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(name, full_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# Pre-load the pure-Python core modules so test files can `import hair_core`
# without triggering pipe_sculpt/__init__.py (which imports bpy).
_load_module_by_path('hair_core', 'hair_core.py')
_load_module_by_path('face_ref_core', 'face_ref_core.py')
_load_module_by_path('face_core', 'face_core.py')
_load_module_by_path('face_shapes_core', 'face_shapes_core.py')
_load_module_by_path('validator_core', 'validator_core.py')
_load_module_by_path('untangle_core', 'untangle_core.py')
# marv_import_core imports validator_core (loaded above).
_load_module_by_path('marv_import_core', 'marv_import_core.py')
_load_module_by_path('viewmodel_core', 'viewmodel_core.py')
_load_module_by_path('project_core', 'project_core.py')
_load_module_by_path('palette_core', 'palette_core.py')
_load_module_by_path('anim_core', 'anim_core.py')
_load_module_by_path('picker_core', 'picker_core.py')
_load_module_by_path('clip_core', 'clip_core.py')
_load_module_by_path('layer_core', 'layer_core.py')
_load_module_by_path('onion_core', 'onion_core.py')
_load_module_by_path('setup_core', 'setup_core.py')
# pose_library_core does `import anim_core` as a fallback — anim_core must be
# loaded first (above) so that resolves to the already-loaded top-level module.
_load_module_by_path('pose_library_core', 'pose_library_core.py')
# pose_io_core imports pose_library_core (loaded above).
_load_module_by_path('pose_io_core', 'pose_io_core.py')
# hreyfa_clip_core is standalone (reads Hreyfa's hr.clip/1; no other core module).
_load_module_by_path('hreyfa_clip_core', 'hreyfa_clip_core.py')
_load_module_by_path('contact_core', 'contact_core.py')
_load_module_by_path('toes_core', 'toes_core.py')
