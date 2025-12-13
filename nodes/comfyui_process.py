"""
ComfyUI Process Node

Main processing node that handles:
- Frame and sequence sending to ComfyUI
- Workflow execution with custom parameters
- Result retrieval and integration back into Nuke
- Support for various processing modes (single frame, sequence, interpolation)
"""

import nuke
import nukescripts
import os
import json
import threading
import time
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
from .base_node import BaseComfyUINode


class ComfyUIProcessNode(BaseComfyUINode):
    """Main processing node for ComfyUI workflow execution"""

    def __init__(self):
        super().__init__("ComfyUI_Process")
        self.processing_thread = None
        self.processing_active = False
        self.current_workflow = None
        self.result_node = None

    def _extract_result_file_entries(self, result: Dict) -> List[Dict[str, Any]]:
        """Best-effort extraction of output file entries from ComfyUI history results.

        ComfyUI history can vary by version/custom nodes. We support:
        - result['outputs'][node_id]['images'|'videos'|'gifs'|'files'] = [ {filename,...}, ...]
        - result['outputs'][node_id]['ui']['images'|...] = [ {filename,...}, ...]
        - result['outputs'][node_id] being a list of dicts with filename
        """
        entries: List[Dict[str, Any]] = []
        try:
            outputs = result.get('outputs') if isinstance(result, dict) else None
            if not isinstance(outputs, dict):
                return entries

            def _collect_from_obj(obj: Any):
                if isinstance(obj, list):
                    for item in obj:
                        if isinstance(item, dict) and ('filename' in item or 'name' in item):
                            entries.append(item)
                elif isinstance(obj, dict):
                    for key in ('images', 'videos', 'gifs', 'files'):
                        _collect_from_obj(obj.get(key))
                    ui = obj.get('ui')
                    if isinstance(ui, dict):
                        for key in ('images', 'videos', 'gifs', 'files'):
                            _collect_from_obj(ui.get(key))
                    # Generic fallback: scan any list fields for dicts with filename
                    for v in obj.values():
                        if isinstance(v, list):
                            _collect_from_obj(v)

            for _, node_outputs in outputs.items():
                _collect_from_obj(node_outputs)

            # De-duplicate (filename+subfolder+type) while preserving order
            seen = set()
            deduped: List[Dict[str, Any]] = []
            for e in entries:
                fn = e.get('filename') or e.get('name')
                sf = e.get('subfolder', '')
                tp = e.get('type', 'output')
                key = (str(fn), str(sf), str(tp))
                if key not in seen:
                    seen.add(key)
                    deduped.append(e)
            return deduped
        except Exception:
            return entries

    def _build_output_prefix(self, node: nuke.Node, frame: int) -> str:
        """Build a ComfyUI filename_prefix (no extension) including optional subdirectory."""
        # Use the node's filename pattern (same tokens), but no extension.
        pattern = node['output_pattern'].value() if node.knob('output_pattern') else '[workflow]_v[version]_[frame]'
        if not pattern:
            pattern = '[workflow]_v[version]_[frame]'

        workflow_name = node['workflow_name'].value() if node.knob('workflow_name') else 'output'
        version = node['version'].value() if node.knob('version') else 1

        tokens = {
            '[workflow]': self._sanitize_filename(workflow_name),
            '[frame]': f'{frame:04d}',
            '[date]': datetime.now().strftime('%Y%m%d'),
            '[time]': datetime.now().strftime('%H%M%S'),
            '[version]': f'{version:03d}',
            '[seed]': str(self._get_seed_value(node)),
        }

        name = pattern
        for token, value in tokens.items():
            name = name.replace(token, value)
        name = self._sanitize_filename(name)

        # Enforce version in output prefix to avoid overwriting across renders.
        # If the pattern doesn't include [version], append a version suffix.
        if '[version]' not in pattern:
            name = f"{name}_v{version:03d}"

        subdir = (node['output_subdir'].value() if node.knob('output_subdir') else '') or ''
        subdir = subdir.replace('\\', '/').strip().strip('/')
        # sanitize each path component but preserve separators
        if subdir:
            parts = [self._sanitize_filename(p) for p in subdir.split('/') if p.strip()]
            subdir = '/'.join([p for p in parts if p])

        return f"{subdir}/{name}" if subdir else name

    def _build_output_prefix_and_subfolder(self, node: nuke.Node, frame: int) -> Tuple[str, str]:
        """Return (subfolder, filename_prefix) from node output settings.

        If a workflow node supports an explicit 'subfolder' input, we prefer setting it and keep
        filename_prefix as just the basename. Otherwise we embed the subfolder into filename_prefix.
        """
        prefix = (self._build_output_prefix(node, frame) or '').replace('\\', '/').strip().strip('/')
        if '/' in prefix:
            subfolder, base = prefix.rsplit('/', 1)
            return subfolder, base
        return '', prefix

    def _apply_output_naming_to_workflow(self, node: nuke.Node, workflow: Dict, frame: int) -> None:
        """Impose output naming on workflow save nodes via filename_prefix/subfolder where available."""
        try:
            subfolder, base_prefix = self._build_output_prefix_and_subfolder(node, frame)
            if not isinstance(workflow, dict):
                return
            touched = 0
            for _, nd in workflow.items():
                if not isinstance(nd, dict):
                    continue
                class_type = nd.get('class_type', '')
                inputs = nd.get('inputs')
                if not isinstance(inputs, dict):
                    continue
                # Common ComfyUI save nodes use filename_prefix
                if 'filename_prefix' in inputs:
                    old_prefix = inputs.get('filename_prefix')
                    old_subfolder = inputs.get('subfolder') if 'subfolder' in inputs else None
                    if 'subfolder' in inputs:
                        inputs['subfolder'] = subfolder
                        inputs['filename_prefix'] = base_prefix
                    else:
                        inputs['filename_prefix'] = f"{subfolder}/{base_prefix}" if subfolder else base_prefix
                    touched += 1
                    if node.knob('debug_mode') and bool(node['debug_mode'].value()):
                        print(
                            f"[ComfyUI] Output naming: {class_type} filename_prefix '{old_prefix}' -> '{inputs.get('filename_prefix')}'"
                            + (f"; subfolder '{old_subfolder}' -> '{inputs.get('subfolder')}'" if 'subfolder' in inputs else '')
                        )
                # Some custom nodes use 'output_path' or 'filename'
                if 'filename' in inputs and isinstance(inputs.get('filename'), str):
                    # Only override if it looks like a basename, not a connected input
                    inputs['filename'] = f"{subfolder}/{base_prefix}" if subfolder else base_prefix
                    touched += 1

            if node.knob('debug_mode') and bool(node['debug_mode'].value()):
                print(f"[ComfyUI] Injected output naming: frame={frame} subfolder='{subfolder}' prefix='{base_prefix}' nodes_touched={touched}")
        except Exception:
            return

    def _get_script_output_directory(self) -> Optional[str]:
        """Get output directory based on Nuke script location.

        Returns the path to <script_dir>/comfyui/ folder, creating it if needed.
        Returns None if the Nuke script is unsaved.
        """
        # Nuke's current working directory can be the installation folder.
        # Never create outputs relative to CWD; always resolve the actual script path.
        script_path = None
        try:
            # Prefer scriptName() when available; it generally returns a full path.
            script_path = nuke.scriptName()
        except Exception:
            script_path = None
        if not script_path:
            try:
                script_path = nuke.root().name()
            except Exception:
                script_path = None

        if not script_path or script_path == 'Root':
            return None

        try:
            script_path = os.path.expandvars(os.path.expanduser(str(script_path)))
        except Exception:
            script_path = str(script_path)

        # If Nuke returns a relative path, abspath would anchor to CWD (often Nuke install dir).
        # Treat relative paths as unsaved/invalid for output purposes.
        if not os.path.isabs(script_path):
            return None

        # Normalize (handles mixed slashes)
        script_path = os.path.normpath(script_path)

        # Require the script to exist on disk (user must save)
        if not os.path.exists(script_path):
            return None

        script_dir = os.path.dirname(script_path)
        if not script_dir or not os.path.isdir(script_dir):
            return None

        # Requested local output folder name (next to the .nk)
        output_dir = os.path.join(script_dir, 'ComfyUI')
        os.makedirs(output_dir, exist_ok=True)
        return output_dir

    def _sanitize_filename(self, name: str) -> str:
        """Sanitize a string for use in filenames.

        Removes or replaces characters that are invalid in filenames.
        """
        if not name:
            return 'output'
        # Replace spaces and special chars with underscores
        sanitized = re.sub(r'[<>:"/\\|?*\s]+', '_', name)
        # Remove leading/trailing underscores and dots
        sanitized = sanitized.strip('_.')
        # Limit length
        if len(sanitized) > 50:
            sanitized = sanitized[:50]
        return sanitized or 'output'

    def _get_seed_value(self, node: nuke.Node) -> int:
        """Extract seed value from workflow parameters if available."""
        try:
            # Look for common seed parameter names
            for seed_name in ['seed', 'noise_seed', 'random_seed']:
                if node.knob(seed_name):
                    return int(node[seed_name].value())
            # Check dynamic parameters for seed
            workflow_name = node['workflow_name'].value() if node.knob('workflow_name') else ''
            if workflow_name:
                workflow_manager = self.get_workflow_manager(node)
                params = workflow_manager.get_workflow_parameters(workflow_name)
                for param_key in params.keys():
                    if 'seed' in param_key.lower():
                        if node.knob(param_key):
                            return int(node[param_key].value())
        except Exception:
            pass
        return 0

    def _build_output_filename(self, node: nuke.Node, frame: int, ext: str) -> str:
        """Build output filename from pattern with token replacement.

        Args:
            node: The Nuke node with output settings
            frame: The frame number
            ext: The file extension (including dot, e.g., '.png')

        Returns:
            The constructed filename (without path)
        """
        pattern = node['output_pattern'].value() if node.knob('output_pattern') else '[workflow]_v[version]_[frame]'
        if not pattern:
            pattern = '[workflow]_v[version]_[frame]'

        workflow_name = node['workflow_name'].value() if node.knob('workflow_name') else 'output'
        version = node['version'].value() if node.knob('version') else 1

        # Build token replacement dictionary
        tokens = {
            '[workflow]': self._sanitize_filename(workflow_name),
            '[frame]': f'{frame:04d}',
            '[date]': datetime.now().strftime('%Y%m%d'),
            '[time]': datetime.now().strftime('%H%M%S'),
            '[version]': f'{version:03d}',
            '[seed]': str(self._get_seed_value(node)),
        }

        # Replace all tokens
        result = pattern
        for token, value in tokens.items():
            result = result.replace(token, value)

        # Sanitize the final result
        result = self._sanitize_filename(result)

        # Enforce version in filename to avoid overwriting across renders.
        # If the pattern doesn't include [version], append a version suffix.
        if '[version]' not in pattern:
            result = f"{result}_v{version:03d}"

        return f"{result}{ext}"

    def _get_full_output_path(self, node: nuke.Node, frame: int, ext: str) -> Optional[str]:
        """Get the full output path including subdirectory.

        Args:
            node: The Nuke node with output settings
            frame: The frame number
            ext: The file extension (including dot)

        Returns:
            Full path to the output file, or None if script is unsaved
        """
        base_dir = self._get_script_output_directory()
        if not base_dir:
            return None

        # Check for subdirectory
        subdir = node['output_subdir'].value() if node.knob('output_subdir') else ''
        if subdir:
            subdir = self._sanitize_filename(subdir)
            output_dir = os.path.join(base_dir, subdir)
            os.makedirs(output_dir, exist_ok=True)
        else:
            output_dir = base_dir

        filename = self._build_output_filename(node, frame, ext)
        return os.path.join(output_dir, filename)

    def _get_versions_file_path(self, node: nuke.Node) -> Optional[str]:
        """Get path to the versions.json metadata file."""
        base_dir = self._get_script_output_directory()
        if not base_dir:
            return None
        return os.path.join(base_dir, 'versions.json')

    def _load_version_metadata(self, node: nuke.Node) -> dict:
        """Load existing version metadata from versions.json."""
        versions_file = self._get_versions_file_path(node)
        if not versions_file or not os.path.exists(versions_file):
            return {'versions': []}
        try:
            with open(versions_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {'versions': []}

    def _save_version_metadata(self, node: nuke.Node, frames: List[int], output_files: List[str]):
        """Save version metadata after successful render.

        Args:
            node: The Nuke node with settings
            frames: List of frame numbers that were rendered
            output_files: List of output file paths
        """
        versions_file = self._get_versions_file_path(node)
        if not versions_file:
            return

        # Load existing metadata
        metadata = self._load_version_metadata(node)

        # Build new version entry
        workflow_name = node['workflow_name'].value() if node.knob('workflow_name') else 'unknown'
        version = node['version'].value() if node.knob('version') else 1

        # Collect parameter values that were used
        parameters = {}
        try:
            workflow_manager = self.get_workflow_manager(node)
            param_defs = workflow_manager.get_workflow_parameters(workflow_name)
            for param_key in param_defs.keys():
                enable_name = f"enable_{param_key}"
                if node.knob(enable_name) and bool(node[enable_name].value()):
                    if node.knob(param_key):
                        val = node[param_key].value()
                        # Convert to JSON-serializable types
                        if isinstance(val, (int, float, str, bool)):
                            parameters[param_key] = val
                        else:
                            parameters[param_key] = str(val)
        except Exception:
            pass

        version_entry = {
            'version': version,
            'timestamp': datetime.now().isoformat(),
            'workflow': workflow_name,
            'frames': frames,
            'parameters': parameters,
            'outputs': [os.path.basename(f) for f in output_files]
        }

        metadata['versions'].append(version_entry)

        # Save updated metadata
        try:
            with open(versions_file, 'w', encoding='utf-8') as f:
                json.dump(metadata, f, indent=2)
        except Exception as e:
            print(f"[ComfyUI] Error saving version metadata: {e}")

    def _increment_version(self, node: nuke.Node):
        """Increment the version number if auto-increment is enabled."""
        try:
            if node.knob('auto_version') and node['auto_version'].value():
                current_version = node['version'].value() if node.knob('version') else 1
                def _update_version():
                    node['version'].setValue(current_version + 1)
                nuke.executeInMainThread(_update_version)
        except Exception as e:
            print(f"[ComfyUI] Error incrementing version: {e}")

    @classmethod
    def create_node(cls) -> nuke.Node:
        """Create a new ComfyUI Process node"""
        # Create group node with input and output
        node = nuke.createNode('Group', inpanel=False)
        node.setName('ComfyUI_Process')

        # Create internal structure
        with node:
            # Create multiple Input nodes to support multiple images/masks
            input_nodes = []
            for i in range(4):  # provision up to 4 external inputs
                inp = nuke.createNode('Input', inpanel=False)
                inp.setName(f'Input{i+1}')
                input_nodes.append(inp)

            # Output (initially connected to first input)
            output_node = nuke.createNode('Output', inpanel=False)
            output_node.setName('Output')
            output_node.setInput(0, input_nodes[0])

        # Create instance and setup
        instance = cls()
        instance.setup_process_knobs(node)

        # Store instance reference in node
        node.addKnob(nuke.Text_Knob('instance_id', '', str(id(instance))))

        return node

    def setup_process_knobs(self, node: nuke.Node):
        """Setup process-specific knobs"""
        # Processing settings (add Process first so it appears first)

        process_tab = nuke.Tab_Knob('process_tab', 'Process')
        node.addKnob(process_tab)

        # Status mirror visible on Process tab (so users see preflight errors like unsaved scripts)
        if not node.knob('process_status'):
            process_status = nuke.Text_Knob('process_status', 'Status', '')
            process_status.setEnabled(False)
            node.addKnob(process_status)

        # Debug toggle should be easy to find; put it on the Process tab.
        if not node.knob('debug_mode'):
            debug_knob = nuke.Boolean_Knob('debug_mode', 'Debug Mode', False)
            debug_knob.setTooltip('Enable debug logging (prints status/details to Script Editor)')
            node.addKnob(debug_knob)

        # Workflow selection
        workflow_knob = nuke.Enumeration_Knob('workflow_name', 'Workflow', [])
        workflow_knob.setTooltip('Select ComfyUI workflow to execute')
        node.addKnob(workflow_knob)

        load_params_knob = nuke.PyScript_Knob('load_params', 'Load Parameters')
        load_params_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.load_parameters_callback(nuke.thisNode())')
        node.addKnob(load_params_knob)

        # Processing mode
        mode_knob = nuke.Enumeration_Knob('process_mode', 'Mode',
                                         ['Single Frame', 'Frame Sequence', 'First-Last Interpolation', 'Video Generation'])
        mode_knob.setTooltip('Processing mode for input frames')
        node.addKnob(mode_knob)

        # Frame range settings
        use_frame_range_knob = nuke.Boolean_Knob('use_frame_range', 'Use Frame Range', False)
        node.addKnob(use_frame_range_knob)

        frame_range_knob = nuke.Range_Knob('frame_range', 'Frame Range')
        frame_range_knob.setTooltip('Frame range to process (when enabled)')
        node.addKnob(frame_range_knob)

        # I/O settings UNDER THE PROCESS TAB (merged as requested)
        input_format_knob = nuke.Enumeration_Knob('input_format', 'Input Format', ['PNG', 'EXR', 'JPEG'])
        input_format_knob.setValue('PNG')
        node.addKnob(input_format_knob)

        input_colorspace_knob = nuke.Enumeration_Knob('input_colorspace', 'Input Colorspace',
                                                     ['sRGB', 'Rec709', 'Linear', 'ACES'])
        input_colorspace_knob.setValue('sRGB')
        node.addKnob(input_colorspace_knob)

        send_alpha_knob = nuke.Boolean_Knob('send_alpha', 'Send Alpha as Mask', False)
        send_alpha_knob.setTooltip('Send alpha channel as separate mask image')
        node.addKnob(send_alpha_knob)

        # Output settings (still within Process tab)
        output_format_knob = nuke.Enumeration_Knob('output_format', 'Output Format', ['PNG', 'EXR', 'JPEG'])
        output_format_knob.setValue('PNG')
        node.addKnob(output_format_knob)

        output_colorspace_knob = nuke.Enumeration_Knob('output_colorspace', 'Output Colorspace',
                                                      ['sRGB', 'Rec709', 'Linear', 'ACES'])
        output_colorspace_knob.setValue('sRGB')
        node.addKnob(output_colorspace_knob)

        # Output Naming section
        node.addKnob(nuke.Text_Knob('output_naming_label', '', '<b>Output Naming</b>'))

        output_pattern_knob = nuke.String_Knob('output_pattern', 'Filename Pattern')
        output_pattern_knob.setValue('[workflow]_v[version]_[frame]')
        output_pattern_knob.setTooltip(
            'Output filename pattern. Available tokens:\n'
            '[workflow] - Workflow name\n'
            '[frame] - Frame number (4 digits)\n'
            '[date] - Date (YYYYMMDD)\n'
            '[time] - Time (HHMMSS)\n'
            '[version] - Version number (3 digits)\n'
            '[seed] - Seed value from workflow\n'
            'Example: myshot_[workflow]_v[version]_[frame]'
        )
        node.addKnob(output_pattern_knob)

        output_subdir_knob = nuke.String_Knob('output_subdir', 'Subdirectory')
        output_subdir_knob.setTooltip('Subdirectory under comfyui/ folder (optional)')
        node.addKnob(output_subdir_knob)

        # Version tracking
        node.addKnob(nuke.Text_Knob('version_label', '', '<b>Versioning</b>'))

        version_knob = nuke.Int_Knob('version', 'Version')
        version_knob.setValue(1)
        version_knob.setTooltip('Output version number')
        node.addKnob(version_knob)

        auto_version_knob = nuke.Boolean_Knob('auto_version', 'Auto-increment')
        auto_version_knob.setValue(True)
        auto_version_knob.setTooltip('Automatically increment version after each render')
        auto_version_knob.setFlag(nuke.STARTLINE)
        node.addKnob(auto_version_knob)

        replace_input_knob = nuke.Boolean_Knob('replace_input', 'Replace Input', True)
        replace_input_knob.setTooltip('Replace input with ComfyUI result')
        node.addKnob(replace_input_knob)

        # Now add base knobs so Parameters appears after Process
        self.setup_base_knobs(node)

        # Results
        results_tab = nuke.Tab_Knob('results_tab', 'Results')
        node.addKnob(results_tab)

        # Always-present preview area under Results
        if not node.knob('workflow_params_preview'):
            preview_knob = nuke.Multiline_Eval_String_Knob('workflow_params_preview', 'Workflow Params Preview')
            preview_knob.setEnabled(False)
            node.addKnob(preview_knob)

        result_path_knob = nuke.File_Knob('result_path', 'Result Path')
        result_path_knob.setEnabled(False)
        node.addKnob(result_path_knob)

        result_info_knob = nuke.Multiline_Eval_String_Knob('result_info', 'Result Info')
        result_info_knob.setEnabled(False)
        node.addKnob(result_info_knob)

        # Append ComfyUI tab LAST (merged with Advanced as requested)
        try:
            self.add_comfyui_knobs_last(node)
        except Exception:
            pass

        # Auto-refresh workflows on startup (after ComfyUI tab exists)
        self.refresh_workflows(node)
        # Apply default workflow from settings if available
        try:
            from NukeComfy.ui.settings_dialog import SettingsDialog
            default_wf = SettingsDialog.load_settings().get('default_workflow', '')
            if default_wf and node.knob('workflow_name'):
                values = list(node['workflow_name'].values())
                if default_wf in values:
                    node['workflow_name'].setValue(default_wf)
        except Exception:
            pass

        # Setup knob changed callback
        node.addKnob(nuke.PyScript_Knob('knobChanged', '',
                     'ComfyUIProcessNode.knob_changed_callback(nuke.thisNode())'))

    def refresh_workflows(self, node: nuke.Node):
        """Refresh available workflows"""
        try:
            workflow_manager = self.get_workflow_manager(node)
            workflows = workflow_manager.scan_workflows()

            # Update workflow enumeration if knob exists
            try:
                if node.knob('workflow_name'):
                    node['workflow_name'].setValues(workflows)
            except Exception:
                pass

            if workflows:
                self.update_status(node, f"Found {len(workflows)} workflows")
            else:
                self.update_status(node, "No workflows found")

        except Exception as e:
            self.update_status(node, f"Error refreshing workflows: {str(e)}", True)

    def _remove_tab_section(self, node: nuke.Node, tab_name: str):
        """Remove a tab and all knobs until the next Tab_Knob (exclusive)."""
        try:
            removing = False
            to_remove = []
            for knob in node.allKnobs():
                if knob.name() == tab_name:
                    removing = True
                    to_remove.append(knob)
                    continue
                if removing:
                    if isinstance(knob, nuke.Tab_Knob):
                        break
                    to_remove.append(knob)
            for k in to_remove:
                node.removeKnob(k)
        except Exception:
            pass

    def _ensure_results_tab(self, node: nuke.Node):
        """Ensure Results tab and its knobs exist."""
        try:
            if not node.knob('results_tab'):
                results_tab = nuke.Tab_Knob('results_tab', 'Results')
                node.addKnob(results_tab)
            if not node.knob('result_path'):
                result_path_knob = nuke.File_Knob('result_path', 'Result Path')
                result_path_knob.setEnabled(False)
                node.addKnob(result_path_knob)
            if not node.knob('result_info'):
                result_info_knob = nuke.Multiline_Eval_String_Knob('result_info', 'Result Info')
                result_info_knob.setEnabled(False)
                node.addKnob(result_info_knob)
            if not node.knob('workflow_params_preview'):
                preview_knob = nuke.Multiline_Eval_String_Knob('workflow_params_preview', 'Workflow Params Preview')
                preview_knob.setEnabled(False)
                node.addKnob(preview_knob)
        except Exception:
            pass

    def load_parameters(self, node: nuke.Node):
        """Load workflow parameters and create dynamic knobs; also show a text preview of nodes/inputs"""
        try:
            workflow_name = node['workflow_name'].value()
            if not workflow_name:
                self.update_status(node, "No workflow selected", True)
                return

            workflow_manager = self.get_workflow_manager(node)

            # Always build a textual preview of nodes and their inputs
            try:
                wf_data = workflow_manager.load_workflow(workflow_name)
                if not wf_data:
                    self.update_status(node, "Workflow parsed but contains no nodes", True)
                    preview_lines = [f"Workflow: {workflow_name}", "(no nodes)"]
                else:
                    preview_lines = [f"Workflow: {workflow_name}"]
                    for node_id, node_info in (wf_data.items() if isinstance(wf_data, dict) else enumerate(wf_data)):
                        if not isinstance(node_info, dict):
                            continue
                        class_type = node_info.get('class_type', '')
                        preview_lines.append(f"\n[{node_id}] {class_type}")
                        inputs = node_info.get('inputs', {}) or {}
                        if inputs:
                            for k, v in inputs.items():
                                # Keep the preview readable; shorten long values
                                s = str(v)
                                if len(s) > 120:
                                    s = s[:117] + '...'
                                preview_lines.append(f"  - {k}: {s}")
                        else:
                            preview_lines.append("  (no inputs)")
                preview_text = "\n".join(preview_lines)

            except Exception as pe:
                print(f"[ComfyUI] Preview build failed: {pe}")

            # Build structured parameters
            parameters = workflow_manager.get_workflow_parameters(workflow_name)

            # Ensure dynamic knobs are added under Parameters, not ComfyUI:
            # Remove Results and ComfyUI sections temporarily so the last active tab is Parameters
            self._remove_tab_section(node, 'results_tab')
            self._remove_tab_section(node, 'comfyui_tab')

            # Create dynamic knobs (under Parameters)
            if parameters:
                self.create_dynamic_knobs(node, parameters)
                self.update_status(node, f"Loaded {len(parameters)} parameters")
            else:
                # Still ensure Parameters tab remains clean (remove any prior dynamic knobs already handled)
                self.update_status(node, "No parameters found in workflow")

            # Restore Results and ComfyUI tabs in correct order (Results, then ComfyUI last)
            self._ensure_results_tab(node)

            # Update preview in Results (after ensuring it exists)
            try:
                if node.knob('workflow_params_preview'):
                    node['workflow_params_preview'].setValue(preview_text)
            except Exception:
                pass

            # Append ComfyUI tab LAST again
            try:
                self.add_comfyui_knobs_last(node)
            except Exception:
                pass

        except Exception as e:
            self.update_status(node, f"Error loading parameters: {str(e)}", True)

    def process_current_frame(self, node: nuke.Node):
        """Process current frame through ComfyUI"""
        if self.processing_active:
            self.update_status(node, "Processing already active", True)
            return

        self.processing_active = True
        self.processing_thread = threading.Thread(
            target=self._process_frame_thread,
            args=(node, int(nuke.frame())),
            daemon=True
        )
        self.processing_thread.start()

    def process_frame_range(self, node: nuke.Node):
        """Process frame range through ComfyUI"""
        if self.processing_active:
            self.update_status(node, "Processing already active", True)
            return

        # Get frame range
        if node['use_frame_range'].value():
            frame_range = node['frame_range'].value()
            start_frame = int(frame_range[0])
            end_frame = int(frame_range[1])
        else:
            # Use script frame range
            start_frame = int(nuke.root()['first_frame'].value())
            end_frame = int(nuke.root()['last_frame'].value())

        self.processing_active = True
        self.processing_thread = threading.Thread(
            target=self._process_range_thread,
            args=(node, start_frame, end_frame),
            daemon=True
        )
        self.processing_thread.start()

    def stop_processing(self, node: nuke.Node):
        """Stop current processing"""
        self.processing_active = False

        # Try to interrupt ComfyUI execution
        try:
            connector = self.get_connector(node)
            connector.interrupt_execution()
            self.update_status(node, "Processing stopped")
        except Exception as e:
            self.update_status(node, f"Error stopping processing: {str(e)}", True)

    def _process_frame_thread(self, node: nuke.Node, frame: int):
        """Process single frame in background thread"""
        try:
            # Check if script is saved first
            output_dir = self._get_script_output_directory()
            if not output_dir:
                self.update_status(node, "Please save your Nuke script first", True)
                return

            self.update_status(node, f"Processing frame {frame}")
            self.update_progress(node, 0, "Preparing...")

            # Validate settings
            if not self.validate_settings(node):
                return

            # Determine if selected workflow actually requires image inputs
            workflow_name = node['workflow_name'].value()
            workflow_manager = self.get_workflow_manager(node)
            needs_image = workflow_manager.workflow_requires_image(workflow_name) if workflow_name else False

            input_paths: List[str] = []
            mask_paths: List[Optional[str]] = []

            if needs_image:
                # Collect all connected inputs
                sources = self._get_connected_inputs(node)
                if not sources:
                    self.update_status(node, "No input connected (workflow requires image)", True)
                    return

                # Convert each connected input to image file(s)
                image_converter = self.get_image_converter(node)
                input_format = node['input_format'].value().lower()
                input_colorspace = node['input_colorspace'].value()

                self.update_progress(node, 10, "Converting input image(s)...")
                for idx, src in enumerate(sources):
                    # Convert on main thread to avoid Nuke crashes
                    try:
                        p = nuke.executeInMainThreadWithResult(
                            lambda s=src: image_converter.nuke_to_comfy_image(s, frame, input_format, input_colorspace)
                        )
                    except Exception:
                        p = None
                    if not p:
                        self.update_status(node, f"Failed to convert input image {idx+1}", True)
                        return
                    input_paths.append(p)

                    if node['send_alpha'].value():
                        # Extract alpha on main thread to avoid crashes
                        try:
                            m = nuke.executeInMainThreadWithResult(
                                lambda s=src: image_converter.extract_alpha_mask(s, frame)
                            )
                        except Exception:
                            m = None
                        mask_paths.append(m)
                    else:
                        mask_paths.append(None)

            # Prepare workflow
            self.update_progress(node, 30, "Preparing workflow...")
            workflow = self._prepare_workflow(node, input_paths, mask_paths, frame)

            if not workflow:
                self.update_status(node, "Failed to prepare workflow", True)
                return

            # Execute workflow
            self.update_progress(node, 40, "Executing workflow...")
            result = self._execute_workflow(node, workflow)

            if not result:
                self.update_status(node, "Workflow execution failed", True)
                return

            # Process results
            self.update_progress(node, 80, "Processing results...")
            self._process_results(node, result, frame)

            self.update_progress(node, 100, "Complete")
            self.update_status(node, f"Frame {frame} processed successfully")

        except Exception as e:
            self.update_status(node, f"Error processing frame: {str(e)}", True)
        finally:
            self.processing_active = False

    def _process_range_thread(self, node: nuke.Node, start_frame: int, end_frame: int):
        """Process frame range in background thread"""
        try:
            total_frames = end_frame - start_frame + 1
            self.update_status(node, f"Processing {total_frames} frames")

            # Validate settings
            if not self.validate_settings(node):
                return

            mode = node['process_mode'].value()

            if mode == 'Single Frame':
                # Process each frame individually
                for i, frame in enumerate(range(start_frame, end_frame + 1)):
                    if not self.processing_active:
                        break

                    progress = (i / total_frames) * 100
                    self.update_progress(node, progress, f"Frame {frame}")

                    self._process_single_frame_sync(node, frame)

            elif mode == 'Frame Sequence':
                # Process as sequence
                self._process_sequence(node, start_frame, end_frame)

            elif mode == 'First-Last Interpolation':
                # Process first and last frames for interpolation
                self._process_interpolation(node, start_frame, end_frame)

            elif mode == 'Video Generation':
                # Process as video
                self._process_video(node, start_frame, end_frame)

            self.update_progress(node, 100, "Complete")
            self.update_status(node, f"Range {start_frame}-{end_frame} processed successfully")

        except Exception as e:
            self.update_status(node, f"Error processing range: {str(e)}", True)
        finally:
            self.processing_active = False

    def _get_connected_inputs(self, node: nuke.Node) -> List[nuke.Node]:
        """Get all connected external input sources to this Group node in order."""
        sources: List[nuke.Node] = []
        try:
            # Number of external input pipes
            num_inputs = int(node.inputs()) if hasattr(node, 'inputs') else 1
            for i in range(max(1, num_inputs)):
                try:
                    src = node.input(i)
                    if src:
                        sources.append(src)
                except Exception:
                    continue
        except Exception:
            pass
        return sources

    def _prepare_workflow(self, node: nuke.Node, input_paths: List[str], mask_paths: List[Optional[str]], frame: Optional[int] = None) -> Optional[Dict]:
        """Prepare workflow with current parameters and uploaded images if any"""
        try:
            workflow_name = node['workflow_name'].value()
            if not workflow_name:
                return None

            workflow_manager = self.get_workflow_manager(node)

            # Get parameter values gated by 'enable_' checkboxes
            parameter_values: Dict[str, Any] = {}
            parameters = workflow_manager.get_workflow_parameters(workflow_name)

            for param_key in parameters.keys():
                enable_name = f"enable_{param_key}"
                if node.knob(enable_name) and bool(node[enable_name].value()):
                    if node.knob(param_key):
                        val = node[param_key].value()
                        # Normalize strings to plain str without trailing newlines
                        if isinstance(val, str):
                            val = val.replace('\r\n', '\n').replace('\r', '\n').strip('\n')
                        parameter_values[param_key] = val

            # Apply selected parameters to workflow
            workflow = workflow_manager.apply_parameters(workflow_name, parameter_values)
            if not workflow:
                return None

            # If we have input images, upload them and map to image parameters in order
            if input_paths:
                connector = self.get_connector(node)
                uploaded_names: List[str] = []
                for p in input_paths:
                    resp = connector.upload_image(p, subfolder="", overwrite=True)
                    name = None
                    try:
                        if isinstance(resp, dict):
                            name = resp.get('name') or resp.get('filename') or resp.get('path')
                    except Exception:
                        name = None
                    if not name:
                        import os as _os
                        name = _os.path.basename(p)
                    uploaded_names.append(name)

                # Map uploaded images only to LoadImage nodes (not LoadImageMask)
                # Determine node order by numeric id for stability
                def _sorted_node_ids_of(class_name: str) -> List[str]:
                    ids = [nid for nid, nd in workflow.items() if isinstance(nd, dict) and nd.get('class_type') == class_name]
                    try:
                        ids.sort(key=lambda x: int(x))
                    except Exception:
                        ids.sort()
                    return ids

                load_image_ids = _sorted_node_ids_of('LoadImage')
                for idx, nid in enumerate(load_image_ids):
                    if idx >= len(uploaded_names):
                        break
                    if nid in workflow and 'inputs' in workflow[nid]:
                        workflow[nid]['inputs']['image'] = uploaded_names[idx]

                # If we have masks, upload and map them to LoadImageMask nodes
                if mask_paths:
                    mask_uploaded: List[str] = []
                    for mp in mask_paths:
                        if not mp:
                            continue
                        try:
                            mresp = connector.upload_image(mp, subfolder="", overwrite=True)
                            mname = None
                            if isinstance(mresp, dict):
                                mname = mresp.get('name') or mresp.get('filename') or mresp.get('path')
                            if not mname:
                                import os as _os
                                mname = _os.path.basename(mp)
                            mask_uploaded.append(mname)
                        except Exception:
                            continue

                    if mask_uploaded:
                        load_mask_ids = _sorted_node_ids_of('LoadImageMask')
                        for idx, nid in enumerate(load_mask_ids):
                            if idx >= len(mask_uploaded):
                                break
                            if nid in workflow and 'inputs' in workflow[nid]:
                                workflow[nid]['inputs']['image'] = mask_uploaded[idx]

            # Reconcile model combo names with server-available options (e.g., UNET/CLIP/VAE/Lora)
            try:
                connector = self.get_connector(node)
                self._reconcile_combo_names_with_server(workflow, connector)
            except Exception as _e:
                # Non-fatal; continue with best-effort prompt
                print(f"[ComfyUI] Warning: could not reconcile combo names: {_e}")

            # Impose output naming (filename_prefix/subfolder) so ComfyUI writes predictable names/subfolders.
            # Use the actual processed frame (important for sequences).
            if isinstance(frame, int):
                frame_num = frame
            else:
                try:
                    frame_num = int(nuke.frame())
                except Exception:
                    frame_num = 0
            try:
                self._apply_output_naming_to_workflow(node, workflow, frame_num)
            except Exception:
                pass

            return workflow



        except Exception as e:
            self.log_error(node, f"Error preparing workflow: {str(e)}")
            return None
    def _reconcile_combo_names_with_server(self, workflow: Dict, connector) -> None:
        """Ensure *_name combo values match server-side allowed lists by best-effort mapping.
        This resolves 'value_not_in_list' errors for model pickers when subfolder prefixes differ.
        """
        try:
            schema = connector.get_object_info() or {}
        except Exception:
            schema = {}

        def get_allowed(class_type: str, param_name: str) -> List[str]:
            def extract_from_node_def(node_def: dict) -> List[str]:
                # Try common locations for choices
                for section in ('input', 'inputs', 'parameters'):
                    sec = node_def.get(section) or {}
                    # Flatten required/optional
                    candidates = []
                    for sub in ('required', 'optional'):
                        subsec = sec.get(sub) or {}
                        if isinstance(subsec, dict) and param_name in subsec:
                            pd = subsec[param_name]
                            # Look for a list of strings under common keys
                            for key in ('choices', 'enum', 'items', 'options'):
                                lst = pd.get(key) if isinstance(pd, dict) else None
                                if isinstance(lst, list) and all(isinstance(x, str) for x in lst):
                                    return lst
                            # Handle schemas where the param is a list like [ [options...], {meta...} ]
                            if isinstance(pd, list):
                                if len(pd) > 0 and isinstance(pd[0], list) and all(isinstance(x, str) for x in pd[0]):
                                    return pd[0]
                                if all(isinstance(x, str) for x in pd):
                                    return pd
                            candidates.append(pd)
                    # Some schemas list directly under the section
                    if param_name in sec:
                        direct = sec[param_name]
                        if isinstance(direct, list):
                            if len(direct) > 0 and isinstance(direct[0], list) and all(isinstance(x, str) for x in direct[0]):
                                return direct[0]
                            if all(isinstance(x, str) for x in direct):
                                return direct
                    # Last resort: scan values for string lists
                    for pd in candidates:
                        if isinstance(pd, dict):
                            for v in pd.values():
                                if isinstance(v, list):
                                    if len(v) > 0 and isinstance(v[0], list) and all(isinstance(x, str) for x in v[0]):
                                        return v[0]
                                    if all(isinstance(x, str) for x in v):
                                        return v
                return []
            try:
                nodes_section = (schema.get('nodes') or {})
                # 1) Try exact class first
                if class_type in nodes_section:
                    opts = extract_from_node_def(nodes_section[class_type])
                    if opts:
                        return opts
                # 2) Try common aliases if exact not found
                aliases = {
                    'UNETLoader': ['UNETLoader', 'UNETLoaderModelOnly', 'UnetLoader', 'UNETLoaderModel'],
                    'LoraLoader': ['LoraLoader', 'LoraLoaderModelOnly', 'LoRALoader', 'LoraLoaderTextOnly'],
                }
                for alias in aliases.get(class_type, []):
                    if alias in nodes_section:
                        opts = extract_from_node_def(nodes_section[alias])
                        if opts:
                            return opts
                # 3) Fallback: scan all nodes for this param_name and union all string lists
                collected: List[str] = []
                for nd in nodes_section.values():
                    opts = extract_from_node_def(nd)
                    if opts:
                        # Only add if it looks like the correct param (heuristic: strings ending with .safetensors or .ckpt)
                        if any(x.endswith(('.safetensors', '.ckpt', '.pt')) for x in opts):
                            collected.extend(opts)
                # De-duplicate while preserving order
                seen = set()
                deduped = []
                for o in collected:
                    if o not in seen:
                        deduped.append(o)
                        seen.add(o)
                return deduped
            except Exception:
                return []

        def best_match(value: str, options: List[str]) -> str:
            # Normalize incoming value and compute basename
            norm_value = (value or '').strip()
            base = norm_value.replace('\\', '/').split('/')[-1]
            # If options are available, try a series of matches
            if options:
                if norm_value in options:
                    return norm_value
                if base in options:
                    return base
                low_map = {o.lower(): o for o in options}
                if norm_value.lower() in low_map:
                    return low_map[norm_value.lower()]
                if base.lower() in low_map:
                    return low_map[base.lower()]
                # Try suffix match
                for o in options:
                    if isinstance(o, str) and o.endswith(base):
                        return o
            # As a last-resort heuristic (when options not available or no match),
            # prefix common model families' subfolders so server-side validation accepts them.
            lower_base = base.lower()
            if lower_base.startswith('wan2.1') or lower_base.startswith('wan21'):
                return f"Wan 2.1\\{base}"
            if lower_base.startswith('wan2.2') or lower_base.startswith('wan22') or 'wan2.2' in lower_base:
                return f"Wan 2.2\\{base}"
            if lower_base.startswith('qwen'):
                return f"Qwen\\{base}"
            if lower_base.startswith('flux'):
                return f"Flux\\{base}"
            if lower_base.startswith('nsfw'):
                return f"NSFW\\{base}"
            # Fallback to original
            return norm_value

        if isinstance(workflow, dict):
            for nid, node in workflow.items():
                try:
                    class_type = node.get('class_type')
                    inputs = node.get('inputs') or {}
                    if not isinstance(inputs, dict):
                        continue
                    for pname, pval in list(inputs.items()):
                        if not isinstance(pval, str):
                            continue
                        if not pname.endswith('_name'):
                            continue
                        allowed = get_allowed(class_type, pname)
                        if not allowed:
                            continue
                        mapped = best_match(pval, allowed)
                        if mapped != pval:
                            print(f"[ComfyUI] Remapped {class_type}.{pname}: '{pval}' -> '{mapped}'")
                            inputs[pname] = mapped
                except Exception:
                    continue


    def _execute_workflow(self, node: nuke.Node, workflow: Dict) -> Optional[Dict]:
        """Execute workflow on ComfyUI server"""
        try:
            connector = self.get_connector(node)

            # Set up progress callback
            def progress_callback(data):
                if self.processing_active:
                    # Connector emits dicts like: {'type':'progress','value':..,'max':..,'node':..}
                    # but keep compatibility if wrapped under 'data'.
                    progress_data = data
                    if isinstance(data, dict) and isinstance(data.get('data'), dict):
                        # legacy/wrapped shape
                        progress_data = data.get('data')

                    if isinstance(progress_data, dict) and 'value' in progress_data and 'max' in progress_data:
                        max_value = progress_data.get('max') or 0
                        value = progress_data.get('value') or 0
                        progress = (float(value) / float(max_value)) * 100 if float(max_value) > 0 else 0.0
                        message = progress_data.get('node', 'Processing...')
                        nuke.executeInMainThread(
                            lambda: self.update_progress(node, 40 + progress * 0.4, message)
                        )

            # Queue workflow
            prompt_id = connector.queue_prompt(workflow, progress_callback)
            if not prompt_id:
                return None

            # Wait for completion
            result = connector.wait_for_completion(prompt_id)
            return result

        except Exception as e:
            self.log_error(node, f"Error executing workflow: {str(e)}")
            return None

    def _process_results(self, node: nuke.Node, result: Dict, frame: int = None,
                         save_metadata: bool = True, increment_version: bool = True):
        """Process and integrate results back into Nuke.

        Args:
            node: The Nuke node with settings
            result: The result dictionary from ComfyUI
            frame: The frame number (uses current frame indicator if None)
            save_metadata: Whether to save version metadata
            increment_version: Whether to increment version after success
        """
        try:
            if not result or 'outputs' not in result:
                self.update_status(node, "No outputs in result", True)
                return

            file_entries = self._extract_result_file_entries(result)
            if not file_entries:
                # Help users debug by showing what keys we did get.
                try:
                    out = result.get('outputs', {}) if isinstance(result, dict) else {}
                    sample = None
                    if isinstance(out, dict) and out:
                        first_key = next(iter(out.keys()))
                        sample = out.get(first_key)
                    sample_keys = list(sample.keys()) if isinstance(sample, dict) else (['<list>'] if isinstance(sample, list) else ['<unknown>'])
                    self.update_status(node, f"No output images found (sample output keys: {sample_keys})", True)
                except Exception:
                    self.update_status(node, "No output images found", True)
                return

            # Download and import first file
            connector = self.get_connector(node)
            image_converter = self.get_image_converter(node)

            first_file = file_entries[0]
            filename = first_file.get('filename') or first_file.get('name')
            subfolder = first_file.get('subfolder', '')
            folder_type = first_file.get('type', 'output')
            url = first_file.get('url') or first_file.get('path')

            if filename:
                # Download file (image or video)
                file_data = connector.download_image(filename, subfolder, folder_type)
                if not file_data and url:
                    file_data = connector.download_by_url(url)
                if not file_data:
                    self.update_status(
                        node,
                        f"Failed to download output from server (type='{folder_type}', subfolder='{subfolder}', filename='{filename}', url='{url}')",
                        True
                    )
                    return
                if file_data:
                    # Get extension from original file
                    base, ext = os.path.splitext(filename)
                    if not ext:
                        ext = '.png'

                    # Use custom filename pattern
                    frame_num = frame if isinstance(frame, int) else int(nuke.frame())
                    dest_path = self._get_full_output_path(node, frame_num, ext)

                    if node.knob('debug_mode') and bool(node['debug_mode'].value()):
                        try:
                            print(f"[ComfyUI] Remote output: type='{folder_type}' subfolder='{subfolder}' filename='{filename}'")
                            print(f"[ComfyUI] Local output:  '{dest_path}'")
                        except Exception:
                            pass

                    if not dest_path:
                        self.update_status(node, "Please save your Nuke script first", True)
                        return

                    # Write file (overwrite if exists)
                    try:
                        with open(dest_path, 'wb') as f:
                            f.write(file_data)
                    except Exception as _e:
                        print(f"[ComfyUI] Error writing result file '{dest_path}': {_e}")
                        return

                    # Track output for version metadata
                    output_files = [dest_path]
                    frames_processed = [frame_num]

                    # Import into Nuke via Read node (works for images and videos if supported)
                    def _import_to_nuke():
                        output_colorspace = node['output_colorspace'].value()
                        # Create an external Read node so the result appears in the main nodegraph.
                        # (This matches the intended UX: a new Read node is created for the output.)
                        try:
                            nuke.root().begin()
                        except Exception:
                            pass
                        result_node = image_converter.comfy_to_nuke_image(dest_path, None, output_colorspace)

                        if result_node:
                            node['result_path'].setValue(dest_path.replace('\\', '/'))
                            version = node['version'].value() if node.knob('version') else 1
                            result_info = f"Frame: {frame_num}\n"
                            result_info += f"Version: {version}\n"
                            result_info += f"Format: {ext}\n"
                            result_info += f"File: {os.path.basename(dest_path)}"
                            node['result_info'].setValue(result_info)
                        return result_node

                    try:
                        result_node = nuke.executeInMainThreadWithResult(_import_to_nuke)
                    except Exception:
                        result_node = None

                    if result_node:
                        self.result_node = result_node

                    # Save version metadata and increment version on success
                    if save_metadata:
                        self._save_version_metadata(node, frames_processed, output_files)
                    if increment_version:
                        self._increment_version(node)

        except Exception as e:
            self.log_error(node, f"Error processing results: {str(e)}")

    def _update_output_node(self, node: nuke.Node, result_node: nuke.Node):
        """Update the internal output node to use ComfyUI result (legacy behavior).

        Note: The primary UX is creating an external Read node in the main nodegraph.
        """
        try:
            if node['replace_input'].value():
                with node:
                    # Find the Output node
                    output_node = None
                    for n in nuke.allNodes():
                        if n.Class() == 'Output':
                            output_node = n
                            break

                    if output_node and result_node:
                        output_node.setInput(0, result_node)

        except Exception as e:
            self.log_error(node, f"Error updating output: {str(e)}")

    def _process_single_frame_sync(self, node: nuke.Node, frame: int,
                                    save_metadata: bool = True,
                                    increment_version: bool = True) -> Tuple[bool, Optional[str]]:
        """Process single frame synchronously (for batch processing).

        Args:
            node: The Nuke node
            frame: Frame number to process
            save_metadata: Whether to save version metadata after this frame
            increment_version: Whether to increment version after this frame

        Returns:
            Tuple of (success: bool, output_path: Optional[str])
        """
        try:
            # Check if script is saved first
            output_dir = self._get_script_output_directory()
            if not output_dir:
                self.update_status(node, "Please save your Nuke script first", True)
                return False, None

            # Determine if selected workflow actually requires image inputs
            workflow_name = node['workflow_name'].value()
            workflow_manager = self.get_workflow_manager(node)
            needs_image = workflow_manager.workflow_requires_image(workflow_name) if workflow_name else False

            input_paths: List[str] = []
            mask_paths: List[Optional[str]] = []

            if needs_image:
                # Collect all connected inputs
                sources = self._get_connected_inputs(node)
                if not sources:
                    self.update_status(node, "No input connected (workflow requires image)", True)
                    return False, None

                # Convert each connected input to image file(s)
                image_converter = self.get_image_converter(node)
                input_format = node['input_format'].value().lower()
                input_colorspace = node['input_colorspace'].value()

                for idx, src in enumerate(sources):
                    try:
                        p = nuke.executeInMainThreadWithResult(
                            lambda s=src: image_converter.nuke_to_comfy_image(s, frame, input_format, input_colorspace)
                        )
                    except Exception:
                        p = None
                    if not p:
                        self.update_status(node, f"Failed to convert input image {idx+1}", True)
                        return False, None
                    input_paths.append(p)

                    if node['send_alpha'].value():
                        try:
                            m = nuke.executeInMainThreadWithResult(
                                lambda s=src: image_converter.extract_alpha_mask(s, frame)
                            )
                        except Exception:
                            m = None
                        mask_paths.append(m)
                    else:
                        mask_paths.append(None)

            # Prepare workflow
            workflow = self._prepare_workflow(node, input_paths, mask_paths, frame)
            if not workflow:
                self.update_status(node, "Failed to prepare workflow", True)
                return False, None

            # Execute workflow
            result = self._execute_workflow(node, workflow)
            if not result:
                self.update_status(node, "Workflow execution failed", True)
                return False, None

            # Get expected output path for tracking
            ext = '.' + (node['output_format'].value().lower() if node.knob('output_format') else 'png')
            output_path = self._get_full_output_path(node, frame, ext)

            # Process results
            self._process_results(node, result, frame,
                                save_metadata=save_metadata,
                                increment_version=increment_version)
            return True, output_path

        except Exception as e:
            self.update_status(node, f"Error processing frame {frame}: {str(e)}", True)
            return False, None

    def _process_sequence(self, node: nuke.Node, start_frame: int, end_frame: int):
        """Process frame sequence - each frame processed individually.

        Loops through all frames from start to end, processing each one
        through the ComfyUI workflow and saving results to the comfyui folder.
        Version is only incremented once at the end of the sequence.
        """
        total_frames = end_frame - start_frame + 1
        frames_processed: List[int] = []
        output_files: List[str] = []

        for i, frame in enumerate(range(start_frame, end_frame + 1)):
            if not self.processing_active:
                self.update_status(node, "Processing cancelled")
                break

            progress = (i / total_frames) * 100
            self.update_progress(node, progress, f"Processing frame {frame} of {end_frame}")
            self.update_status(node, f"Processing frame {frame}/{end_frame}")

            # Don't save metadata or increment version per-frame
            success, output_path = self._process_single_frame_sync(
                node, frame, save_metadata=False, increment_version=False
            )
            if not success:
                self.update_status(node, f"Failed on frame {frame}", True)
                break

            frames_processed.append(frame)
            if output_path:
                output_files.append(output_path)

        # Save version metadata and increment version once at the end
        if frames_processed:
            self._save_version_metadata(node, frames_processed, output_files)
            self._increment_version(node)

        self.update_progress(node, 100, "Sequence complete")

    def _process_interpolation(self, node: nuke.Node, start_frame: int, end_frame: int):
        """Process first-last frame interpolation.

        Sends the first and last frames to ComfyUI for interpolation workflows
        that generate intermediate frames between two keyframes.
        """
        # Check if script is saved first
        output_dir = self._get_script_output_directory()
        if not output_dir:
            self.update_status(node, "Please save your Nuke script first", True)
            return

        workflow_name = node['workflow_name'].value()
        workflow_manager = self.get_workflow_manager(node)

        # Get connected inputs
        sources = self._get_connected_inputs(node)
        if not sources:
            self.update_status(node, "No input connected for interpolation", True)
            return

        image_converter = self.get_image_converter(node)
        input_format = node['input_format'].value().lower()
        input_colorspace = node['input_colorspace'].value()

        self.update_progress(node, 10, "Converting first frame...")

        # Convert first frame
        try:
            first_frame_path = nuke.executeInMainThreadWithResult(
                lambda: image_converter.nuke_to_comfy_image(sources[0], start_frame, input_format, input_colorspace)
            )
        except Exception:
            first_frame_path = None

        if not first_frame_path:
            self.update_status(node, "Failed to convert first frame", True)
            return

        self.update_progress(node, 20, "Converting last frame...")

        # Convert last frame
        try:
            last_frame_path = nuke.executeInMainThreadWithResult(
                lambda: image_converter.nuke_to_comfy_image(sources[0], end_frame, input_format, input_colorspace)
            )
        except Exception:
            last_frame_path = None

        if not last_frame_path:
            self.update_status(node, "Failed to convert last frame", True)
            return

        self.update_progress(node, 30, "Uploading images...")

        # Upload both images to ComfyUI
        connector = self.get_connector(node)
        uploaded_names: List[str] = []

        for img_path in [first_frame_path, last_frame_path]:
            resp = connector.upload_image(img_path, subfolder="", overwrite=True)
            name = None
            if isinstance(resp, dict):
                name = resp.get('name') or resp.get('filename') or resp.get('path')
            if not name:
                name = os.path.basename(img_path)
            uploaded_names.append(name)

        self.update_progress(node, 40, "Preparing workflow...")

        # Load and prepare workflow
        workflow = workflow_manager.load_workflow(workflow_name)
        if not workflow:
            self.update_status(node, "Failed to load workflow", True)
            return

        # Map uploaded images to LoadImage nodes (first 2 nodes for interpolation)
        load_image_ids = [nid for nid, nd in workflow.items()
                        if isinstance(nd, dict) and nd.get('class_type') == 'LoadImage']
        try:
            load_image_ids.sort(key=lambda x: int(x))
        except Exception:
            load_image_ids.sort()

        for idx, nid in enumerate(load_image_ids[:2]):
            if idx < len(uploaded_names):
                if nid in workflow and 'inputs' in workflow[nid]:
                    workflow[nid]['inputs']['image'] = uploaded_names[idx]

        # Apply any custom parameters
        parameter_values: Dict[str, Any] = {}
        parameters = workflow_manager.get_workflow_parameters(workflow_name)
        for param_key in parameters.keys():
            enable_name = f"enable_{param_key}"
            if node.knob(enable_name) and bool(node[enable_name].value()):
                if node.knob(param_key):
                    val = node[param_key].value()
                    if isinstance(val, str):
                        val = val.replace('\r\n', '\n').replace('\r', '\n').strip('\n')
                    parameter_values[param_key] = val

        if parameter_values:
            workflow = workflow_manager.apply_parameters(workflow_name, parameter_values)

        # Impose output naming so the server-side filename_prefix matches the node settings
        try:
            self._apply_output_naming_to_workflow(node, workflow, start_frame)
        except Exception:
            pass

        self.update_progress(node, 50, "Executing interpolation...")

        # Execute workflow
        result = self._execute_workflow(node, workflow)
        if not result:
            self.update_status(node, "Interpolation workflow failed", True)
            return

        self.update_progress(node, 90, "Processing results...")

        # Process all output files (interpolation typically generates multiple frames)
        self._process_interpolation_results(node, result, start_frame, end_frame)

        self.update_progress(node, 100, "Interpolation complete")
        self.update_status(node, f"Interpolation {start_frame}-{end_frame} complete")

    def _process_interpolation_results(self, node: nuke.Node, result: Dict, start_frame: int, end_frame: int):
        """Process and save all interpolation result frames."""
        if not result or 'outputs' not in result:
            self.update_status(node, "No outputs in interpolation result", True)
            return

        # Collect all output files
        file_entries = []
        for node_id, node_outputs in result['outputs'].items():
            if isinstance(node_outputs, dict):
                for key in ('images', 'videos', 'gifs', 'files'):
                    if key in node_outputs and isinstance(node_outputs[key], list):
                        for info in node_outputs[key]:
                            if isinstance(info, dict) and 'filename' in info:
                                file_entries.append(info)

        if not file_entries:
            self.update_status(node, "No output frames from interpolation", True)
            return

        connector = self.get_connector(node)
        frames_processed: List[int] = []
        output_files: List[str] = []

        # Download and save each frame using custom filename pattern
        for idx, file_info in enumerate(file_entries):
            filename = file_info.get('filename')
            subfolder = file_info.get('subfolder', '')
            folder_type = file_info.get('type', 'output')
            url = file_info.get('url') or file_info.get('path')

            if filename or url:
                file_data = connector.download_image(filename, subfolder, folder_type) if filename else None
                if not file_data and url:
                    file_data = connector.download_by_url(url)
                if file_data:
                    name_for_ext = filename or os.path.basename(str(url).split('?', 1)[0])
                    base, ext = os.path.splitext(name_for_ext)
                    if not ext:
                        ext = '.png'
                    # Name frames sequentially starting from start_frame
                    frame_num = start_frame + idx
                    dest_path = self._get_full_output_path(node, frame_num, ext)

                    if not dest_path:
                        continue

                    try:
                        with open(dest_path, 'wb') as f:
                            f.write(file_data)
                        frames_processed.append(frame_num)
                        output_files.append(dest_path)
                    except Exception as e:
                        print(f"[ComfyUI] Error saving interpolated frame: {e}")

        # Save version metadata and increment version
        if frames_processed:
            self._save_version_metadata(node, frames_processed, output_files)
            self._increment_version(node)

        # Import the first result as preview (without saving metadata again)
        if file_entries:
            self._process_results(node, result, start_frame,
                                save_metadata=False, increment_version=False)

    def _process_video(self, node: nuke.Node, start_frame: int, end_frame: int):
        """Process as video generation.

        Similar to interpolation but optimized for video generation workflows
        that output video files (mp4, etc.) rather than image sequences.
        """
        # Check if script is saved first
        output_dir = self._get_script_output_directory()
        if not output_dir:
            self.update_status(node, "Please save your Nuke script first", True)
            return

        workflow_name = node['workflow_name'].value()
        workflow_manager = self.get_workflow_manager(node)

        # Get connected inputs
        sources = self._get_connected_inputs(node)

        image_converter = self.get_image_converter(node)
        input_format = node['input_format'].value().lower()
        input_colorspace = node['input_colorspace'].value()

        input_paths: List[str] = []
        mask_paths: List[Optional[str]] = []

        # For video generation, we may need to send multiple frames or just conditioning frames
        # Check if workflow requires images
        needs_image = workflow_manager.workflow_requires_image(workflow_name) if workflow_name else False

        if needs_image and sources:
            self.update_progress(node, 10, "Converting input frames...")

            # Convert first frame as primary input (many video workflows use single image)
            try:
                p = nuke.executeInMainThreadWithResult(
                    lambda: image_converter.nuke_to_comfy_image(sources[0], start_frame, input_format, input_colorspace)
                )
            except Exception:
                p = None

            if p:
                input_paths.append(p)

            if node['send_alpha'].value() and sources:
                try:
                    m = nuke.executeInMainThreadWithResult(
                        lambda: image_converter.extract_alpha_mask(sources[0], start_frame)
                    )
                except Exception:
                    m = None
                mask_paths.append(m)

        self.update_progress(node, 30, "Preparing video workflow...")

        # Prepare workflow with parameters
        workflow = self._prepare_workflow(node, input_paths, mask_paths, start_frame)
        if not workflow:
            self.update_status(node, "Failed to prepare video workflow", True)
            return

        self.update_progress(node, 40, "Executing video generation...")

        # Execute workflow
        result = self._execute_workflow(node, workflow)
        if not result:
            self.update_status(node, "Video generation failed", True)
            return

        self.update_progress(node, 90, "Processing video result...")

        # Process video result - look for video files specifically
        self._process_video_results(node, result)

        self.update_progress(node, 100, "Video generation complete")
        self.update_status(node, "Video generation complete")

    def _process_video_results(self, node: nuke.Node, result: Dict):
        """Process and save video generation results."""
        if not result or 'outputs' not in result:
            self.update_status(node, "No outputs in video result", True)
            return

        # Collect all output files, prioritizing videos
        file_entries = []
        for node_id, node_outputs in result['outputs'].items():
            if isinstance(node_outputs, dict):
                # Check for videos first
                for key in ('videos', 'gifs', 'images', 'files'):
                    if key in node_outputs and isinstance(node_outputs[key], list):
                        for info in node_outputs[key]:
                            if isinstance(info, dict) and 'filename' in info:
                                file_entries.append(info)

        if not file_entries:
            self.update_status(node, "No output files from video generation", True)
            return

        connector = self.get_connector(node)
        output_files: List[str] = []

        # Download and save each output file using custom filename pattern
        for file_info in file_entries:
            filename = file_info.get('filename')
            subfolder = file_info.get('subfolder', '')
            folder_type = file_info.get('type', 'output')
            url = file_info.get('url') or file_info.get('path')

            if filename or url:
                file_data = connector.download_image(filename, subfolder, folder_type) if filename else None
                if not file_data and url:
                    file_data = connector.download_by_url(url)
                if file_data:
                    name_for_ext = filename or os.path.basename(str(url).split('?', 1)[0])
                    base, ext = os.path.splitext(name_for_ext)
                    if not ext:
                        ext = '.mp4'  # Default to mp4 for video

                    # Use frame 0 for video (single file output)
                    dest_path = self._get_full_output_path(node, 0, ext)
                    if not dest_path:
                        self.update_status(node, "Please save your Nuke script first", True)
                        return

                    try:
                        with open(dest_path, 'wb') as f:
                            f.write(file_data)
                        output_files.append(dest_path)

                        # Update node with result path
                        version = node['version'].value() if node.knob('version') else 1
                        def _update_result():
                            node['result_path'].setValue(dest_path.replace('\\', '/'))
                            result_info = f"Video: {os.path.basename(dest_path)}\n"
                            result_info += f"Version: {version}\n"
                            result_info += f"Format: {ext}\n"
                            result_info += f"Path: {dest_path}"
                            node['result_info'].setValue(result_info)

                            # Create an external Read node for the generated video so it appears in the nodegraph
                            try:
                                output_colorspace = node['output_colorspace'].value() if node.knob('output_colorspace') else 'sRGB'
                                nuke.root().begin()
                                image_converter = self.get_image_converter(node)
                                image_converter.comfy_to_nuke_image(dest_path, None, output_colorspace)
                            except Exception:
                                pass

                        nuke.executeInMainThread(_update_result)

                        self.update_status(node, f"Video saved: {os.path.basename(dest_path)}")

                    except Exception as e:
                        print(f"[ComfyUI] Error saving video: {e}")
                        self.update_status(node, f"Error saving video: {e}", True)

        # Save version metadata and increment version
        if output_files:
            self._save_version_metadata(node, [0], output_files)
            self._increment_version(node)

    @staticmethod
    def load_parameters_callback(node: nuke.Node):
        """Callback for load parameters button"""
        try:
            instance = ComfyUIProcessNode()
            instance.load_parameters(node)
        except Exception as e:
            print(f"[ComfyUI] Error loading parameters: {str(e)}")

    @staticmethod
    def process_callback(node: nuke.Node):
        """Callback for process button"""
        try:
            instance = ComfyUIProcessNode()
            instance.process_current_frame(node)
        except Exception as e:
            print(f"[ComfyUI] Error starting process: {str(e)}")

    @staticmethod
    def process_range_callback(node: nuke.Node):
        """Callback for process range button"""
        try:
            instance = ComfyUIProcessNode()
            instance.process_frame_range(node)
        except Exception as e:
            print(f"[ComfyUI] Error starting range process: {str(e)}")

    @staticmethod
    def stop_callback(node: nuke.Node):
        """Callback for stop button"""
        try:
            instance = ComfyUIProcessNode()
            instance.stop_processing(node)
        except Exception as e:
            print(f"[ComfyUI] Error stopping process: {str(e)}")

    @staticmethod
    def knob_changed_callback(node: nuke.Node):
        """Handle knob changes"""
        try:
            knob = nuke.thisKnob()
            if not knob:
                return

            instance = ComfyUIProcessNode()

            if knob.name() == 'workflow_dir':
                instance.refresh_workflows(node)
            elif knob.name() == 'workflow_name':
                # Auto-load parameters when workflow changes
                if node['workflow_name'].value():
                    instance.load_parameters(node)

        except Exception as e:
            print(f"Error in knob changed callback: {str(e)}")
