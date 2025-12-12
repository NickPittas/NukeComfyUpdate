"""
Nuke initialization file for NukeComfy plugin

This file should be copied to your .nuke directory as init.py
or the contents should be added to your existing init.py file.
"""

import nuke
import os

# Add NukeComfy plugin path
plugin_path = os.path.join(os.path.dirname(__file__), 'NukeComfy')
if os.path.exists(plugin_path):
    nuke.pluginAddPath(plugin_path)
    print(f"NukeComfy plugin path added: {plugin_path}")
else:
    print(f"NukeComfy plugin not found at: {plugin_path}")
