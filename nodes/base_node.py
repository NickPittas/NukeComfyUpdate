"""
Base ComfyUI Node

Provides common functionality for all ComfyUI nodes including:
- Parameter management and validation
- Error handling and logging
- File I/O operations
- Progress tracking
- Common UI elements
"""

import nuke
import nukescripts
import os
import json
from typing import Dict, Any, Optional, List, Callable
# Import will be done dynamically to avoid circular import issues


class BaseComfyUINode:
    """Base class for all ComfyUI nodes"""

    def __init__(self, node_name: str):
        """
        Initialize base ComfyUI node

        Args:
            node_name: Name of the node type
        """
        self.node_name = node_name
        self.node = None
        self.connector = None
        self.workflow_manager = None
        self.image_converter = None
        self.progress_callback = None

    @classmethod
    def create_node(cls, node_name: str = None) -> nuke.Node:
        """
        Create and configure a new Nuke node

        Args:
            node_name: Optional custom name for the node

        Returns:
            Configured Nuke node
        """
        # This method should be overridden by subclasses
        raise NotImplementedError("Subclasses must implement create_node method")

    def setup_base_knobs(self, node: nuke.Node):
        """
        Add common knobs to the node

        Args:
            node: Nuke node to add knobs to
        """
        # Always-present Parameters tab with execution controls at the top
        if not node.knob('params_tab'):
            params_tab = nuke.Tab_Knob('params_tab', 'Parameters')
            node.addKnob(params_tab)
            # Execution controls (always visible)
            try:
                process_knob = nuke.PyScript_Knob('process', 'Process')
                process_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.process_callback(nuke.thisNode())')
                node.addKnob(process_knob)

                process_range_knob = nuke.PyScript_Knob('process_range', 'Process Range')
                process_range_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.process_range_callback(nuke.thisNode())')
                node.addKnob(process_range_knob)

                stop_knob = nuke.PyScript_Knob('stop_process', 'Stop')
                stop_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.stop_callback(nuke.thisNode())')
                node.addKnob(stop_knob)

                # Compact, read-only progress mirrored here
                params_progress = nuke.Double_Knob('params_progress', 'Progress')
                params_progress.setRange(0, 100)
                params_progress.setValue(0)
                params_progress.setEnabled(False)
                node.addKnob(params_progress)
            except Exception:
                pass

        # Defer ComfyUI connection/settings tab so we can place it last in subclasses

        # Advanced settings will be appended later (by add_advanced_knobs) so order is controlled.

        # Apply defaults from saved settings to any knobs that already exist
        self._apply_settings_defaults(node)


    def _apply_settings_defaults(self, node: nuke.Node):
        """Apply saved settings defaults to a newly created node"""
        try:
            from NukeComfy.ui.settings_dialog import SettingsDialog
            settings = SettingsDialog.load_settings()
        except Exception as e:
            print(f"[ComfyUI] Failed to load settings defaults: {e}")
            return

        # Map settings -> knobs
        pairs = [
            ('server_url', settings.get('server_url', 'http://127.0.0.1:8188')),
            ('timeout', settings.get('timeout', 30)),
            ('workflow_dir', settings.get('workflow_directory', '')),
            ('temp_dir', settings.get('temp_directory', '')),
            ('auto_cleanup', settings.get('auto_cleanup', True)),

            ('debug_mode', settings.get('debug_mode', False)),
        ]
        for knob_name, value in pairs:
            if node.knob(knob_name):
                try:
                    node[knob_name].setValue(value)
                except Exception:
                    pass

        # Optionally auto-refresh workflows
        if settings.get('auto_refresh_workflows', True):
            try:
                # Call subclass refresh if present
                if hasattr(self, 'refresh_workflows'):
                    self.refresh_workflows(node)
            except Exception:
                pass

    def get_connector(self, node: nuke.Node):
        """
        Get or create ComfyUI connector

        Args:
            node: Nuke node containing connection settings

        Returns:
            ComfyUI connector instance
        """
        server_url = node['server_url'].value()
        timeout = int(node['timeout'].value())

        if not self.connector or self.connector.server_url != server_url:
            from ..core.comfyui_connector import ComfyUIConnector
            self.connector = ComfyUIConnector(server_url, timeout)

        return self.connector

    def get_workflow_manager(self, node: nuke.Node):
        """
        Get or create workflow manager

        Args:
            node: Nuke node containing workflow settings

        Returns:
            Workflow manager instance
        """
        workflow_dir = node['workflow_dir'].value()

        if not self.workflow_manager or self.workflow_manager.workflow_directory != workflow_dir:
            from ..core.workflow_manager import WorkflowManager
            self.workflow_manager = WorkflowManager(workflow_dir)

        return self.workflow_manager

    def add_advanced_knobs(self, node: nuke.Node):
        """Append Advanced tab and its knobs at the end so it appears last."""
        try:
            advanced_tab = nuke.Tab_Knob('advanced_tab', 'Advanced')
            node.addKnob(advanced_tab)

            timeout_knob = nuke.Int_Knob('timeout', 'Timeout (seconds)', 300)
            timeout_knob.setTooltip('Request timeout in seconds')
            node.addKnob(timeout_knob)

            temp_dir_knob = nuke.File_Knob('temp_dir', 'Temp Directory')
            temp_dir_knob.setTooltip('Directory for temporary files')
            node.addKnob(temp_dir_knob)

            cleanup_knob = nuke.Boolean_Knob('auto_cleanup', 'Auto Cleanup Temp Files', True)
            cleanup_knob.setTooltip('Automatically clean up temporary files')
            node.addKnob(cleanup_knob)

            debug_knob = nuke.Boolean_Knob('debug_mode', 'Debug Mode', False)
            debug_knob.setTooltip('Enable debug logging')
            node.addKnob(debug_knob)
        except Exception:
            pass

    def get_image_converter(self, node: nuke.Node):
        """
        Get or create image converter

        Args:
            node: Nuke node containing converter settings

        Returns:
            Image converter instance
        """
        temp_dir = node['temp_dir'].value() or None

        if not self.image_converter:
            from ..core.image_utils import ImageConverter
            self.image_converter = ImageConverter(temp_dir)

        return self.image_converter

    def add_comfyui_knobs_last(self, node: nuke.Node):
        """Append the ComfyUI tab and its knobs at the very end so it appears last. Includes Advanced settings."""
        try:
            # If an old separate Advanced tab exists, remove it to merge into ComfyUI
            try:
                if node.knob('advanced_tab'):
                    node.removeKnob(node['advanced_tab'])
            except Exception:
                pass

            if not node.knob('comfyui_tab'):
                tab_knob = nuke.Tab_Knob('comfyui_tab', 'ComfyUI')
                node.addKnob(tab_knob)

                # Connection / server
                if not node.knob('server_url'):
                    server_knob = nuke.String_Knob('server_url', 'Server URL', 'http://127.0.0.1:8188')
                    server_knob.setTooltip('ComfyUI server URL')
                    node.addKnob(server_knob)

                if not node.knob('test_connection'):
                    test_conn_knob = nuke.PyScript_Knob('test_connection', 'Test Connection')
                    test_conn_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.test_connection_callback(nuke.thisNode())')
                    node.addKnob(test_conn_knob)

                if not node.knob('status'):
                    status_knob = nuke.Text_Knob('status', 'Status', 'Not Connected')
                    status_knob.setEnabled(False)
                    node.addKnob(status_knob)

                # Workflow discovery
                if not node.knob('workflow_dir'):
                    workflow_dir_knob = nuke.File_Knob('workflow_dir', 'Workflow Directory')
                    workflow_dir_knob.setTooltip('Directory containing ComfyUI workflow files')
                    node.addKnob(workflow_dir_knob)

                if not node.knob('refresh_workflows'):
                    refresh_workflows_knob = nuke.PyScript_Knob('refresh_workflows', 'Refresh Workflows')
                    refresh_workflows_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.refresh_workflows_callback(nuke.thisNode())')
                    node.addKnob(refresh_workflows_knob)

                # Progress and error log (global)
                if not node.knob('progress'):
                    progress_knob = nuke.Double_Knob('progress', 'Progress')
                    progress_knob.setRange(0, 100)
                    progress_knob.setValue(0)
                    progress_knob.setEnabled(False)
                    node.addKnob(progress_knob)

                if not node.knob('error_log'):
                    error_knob = nuke.Multiline_Eval_String_Knob('error_log', 'Error Log')
                    error_knob.setEnabled(False)
                    error_knob.setVisible(False)
                    node.addKnob(error_knob)

                # Advanced settings (merged here)
                if not node.knob('timeout'):
                    timeout_knob = nuke.Int_Knob('timeout', 'Timeout (seconds)', 300)
                    timeout_knob.setTooltip('Request timeout in seconds')
                    node.addKnob(timeout_knob)

                if not node.knob('temp_dir'):
                    temp_dir_knob = nuke.File_Knob('temp_dir', 'Temp Directory')
                    temp_dir_knob.setTooltip('Directory for temporary files')
                    node.addKnob(temp_dir_knob)

                if not node.knob('auto_cleanup'):
                    cleanup_knob = nuke.Boolean_Knob('auto_cleanup', 'Auto Cleanup Temp Files', True)
                    cleanup_knob.setTooltip('Automatically clean up temporary files')
                    node.addKnob(cleanup_knob)

                if not node.knob('debug_mode'):
                    debug_knob = nuke.Boolean_Knob('debug_mode', 'Debug Mode', False)
                    debug_knob.setTooltip('Enable debug logging')
                    node.addKnob(debug_knob)

                # Apply defaults now that knobs exist
                self._apply_settings_defaults(node)
        except Exception:
            pass

    def update_status(self, node: nuke.Node, status: str, is_error: bool = False):
        """
        Update node status display safely on the main thread

        Args:
            node: Nuke node to update
            status: Status message
            is_error: Whether this is an error status
        """
        def _do():
            try:
                node['status'].setValue(status)
                # Optional mirror for nodes that want status shown on another tab (e.g. Process tab)
                if node.knob('process_status'):
                    try:
                        node['process_status'].setValue(status)
                    except Exception:
                        pass
                # When debug_mode is enabled, also echo status to Script Editor.
                try:
                    if node.knob('debug_mode') and bool(node['debug_mode'].value()):
                        print(f"[ComfyUI] {status}")
                except Exception:
                    pass
                if is_error:
                    self.log_error(node, status)
                    node['error_log'].setVisible(True)
            except Exception:
                pass
        try:
            nuke.executeInMainThread(_do)
        except Exception:
            _do()

    def update_progress(self, node: nuke.Node, progress: float, message: str = ""):
        """
        Update progress display safely on the main thread

        Args:
            node: Nuke node to update
            progress: Progress value (0-100)
            message: Optional progress message
        """
        def _do():
            try:
                # Main progress bar on ComfyUI tab
                node['progress'].setValue(progress)
                # Mirror progress on Parameters tab if present
                if node.knob('params_progress'):
                    try:
                        node['params_progress'].setValue(progress)
                    except Exception:
                        pass
                if message:
                    node['status'].setValue(f"Progress: {progress:.1f}% - {message}")
                    if node.knob('process_status'):
                        try:
                            node['process_status'].setValue(f"Progress: {progress:.1f}% - {message}")
                        except Exception:
                            pass
            except Exception:
                pass
        try:
            nuke.executeInMainThread(_do)
        except Exception:
            _do()

    def log_error(self, node: nuke.Node, error_message: str):
        """
        Log error message

        Args:
            node: Nuke node
            error_message: Error message to log
        """
        current_log = node['error_log'].value()
        timestamp = nuke.frame()  # Use frame as simple timestamp
        new_entry = f"Frame {timestamp}: {error_message}\n"

        node['error_log'].setValue(current_log + new_entry)

        if node['debug_mode'].value():
            print(f"ComfyUI Error: {error_message}")

    def clear_error_log(self, node: nuke.Node):
        """Clear error log"""
        node['error_log'].setValue("")
        node['error_log'].setVisible(False)

    def validate_settings(self, node: nuke.Node) -> bool:
        """
        Validate node settings

        Args:
            node: Nuke node to validate

        Returns:
            True if settings are valid
        """
        # Check server URL
        server_url = node['server_url'].value()
        if not server_url:
            self.update_status(node, "Error: Server URL not specified", True)
            return False

        # Test connection
        connector = self.get_connector(node)
        if not connector.test_connection():
            self.update_status(node, "Error: Cannot connect to ComfyUI server", True)
            return False

        return True

    def cleanup_resources(self, node: nuke.Node):
        """
        Clean up resources

        Args:
            node: Nuke node
        """
        if node['auto_cleanup'].value() and self.image_converter:
            self.image_converter.cleanup_temp_files()

        if self.connector:
            self.connector.close()

    @staticmethod
    def test_connection_callback(node: nuke.Node):
        """Callback for test connection button"""
        try:
            server_url = node['server_url'].value()
            if not server_url:
                # Load from saved settings if empty
                try:
                    from NukeComfy.ui.settings_dialog import SettingsDialog
                    server_url = SettingsDialog.load_settings().get('server_url', '')
                    if server_url:
                        node['server_url'].setValue(server_url)
                except Exception:
                    pass
                if not server_url:
                    print("[ComfyUI] Please specify a server URL")
                    return

            try:
                from ..core.comfyui_connector import ComfyUIConnector
                connector = ComfyUIConnector(server_url)
                ok = connector.test_connection()
            except ImportError as ie:
                # Fallback: try a lightweight HTTP check without external deps
                try:
                    import urllib.request
                    url = server_url.rstrip('/') + '/system_stats'
                    with urllib.request.urlopen(url, timeout=5) as resp:
                        ok = (resp.status == 200)
                except Exception:
                    node['status'].setValue(f"Error: {str(ie)}")
                    print(f"[ComfyUI] Connection error: {str(ie)}")
                    return
            if ok:
                node['status'].setValue("Connected")
                print("[ComfyUI] Connection successful!")
            else:
                node['status'].setValue("Connection failed")
                print("[ComfyUI] Failed to connect to ComfyUI server")

        except Exception as e:
            node['status'].setValue(f"Error: {str(e)}")
            print(f"[ComfyUI] Connection error: {str(e)}")

    @staticmethod
    def refresh_workflows_callback(node: nuke.Node):
        """Callback for refresh workflows button"""
        try:
            workflow_dir = node['workflow_dir'].value()
            if not workflow_dir:
                # Load from saved settings if empty
                try:
                    from NukeComfy.ui.settings_dialog import SettingsDialog
                    workflow_dir = SettingsDialog.load_settings().get('workflow_directory', '')
                    if workflow_dir:
                        node['workflow_dir'].setValue(workflow_dir)
                except Exception:
                    pass
                if not workflow_dir:
                    print("[ComfyUI] Please specify a workflow directory")
                    return
            from ..core.workflow_manager import WorkflowManager
            workflow_manager = WorkflowManager(workflow_dir)
            workflows = workflow_manager.scan_workflows()

            # If the node has a workflow enum, update it
            try:
                if node.knob('workflow_name'):
                    node['workflow_name'].setValues(workflows)
            except Exception:
                pass

            if workflows:
                node['status'].setValue(f"Found {len(workflows)} workflows")
                print(f"[ComfyUI] Found {len(workflows)} workflows:\n" + "\n".join(workflows))
            else:
                node['status'].setValue("No workflows found")
                print("[ComfyUI] No workflow files found in the specified directory")

        except Exception as e:
            node['status'].setValue(f"Error: {str(e)}")
            print(f"[ComfyUI] Error scanning workflows: {str(e)}")
        # Execution controls are created in setup_base_knobs; ensure no duplicates here
        try:
            if not node.knob('process'):
                process_knob = nuke.PyScript_Knob('process', 'Process')
                process_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.process_callback(nuke.thisNode())')
                node.addKnob(process_knob)
            if not node.knob('process_range'):
                process_range_knob = nuke.PyScript_Knob('process_range', 'Process Range')
                process_range_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.process_range_callback(nuke.thisNode())')
                node.addKnob(process_range_knob)
            if not node.knob('stop_process'):
                stop_knob = nuke.PyScript_Knob('stop_process', 'Stop')
                stop_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.stop_callback(nuke.thisNode())')
                node.addKnob(stop_knob)
            if not node.knob('params_progress'):
                params_progress = nuke.Double_Knob('params_progress', 'Progress')
                params_progress.setRange(0, 100)
                params_progress.setValue(0)
                params_progress.setEnabled(False)
                node.addKnob(params_progress)
        except Exception:
            pass


    def create_dynamic_knobs(self, node: nuke.Node, parameters: Dict[str, Any]):
        """
        Create dynamic knobs based on workflow parameters

        Args:
            node: Nuke node to add knobs to
            parameters: Parameter definitions from workflow
        """
        # Remove existing dynamic knobs
        self.remove_dynamic_knobs(node)

        # Ensure Parameters tab exists (created in setup_base_knobs)
        if not node.knob('params_tab'):
            params_tab = nuke.Tab_Knob('params_tab', 'Parameters')
            node.addKnob(params_tab)

        # Group parameters by node_id
        params_by_node: Dict[str, List[tuple]] = {}
        for param_key, param_info in parameters.items():
            node_id = str(param_info.get('node_id', ''))
            params_by_node.setdefault(node_id, []).append((param_key, param_info))

        # Stable ordering by node_id
        for node_id in sorted(params_by_node.keys(), key=lambda x: int(x) if x.isdigit() else x):
            # Node header
            header = nuke.Text_Knob(f'grp_{node_id}', f'[{node_id}]', '')
            node.addKnob(header)

            # Add parameters under this node with an enable checkbox next to each
            for param_key, param_info in params_by_node[node_id]:
                enable_knob = nuke.Boolean_Knob(f'enable_{param_key}', 'Edit', False)
                enable_knob.setFlag(nuke.STARTLINE)
                node.addKnob(enable_knob)

                knob = self.create_knob_for_parameter(param_key, param_info)
                if knob:
                    # Place parameter on the same line as its checkbox
                    knob.clearFlag(nuke.STARTLINE)
                    node.addKnob(knob)

        # Apply defaults to newly added knobs (ComfyUI tab carries advanced settings)
        try:
            self._apply_settings_defaults(node)
        except Exception:
            pass

    def remove_dynamic_knobs(self, node: nuke.Node):
        """Remove previously created dynamic parameter knobs, preserving the tab and static controls."""
        knobs_to_remove = []
        in_params = False
        static_names = {"process", "process_range", "stop_process", "params_progress"}

        for knob in node.allKnobs():
            if knob.name() == 'params_tab':
                in_params = True
                continue  # keep the tab
            if in_params:
                if isinstance(knob, nuke.Tab_Knob):
                    break  # end of Parameters section
                # Preserve static execution controls
                if knob.name() in static_names:
                    continue
                knobs_to_remove.append(knob)

        for knob in knobs_to_remove:
            node.removeKnob(knob)

    def create_knob_for_parameter(self, param_key: str, param_info: Dict[str, Any]) -> Optional[nuke.Knob]:
        """
        Create appropriate knob for parameter

        Args:
            param_key: Parameter key
            param_info: Parameter information

        Returns:
            Created knob or None
        """
        param_type = param_info.get('type', 'string')
        display_name = param_info.get('display_name', param_key)
        # Prefer the workflow's current value when available so knobs reflect what's in the JSON.
        # Fall back to declared defaults only when no current value exists.
        if 'current_value' in param_info:
            default_value = param_info.get('current_value')
        else:
            default_value = param_info.get('default', '')

        if param_type == 'int':
            knob = nuke.Int_Knob(param_key, display_name)
            try:
                knob.setValue(int(default_value))
            except Exception:
                pass
            if 'min' in param_info:
                knob.setRange(param_info['min'], param_info.get('max', 1000))
        elif param_type == 'float':
            knob = nuke.Double_Knob(param_key, display_name)
            try:
                knob.setValue(float(default_value))
            except Exception:
                pass
            if 'min' in param_info:
                knob.setRange(param_info['min'], param_info.get('max', 100.0))
        elif param_type == 'bool':
            knob = nuke.Boolean_Knob(param_key, display_name)
            try:
                knob.setValue(bool(default_value))
            except Exception:
                pass
        elif param_type == 'enum':
            knob = nuke.Enumeration_Knob(param_key, display_name, param_info.get('options', []))
            try:
                options = param_info.get('options', [])
                if default_value in options:
                    knob.setValue(default_value)
                else:
                    dv = param_info.get('default')
                    if dv in options:
                        knob.setValue(dv)
            except Exception:
                pass
        elif param_type == 'string':
            if param_info.get('multiline', False):
                knob = nuke.Multiline_Eval_String_Knob(param_key, display_name)
                knob.setValue(str(default_value))
            else:
                knob = nuke.String_Knob(param_key, display_name, str(default_value))
        elif param_type == 'file':
            knob = nuke.File_Knob(param_key, display_name)
            try:
                knob.setValue(str(default_value))
            except Exception:
                pass
        elif param_type == 'image':
            knob = nuke.File_Knob(param_key, display_name)
            try:
                knob.setValue(str(default_value))
            except Exception:
                pass
        else:
            # Default to string
            knob = nuke.String_Knob(param_key, display_name, str(default_value))

        # Set tooltip if available
        if 'tooltip' in param_info:
            knob.setTooltip(param_info['tooltip'])

        return knob
