"""
NukeComfy - Nuke 16 Plugin for ComfyUI Integration

This plugin provides seamless integration between Nuke and ComfyUI,
allowing artists to send frames and sequences to ComfyUI workflows
and receive generated results back into the Nuke node graph.

Author: NukeComfy Development Team
Version: 1.0.0
Compatible with: Nuke 16.x
"""

import nuke
import nukescripts
import os
import sys

# Add the plugin directory to Python path
plugin_dir = os.path.dirname(__file__)
if plugin_dir not in sys.path:
    sys.path.insert(0, plugin_dir)

# Import plugin modules
try:
    # Import submodule as part of the NukeComfy package
    from . import menu  # ensures relative imports inside menu work
    print("NukeComfy plugin loaded successfully")
except Exception as e:
    print(f"Error loading NukeComfy plugin: {e}")
    import nuke
    nuke.message(f"Failed to load NukeComfy plugin: {e}")

# Plugin metadata
__version__ = "1.0.0"
__author__ = "NukeComfy Development Team"
__description__ = "Nuke 16 Plugin for ComfyUI Integration"
