"""
NukeComfy Menu Integration

Adds ComfyUI nodes to Nuke's node menu and provides easy access
to plugin functionality through the main menu bar.
"""

import nuke
import nukescripts
import os
import sys

def ensure_plugin_path():
    """Ensure the plugin directory is in Python path"""
    plugin_dir = os.path.dirname(os.path.abspath(__file__))
    if plugin_dir not in sys.path:
        sys.path.insert(0, plugin_dir)

# Global callback functions for node buttons
def test_connection_callback(node):
    """Global callback for test connection button"""
    try:
        ensure_plugin_path()
        from NukeComfy.nodes.base_node import BaseComfyUINode
        BaseComfyUINode.test_connection_callback(node)
    except Exception as e:
        print(f"Error in test connection callback: {e}")
        import traceback
        traceback.print_exc()

def refresh_workflows_callback(node):
    """Global callback for refresh workflows button"""
    try:
        ensure_plugin_path()
        from NukeComfy.nodes.base_node import BaseComfyUINode
        BaseComfyUINode.refresh_workflows_callback(node)
    except Exception as e:
        print(f"Error in refresh workflows callback: {e}")
        import traceback
        traceback.print_exc()

def load_workflow_callback(node):
    """Global callback for load workflow button"""
    try:
        ensure_plugin_path()
        from NukeComfy.nodes.comfyui_controller import ComfyUIControllerNode
        ComfyUIControllerNode.load_workflow_callback(node)
    except Exception as e:
        print(f"Error in load workflow callback: {e}")
        import traceback
        traceback.print_exc()

def clear_queue_callback(node):
    """Global callback for clear queue button"""
    try:
        ensure_plugin_path()
        from NukeComfy.nodes.comfyui_controller import ComfyUIControllerNode
        ComfyUIControllerNode.clear_queue_callback(node)
    except Exception as e:
        print(f"Error in clear queue callback: {e}")
        import traceback
        traceback.print_exc()

def interrupt_callback(node):
    """Global callback for interrupt button"""
    try:
        ensure_plugin_path()
        from NukeComfy.nodes.comfyui_controller import ComfyUIControllerNode
        ComfyUIControllerNode.interrupt_callback(node)
    except Exception as e:
        print(f"Error in interrupt callback: {e}")
        import traceback
        traceback.print_exc()

def refresh_info_callback(node):
    """Global callback for refresh info button"""
    try:
        ensure_plugin_path()
        from NukeComfy.nodes.comfyui_controller import ComfyUIControllerNode
        ComfyUIControllerNode.refresh_info_callback(node)
    except Exception as e:
        print(f"Error in refresh info callback: {e}")
        import traceback
        traceback.print_exc()

# ComfyUI Process Node callbacks
def load_parameters_callback(node):
    """Global callback for load parameters button"""
    try:
        ensure_plugin_path()
        from NukeComfy.nodes.comfyui_process import ComfyUIProcessNode
        ComfyUIProcessNode.load_parameters_callback(node)
    except Exception as e:
        print(f"Error in load parameters callback: {e}")
        import traceback
        traceback.print_exc()

def process_callback(node):
    """Global callback for process button"""
    try:
        ensure_plugin_path()
        from NukeComfy.nodes.comfyui_process import ComfyUIProcessNode
        ComfyUIProcessNode.process_callback(node)
    except Exception as e:
        print(f"Error in process callback: {e}")
        import traceback
        traceback.print_exc()

def process_range_callback(node):
    """Global callback for process range button"""
    try:
        ensure_plugin_path()
        from NukeComfy.nodes.comfyui_process import ComfyUIProcessNode
        ComfyUIProcessNode.process_range_callback(node)
    except Exception as e:
        print(f"Error in process range callback: {e}")
        import traceback
        traceback.print_exc()

def stop_callback(node):
    """Global callback for stop button"""
    try:
        ensure_plugin_path()
        from NukeComfy.nodes.comfyui_process import ComfyUIProcessNode
        ComfyUIProcessNode.stop_callback(node)
    except Exception as e:
        print(f"Error in stop callback: {e}")
        import traceback
        traceback.print_exc()

def create_comfyui_controller():
    """Create a ComfyUI Controller node"""
    try:
        ensure_plugin_path()
        from NukeComfy.nodes.comfyui_controller import ComfyUIControllerNode
        return ComfyUIControllerNode.create_node()
    except Exception as e:
        print(f"Error creating ComfyUI Controller: {e}")
        import traceback
        traceback.print_exc()
        return None

def create_comfyui_process():
    """Create a ComfyUI Process node"""
    try:
        ensure_plugin_path()
        from NukeComfy.nodes.comfyui_process import ComfyUIProcessNode
        return ComfyUIProcessNode.create_node()
    except Exception as e:
        print(f"Error creating ComfyUI Process: {e}")
        import traceback
        traceback.print_exc()
        return None

def show_about_dialog():
    """Show plugin information dialog"""
    try:
        import NukeComfy.__init__ as plugin_info
        __version__ = getattr(plugin_info, '__version__', '1.0.0')
        __author__ = getattr(plugin_info, '__author__', 'NukeComfy Development Team')
        __description__ = getattr(plugin_info, '__description__', 'Nuke 16 Plugin for ComfyUI Integration')
    except Exception:
        __version__ = "1.0.0"
        __author__ = "NukeComfy Development Team"
        __description__ = "Nuke 16 Plugin for ComfyUI Integration"

    message = f"""
NukeComfy Plugin

Version: {__version__}
Author: {__author__}

{__description__}

This plugin enables seamless integration between Nuke and ComfyUI,
allowing you to send frames and sequences to ComfyUI workflows
and receive generated results back into your Nuke composition.

For documentation and support, visit:
https://github.com/your-repo/nukecomfy
"""
    nuke.message(message.strip())

# Keep module-level references so dialogs don't get GC'd
_settings_dialog_ref = None
_queue_manager_ref = None

def show_settings_dialog():
    """Show plugin settings dialog (non-modal, persistent)"""
    global _settings_dialog_ref
    try:
        from NukeComfy.ui.settings_dialog import SettingsDialog
        try:
            from PySide6 import QtCore
        except Exception:
            QtCore = None
        if _settings_dialog_ref is None or not _settings_dialog_ref.isVisible():
            _settings_dialog_ref = SettingsDialog()
            if QtCore is not None:
                # Do not delete on close so we can re-show the same instance
                _settings_dialog_ref.setAttribute(QtCore.Qt.WA_DeleteOnClose, False)
        _settings_dialog_ref.show()
        try:
            _settings_dialog_ref.raise_(); _settings_dialog_ref.activateWindow()
        except Exception:
            pass
    except Exception as e:
        print(f"Error opening settings: {e}")
        import traceback
        traceback.print_exc()

def show_queue_manager():
    """Show job queue manager dialog (non-modal, persistent)"""
    global _queue_manager_ref
    try:
        from NukeComfy.ui.queue_manager import QueueManagerDialog
        try:
            from PySide6 import QtCore
        except Exception:
            QtCore = None
        if _queue_manager_ref is None or not _queue_manager_ref.isVisible():
            _queue_manager_ref = QueueManagerDialog()
            if QtCore is not None:
                _queue_manager_ref.setAttribute(QtCore.Qt.WA_DeleteOnClose, False)
        _queue_manager_ref.show()
        try:
            _queue_manager_ref.raise_(); _queue_manager_ref.activateWindow()
        except Exception:
            pass
    except Exception as e:
        print(f"Error opening queue manager: {e}")
        import traceback
        traceback.print_exc()

# Add nodes to the node menu
def add_to_node_menu():
    """Add ComfyUI nodes to Nuke's node creation menu"""
    
    # Create ComfyUI submenu in the node menu
    comfy_menu = nuke.menu('Nodes').addMenu('ComfyUI', icon='ComfyUI.png')
    
    # Add individual nodes
    comfy_menu.addCommand('Controller', create_comfyui_controller,
                         tooltip='Manage ComfyUI connection and workflows')
    comfy_menu.addCommand('Process', create_comfyui_process,
                         tooltip='Send frames to ComfyUI and receive results')
    
    # Add separator and utilities
    comfy_menu.addSeparator()
    comfy_menu.addCommand('Settings...', show_settings_dialog,
                         tooltip='Configure ComfyUI plugin settings')

# Add to main menu bar
def add_to_main_menu():
    """Add ComfyUI menu to Nuke's main menu bar"""

    main_menu = nuke.menu('Nuke')
    comfy_menu = main_menu.addMenu('ComfyUI')

    # Node creation shortcuts
    nodes_submenu = comfy_menu.addMenu('Create Node')
    nodes_submenu.addCommand('Controller', create_comfyui_controller)
    nodes_submenu.addCommand('Process', create_comfyui_process)

    comfy_menu.addSeparator()

    # Job queue manager
    comfy_menu.addCommand('Queue Manager...', show_queue_manager,
                         tooltip='Manage ComfyUI job queue')

    comfy_menu.addSeparator()

    # Plugin management
    comfy_menu.addCommand('Settings...', show_settings_dialog)
    comfy_menu.addCommand('About...', show_about_dialog)

# Initialize menus when Nuke starts
if nuke.GUI:
    add_to_node_menu()
    add_to_main_menu()
    print("NukeComfy menus initialized")
