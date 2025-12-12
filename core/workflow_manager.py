"""
ComfyUI Workflow Manager

Handles loading, parsing, and managing ComfyUI workflows including:
- Workflow file discovery and loading
- Parameter extraction and validation
- Dynamic UI generation for workflow parameters
- Workflow execution preparation
"""

import json
import os
import glob
from typing import Dict, List, Optional, Any, Tuple
import nuke


class WorkflowManager:
    """Manages ComfyUI workflows and their parameters"""

    def __init__(self, workflow_directory: str = None):
        """
        Initialize workflow manager

        Args:
            workflow_directory: Directory containing workflow files
        """
        self.workflow_directory = workflow_directory or self._get_default_workflow_dir()
        self.workflows = {}
        self.workflow_parameters = {}

    def _get_default_workflow_dir(self) -> str:
        """Get default workflow directory"""
        # Try to find ComfyUI installation
        possible_paths = [
            os.path.expanduser("~/ComfyUI/workflows"),
            os.path.expanduser("~/Documents/ComfyUI/workflows"),
            "./workflows",
            "../ComfyUI/workflows"
        ]

        for path in possible_paths:
            if os.path.exists(path):
                return path

        # Create local workflows directory if none found
        local_dir = os.path.join(os.path.dirname(__file__), "..", "workflows")
        os.makedirs(local_dir, exist_ok=True)
        return local_dir

    def scan_workflows(self) -> List[str]:
        """
        Scan workflow directory for available workflows

        Returns:
            List of workflow names (without extensions)
        """
        if not os.path.exists(self.workflow_directory):
            print(f"Workflow directory not found: {self.workflow_directory}")
            return []

        workflow_files = []
        patterns = ["*.json", "*.workflow"]

        for pattern in patterns:
            files = glob.glob(os.path.join(self.workflow_directory, pattern))
            workflow_files.extend(files)

        # Extract workflow names without extensions
        workflow_names = []
        for file_path in workflow_files:
            name = os.path.splitext(os.path.basename(file_path))[0]
            workflow_names.append(name)

        return sorted(list(set(workflow_names)))
    def _normalize_workflow(self, data: Any) -> Dict[str, Any]:
        """
        Normalize various workflow JSON shapes to a dict of node_id -> node_info.
        Accepts several shapes:
        - {"workflow": {...}}
        - {"nodes": [ {...}, ... ]}
        - [ {...}, ... ]
        - native dict: { "<id>": {node}, ... }
        """
        # Nodes to ignore (UI-only / not executable)
        skip_types = {"MarkdownNote", "Note", "Markdown"}
        # Unwrap 'workflow' container
        if isinstance(data, dict) and 'workflow' in data and isinstance(data['workflow'], (dict, list)):
            data = data['workflow']

        # If list of nodes, convert to dict by id or index
        if isinstance(data, list):
            as_dict: Dict[str, Any] = {}
            for idx, item in enumerate(data):
                if not isinstance(item, dict):
                    continue
                # Prefer numeric IDs to match LiteGraph link references; fallback to index
                _raw_id = item.get('id', idx)
                try:
                    _num_id = int(_raw_id) if isinstance(_raw_id, (int, str)) and str(_raw_id).isdigit() else int(idx)
                except Exception:
                    _num_id = int(idx)
                node_id = str(_num_id)
                class_type = item.get('class_type') or item.get('type') or ''
                if class_type in skip_types:
                    continue
                # Build inputs map from LiteGraph-style inputs + widgets_values
                inputs_map: Dict[str, Any] = {}
                raw_values = item.get('widgets_values', [])
                # Case A: widgets_values is a list (most nodes)
                if isinstance(raw_values, list):
                    values = raw_values
                    v_i = 0
                    def _norm_type(expected) -> str:
                        if isinstance(expected, str):
                            return expected.upper()
                        if isinstance(expected, (list, tuple)):
                            for e in expected:
                                if isinstance(e, str):
                                    return e.upper()
                        return ''
                    def _matches(expected, val: Any) -> bool:
                        t = _norm_type(expected)
                        if t == 'INT':
                            return isinstance(val, int) and not isinstance(val, bool)
                        if t == 'FLOAT':
                            return isinstance(val, (float, int)) and not isinstance(val, bool)
                        if t in ('STRING', 'COMBO'):
                            return isinstance(val, str)
                        if t in ('BOOL', 'BOOLEAN'):
                            return isinstance(val, bool)
                        return True
                    for inp in item.get('inputs', []) or []:
                        if not isinstance(inp, dict):
                            continue
                        name = inp.get('name')
                        has_widget = isinstance(inp.get('widget'), dict)
                        linked = inp.get('link') is not None
                        if not name or not has_widget or linked:
                            continue
                        expected = inp.get('type', '')
                        while v_i < len(values) and not _matches(expected, values[v_i]):
                            v_i += 1
                        if v_i < len(values):
                            inputs_map[name] = values[v_i]
                            v_i += 1
                # Case B: widgets_values is a dict (some nodes e.g., VHS_VideoCombine)
                elif isinstance(raw_values, dict):
                    values_dict = raw_values
                    for inp in item.get('inputs', []) or []:
                        if not isinstance(inp, dict):
                            continue
                        name = inp.get('name')
                        has_widget = isinstance(inp.get('widget'), dict)
                        linked = inp.get('link') is not None
                        if not name or not has_widget or linked:
                            continue
                        if name in values_dict:
                            inputs_map[name] = values_dict[name]
                # else: unknown shape, leave inputs_map empty
                as_dict[node_id] = {
                    'class_type': class_type,
                    'inputs': inputs_map,
                    'title': item.get('title')
                }
            return as_dict

        # If dict with 'nodes' key as list (LiteGraph) and optional 'links'
        if isinstance(data, dict) and isinstance(data.get('nodes'), list):
            nodes_list = data.get('nodes') or []
            links_list = data.get('links') or []
            # Include UE front-end virtual links as real links so server gets proper connections
            try:
                extra = data.get('extra') or {}
                ue_links = extra.get('ue_links') or []
                # Determine current max link id to allocate new ones
                cur_max_lid = 0
                for l in links_list:
                    if isinstance(l, list) and len(l) >= 1:
                        try:
                            cur_max_lid = max(cur_max_lid, int(l[0]))
                        except Exception:
                            pass
                for i, uel in enumerate(ue_links):
                    if not isinstance(uel, dict):
                        continue
                    try:
                        src = int(uel.get('upstream')) if isinstance(uel.get('upstream'), (int, str)) and str(uel.get('upstream')).lstrip('-').isdigit() else None
                        dst = int(uel.get('downstream')) if isinstance(uel.get('downstream'), (int, str)) and str(uel.get('downstream')).lstrip('-').isdigit() else None
                        src_slot = int(uel.get('upstream_slot') or 0)
                        dst_slot = int(uel.get('downstream_slot') or 0)
                        ltype = uel.get('type') or ''
                        if src is not None and dst is not None:
                            cur_max_lid += 1
                            links_list.append([cur_max_lid, src, src_slot, dst, dst_slot, ltype])
                    except Exception:
                        continue
            except Exception:
                pass
            # Flatten LiteGraph subgraphs (definitions.subgraphs) by inlining their nodes
            try:
                defs = (((data.get('definitions') or {}).get('subgraphs')) or []) if isinstance(data.get('definitions'), dict) else []
                subgraph_defs = {sg.get('id'): sg for sg in defs if isinstance(sg, dict) and sg.get('id')}
                if subgraph_defs:
                    # Compute max ids to allocate new ones for inlined nodes/links
                    max_node_id = 0
                    for n in nodes_list:
                        try:
                            max_node_id = max(max_node_id, int(n.get('id')))
                        except Exception:
                            continue
                    max_link_id = 0
                    for l in links_list:
                        if isinstance(l, list) and len(l) >= 1:
                            try:
                                max_link_id = max(max_link_id, int(l[0]))
                            except Exception:
                                continue
                    new_nodes: List[Dict[str, Any]] = []
                    new_links: List[list] = [list(l) for l in links_list]
                    # For each node, inline if it's a subgraph instance
                    for n in nodes_list:
                        ntype = n.get('type') or n.get('class_type')
                        sg = subgraph_defs.get(ntype)
                        if not sg:
                            new_nodes.append(n)
                            continue
                        # Inline this subgraph: remap internal node ids and links
                        id_map: Dict[int, int] = {}
                        # Prepare mapping for internal links (old->new)
                        link_id_map: Dict[int, int] = {}
                        # Copy internal nodes, assign new ids
                        for in_node in (sg.get('nodes') or []):
                            if not isinstance(in_node, dict):
                                continue
                            old_id = in_node.get('id')
                            if not isinstance(old_id, int):
                                continue
                            max_node_id += 1
                            id_map[old_id] = max_node_id
                            copied = json.loads(json.dumps(in_node))
                            copied['id'] = max_node_id
                            # inputs will be adjusted after link remap
                            new_nodes.append(copied)
                        # Map subgraph internal links
                        for ln in (sg.get('links') or []):
                            try:
                                old_lid = int(ln.get('id')) if isinstance(ln, dict) else None
                                origin_id = ln.get('origin_id')
                                origin_slot = ln.get('origin_slot')
                                target_id = ln.get('target_id')
                                target_slot = ln.get('target_slot')
                                if old_lid is None:
                                    continue
                                # Output links target_id == -20: record for boundary mapping; skip adding now
                                if isinstance(target_id, int) and target_id < 0:
                                    # Defer handling outputs
                                    link_id_map[old_lid] = -1
                                    continue
                                # Internal link: add remapped link to global links
                                max_link_id += 1
                                link_id_map[old_lid] = max_link_id
                                new_links.append([max_link_id, id_map.get(origin_id, origin_id), int(origin_slot or 0), id_map.get(target_id, target_id), int(target_slot or 0), ''])
                            except Exception:
                                continue
                        # Adjust inputs of copied internal nodes to use remapped link ids
                        for cn in new_nodes:
                            # Only adjust the nodes we just added (by id in id_map values)
                            try:
                                if cn.get('id') not in id_map.values():
                                    continue
                                for inp in (cn.get('inputs') or []):
                                    if isinstance(inp, dict) and inp.get('link') is not None:
                                        try:
                                            old = int(inp.get('link'))
                                            if old in link_id_map and link_id_map[old] != -1:
                                                inp['link'] = link_id_map[old]
                                        except Exception:
                                            continue
                            except Exception:
                                continue
                        # Build boundary mapping: subgraph output index -> (src_node_new_id, src_slot)
                        out_map: Dict[int, Tuple[int, int]] = {}
                        try:
                            outs = sg.get('outputs') or []
                            for out_index, out_desc in enumerate(outs):
                                # Each output has linkIds referencing sg.links entries
                                link_ids = (out_desc.get('linkIds') if isinstance(out_desc, dict) else None) or []
                                if not link_ids:
                                    continue
                                # Use the first link id to determine the internal producer
                                lid0 = link_ids[0]
                                # Find original internal link by id
                                for ln in (sg.get('links') or []):
                                    try:
                                        if int(ln.get('id')) == int(lid0):
                                            origin_id = ln.get('origin_id')
                                            origin_slot = int(ln.get('origin_slot') or 0)
                                            src_new = id_map.get(origin_id, None)
                                            if src_new is not None:
                                                out_map[out_index] = (src_new, origin_slot)
                                            break
                                    except Exception:
                                        continue
                        except Exception:
                            pass
                        # Rewire main links that originate from this subgraph node to the internal producer
                        try:
                            this_id = int(n.get('id'))
                            for L in new_links:
                                try:
                                    # L: [link_id, src_id, src_slot, dst_id, dst_slot, type]
                                    if len(L) >= 3 and int(L[1]) == this_id:
                                        src_slot = int(L[2])
                                        if src_slot in out_map:
                                            prod = out_map[src_slot]
                                            L[1] = prod[0]
                                            L[2] = prod[1]
                                except Exception:
                                    continue
                        except Exception:
                            pass
                    # Replace lists with flattened ones
                    nodes_list = new_nodes
                    links_list = new_links
            except Exception:
                # If anything goes wrong, fall back to original nodes/links (server may still accept)
                pass
            # Build mappings from links_list
            links_map: Dict[int, Tuple[int, int]] = {}
            dest_map: Dict[Tuple[int, int], Tuple[int, int]] = {}
            if isinstance(links_list, list):
                for link in links_list:
                    # Expected shape: [link_id, src_node_id, src_slot, dst_node_id, dst_slot, type]
                    if isinstance(link, list) and len(link) >= 5:
                        try:
                            lid = int(link[0])
                            src_id = int(link[1])
                            src_slot = int(link[2])
                            dst_id = int(link[3])
                            dst_slot = int(link[4])
                            links_map[lid] = (src_id, src_slot)
                            dest_map[(dst_id, dst_slot)] = (src_id, src_slot)
                        except Exception:
                            continue
            return self._normalize_litegraph_nodes(nodes_list, links_map, dest_map)
        # If dict already mapping ids -> node dicts, ensure each value is a dict
        if isinstance(data, dict):
            out: Dict[str, Any] = {}
            for k, v in data.items():
                if isinstance(v, dict):
                    out[str(k)] = v
            return out

        # Fallback empty dict if shape unrecognized
        return {}


    def _normalize_litegraph_nodes(self, nodes: List[Dict[str, Any]], links_map: Dict[int, Tuple[int, int]], dest_map: Optional[Dict[Tuple[int, int], Tuple[int, int]]] = None) -> Dict[str, Any]:
        """Normalize LiteGraph nodes list to ComfyUI prompt dict, preserving connections.
        links_map: link_id -> (src_node_id, src_slot)
        dest_map: (dst_node_id, dst_slot) -> (src_node_id, src_slot)
        """
        as_dict: Dict[str, Any] = {}
        for idx, item in enumerate(nodes):
            if not isinstance(item, dict):
                continue
            # Prefer numeric IDs to match LiteGraph link references; fallback to index
            _raw_id = item.get('id', idx)
            try:
                _num_id = int(_raw_id) if isinstance(_raw_id, (int, str)) and str(_raw_id).isdigit() else int(idx)
            except Exception:
                _num_id = int(idx)
            node_id = str(_num_id)
            class_type = item.get('class_type') or item.get('type') or ''
            if class_type in {"MarkdownNote", "Note", "Markdown"}:
                continue

            inputs_map: Dict[str, Any] = {}
            raw_values = item.get('widgets_values', [])
            # For list widgets_values, pair sequentially with widget-backed, unlinked inputs
            if isinstance(raw_values, list):
                v_i = 0
                values = raw_values
            else:
                values = raw_values if isinstance(raw_values, dict) else {}

            # First, map linked inputs using links_map
            for inp in (item.get('inputs') or []):
                if not isinstance(inp, dict):
                    continue
                name = inp.get('name')
                link_id = inp.get('link')
                if name and link_id is not None:
                    try:
                        src_id, src_slot = links_map.get(int(link_id), (None, None))
                        if src_id is not None:
                            inputs_map[name] = [str(src_id), int(src_slot)]
                    except Exception:
                        pass
            # Second, map UE synthetic links by destination slot when present
            try:
                n_int = int(node_id)
            except Exception:
                n_int = None
            if n_int is not None and dest_map:
                for slot_index, inp in enumerate(item.get('inputs') or []):
                    if not isinstance(inp, dict):
                        continue
                    name = inp.get('name')
                    if not name:
                        continue
                    if inp.get('link') is not None:
                        continue  # already mapped above
                    key = (n_int, int(slot_index))
                    if key in dest_map:
                        src_id, src_slot = dest_map[key]
                        inputs_map[name] = [str(src_id), int(src_slot)]
            # Then, fill widget-backed inputs from widgets_values, keeping sequence aligned
            for inp in (item.get('inputs') or []):
                if not isinstance(inp, dict):
                    continue
                name = inp.get('name')
                if not name:
                    continue
                has_widget = isinstance(inp.get('widget'), dict)
                if not has_widget:
                    continue
                # Normalize expected type (can be string or list in some workflows)
                def _norm_type(expected) -> str:
                    if isinstance(expected, str):
                        return expected.upper()
                    if isinstance(expected, (list, tuple)):
                        for e in expected:
                            if isinstance(e, str):
                                return e.upper()
                    return ''
                expected = _norm_type(inp.get('type'))
                # Case: dict widgets_values (by name)
                if isinstance(values, dict):
                    if name in values and name not in inputs_map and inp.get('link') is None:
                        inputs_map[name] = values[name]
                else:
                    # Case: list widgets_values; advance to a value matching expected type
                    def _matches(t: str, val: Any) -> bool:
                        if t == 'INT':
                            return isinstance(val, int) and not isinstance(val, bool)
                        if t == 'FLOAT':
                            return isinstance(val, (float, int)) and not isinstance(val, bool)
                        if t in ('STRING', 'COMBO'):
                            return isinstance(val, str)
                        if t in ('BOOL', 'BOOLEAN'):
                            return isinstance(val, bool)
                        return True
                    while v_i < len(values) and not _matches(expected, values[v_i]):
                        v_i += 1
                    if v_i < len(values):
                        if inp.get('link') is not None:
                            # consume value to keep alignment, but do not assign
                            v_i += 1
                        else:
                            if name not in inputs_map:
                                inputs_map[name] = values[v_i]
                            v_i += 1

            as_dict[node_id] = {
                'class_type': class_type,
                'inputs': inputs_map,
                'title': item.get('title')
            }
        return as_dict



    def load_workflow(self, workflow_name: str) -> Optional[Dict]:
        """
        Load a workflow by name and normalize its structure to a node-id -> node dict.

        Args:
            workflow_name: Name of the workflow (without extension)

        Returns:
            Normalized workflow dictionary or None if not found
        """
        extensions = ['.json', '.workflow']
        for ext in extensions:
            file_path = os.path.join(self.workflow_directory, f"{workflow_name}{ext}")
            if os.path.exists(file_path):
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    workflow = self._normalize_workflow(data)
                    self.workflows[workflow_name] = workflow
                    self.workflow_parameters[workflow_name] = self._extract_parameters(workflow) if isinstance(workflow, dict) else {}
                    return workflow
                except Exception as e:
                    print(f"Error loading workflow {workflow_name}: {e}")
                    return None
        print(f"Workflow not found: {workflow_name}")
        return None

    def get_workflow_parameters(self, workflow_name: str) -> Dict[str, Any]:
        """
        Get parameters for a workflow

        Args:
            workflow_name: Name of the workflow

        Returns:
            Dictionary of parameter definitions
        """
        if workflow_name not in self.workflow_parameters:
            self.load_workflow(workflow_name)

        return self.workflow_parameters.get(workflow_name, {})

    def _extract_parameters(self, workflow: Dict) -> Dict[str, Any]:
        """
        Extract configurable parameters from a workflow

        Args:
            workflow: ComfyUI workflow dictionary

        Returns:
            Dictionary of parameter definitions with metadata
        """
        parameters = {}
        if not isinstance(workflow, dict):
            return parameters

        # Determine roles (Positive/Negative) for CLIPTextEncode nodes by traversing consumers
        roles: Dict[str, str] = {}
        try:
            for d_id, d_data in workflow.items():
                if not isinstance(d_data, dict):
                    continue
                for inp_name, val in (d_data.get('inputs') or {}).items():
                    if isinstance(val, list) and len(val) >= 1:
                        src_id = str(val[0])
                        lname = str(inp_name).lower()
                        if lname == 'positive':
                            roles[src_id] = 'Positive'
                        elif lname == 'negative':
                            roles[src_id] = 'Negative'
        except Exception:
            pass

        # Traverse workflow nodes to find input parameters
        for node_id, node_data in workflow.items():
            if not isinstance(node_data, dict):
                continue

            class_type = node_data.get('class_type', '')
            inputs = node_data.get('inputs', {})

            # Extract common parameters based on node types
            if class_type in ['KSampler', 'KSamplerAdvanced']:
                self._extract_sampler_params(node_id, inputs, parameters)
            elif class_type in ['CLIPTextEncode']:
                self._extract_text_params(node_id, inputs, parameters, roles.get(node_id), node_data.get('title'))
            elif class_type in ['CheckpointLoaderSimple', 'CheckpointLoader']:
                self._extract_checkpoint_params(node_id, inputs, parameters)
            elif class_type in ['LoadImage', 'LoadImageMask']:
                self._extract_image_params(node_id, inputs, parameters)
            elif class_type in ['EmptyLatentImage']:
                self._extract_latent_params(node_id, inputs, parameters)

            # Extract any other configurable inputs
            self._extract_generic_params(node_id, class_type, inputs, parameters)

        return parameters

    def _extract_sampler_params(self, node_id: str, inputs: Dict, parameters: Dict):
        """Extract sampler-specific parameters"""
        param_mappings = {
            'seed': {'type': 'int', 'default': 42, 'min': 0, 'max': 2**32-1},
            'steps': {'type': 'int', 'default': 20, 'min': 1, 'max': 100},
            'cfg': {'type': 'float', 'default': 7.0, 'min': 0.0, 'max': 30.0},
            'sampler_name': {'type': 'enum', 'default': 'euler', 'options': ['euler', 'euler_ancestral', 'heun', 'dpm_2', 'dpm_2_ancestral', 'lms', 'dpm_fast', 'dpm_adaptive', 'dpmpp_2s_ancestral', 'dpmpp_sde', 'dpmpp_2m']},
            'scheduler': {'type': 'enum', 'default': 'normal', 'options': ['normal', 'karras', 'exponential', 'polyexponential', 'sgm_uniform']},
            'denoise': {'type': 'float', 'default': 1.0, 'min': 0.0, 'max': 1.0}
        }



        for param_name, param_def in param_mappings.items():
            if param_name in inputs:
                key = f"{node_id}_{param_name}"
                parameters[key] = {
                    'node_id': node_id,
                    'param_name': param_name,
                    'display_name': param_name.replace('_', ' ').title(),
                    'current_value': inputs[param_name],
                    **param_def
                }

    def _extract_text_params(self, node_id: str, inputs: Dict, parameters: Dict, role: Optional[str] = None, title: Optional[str] = None):
        """Extract text prompt parameters, labeling Positive/Negative when possible."""
        if 'text' in inputs:
            key = f"{node_id}_text"
            # Determine display name
            disp = 'Text Prompt'
            try:
                if role in ('Positive', 'Negative'):
                    disp = f"{role} Prompt"
                elif isinstance(title, str):
                    lt = title.lower()
                    if 'positive' in lt:
                        disp = 'Positive Prompt'
                    elif 'negative' in lt:
                        disp = 'Negative Prompt'
            except Exception:
                pass
            parameters[key] = {
                'node_id': node_id,
                'param_name': 'text',
                'display_name': disp,
                'type': 'string',
                'default': '',
                'current_value': inputs['text'],
                'multiline': True
            }

    def _extract_checkpoint_params(self, node_id: str, inputs: Dict, parameters: Dict):
        """Extract checkpoint/model parameters"""

        if 'ckpt_name' in inputs:
            key = f"{node_id}_ckpt_name"
            parameters[key] = {
                'node_id': node_id,
                'param_name': 'ckpt_name',
                'display_name': 'Checkpoint',
                'type': 'file',
                'default': '',
                'current_value': inputs['ckpt_name'],
                'file_filter': '*.safetensors *.ckpt *.pt'
            }

    def _extract_image_params(self, node_id: str, inputs: Dict, parameters: Dict):
        """Extract image input parameters"""
        if 'image' in inputs:
            key = f"{node_id}_image"
            parameters[key] = {
                'node_id': node_id,
                'param_name': 'image',
                'display_name': 'Input Image',
                'type': 'image',
                'default': '',
                'current_value': inputs['image']
            }

    def _extract_latent_params(self, node_id: str, inputs: Dict, parameters: Dict):
        """Extract latent image parameters"""
        param_mappings = {
            'width': {'type': 'int', 'default': 512, 'min': 64, 'max': 2048, 'step': 64},
            'height': {'type': 'int', 'default': 512, 'min': 64, 'max': 2048, 'step': 64},
            'batch_size': {'type': 'int', 'default': 1, 'min': 1, 'max': 16}
        }

        for param_name, param_def in param_mappings.items():
            if param_name in inputs:
                key = f"{node_id}_{param_name}"
                parameters[key] = {
                    'node_id': node_id,
                    'param_name': param_name,
                    'display_name': param_name.replace('_', ' ').title(),
                    'current_value': inputs[param_name],
                    **param_def
                }

    def _extract_generic_params(self, node_id: str, class_type: str, inputs: Dict, parameters: Dict):
        """Extract other configurable parameters"""
        # Skip complex inputs that are connections to other nodes
        for param_name, value in inputs.items():
            if isinstance(value, (str, int, float, bool)) and not param_name.startswith('_'):
                key = f"{node_id}_{param_name}"
                if key not in parameters:  # Don't override already processed params
                    param_type = 'string'
                    if isinstance(value, int):
                        param_type = 'int'
                    elif isinstance(value, float):
                        param_type = 'float'
                    elif isinstance(value, bool):
                        param_type = 'bool'

                    parameters[key] = {
                        'node_id': node_id,
                        'param_name': param_name,
                        'display_name': f"{class_type} {param_name}".replace('_', ' ').title(),
                        'type': param_type,
                        'current_value': value,
                        'default': value
                    }

    def apply_parameters(self, workflow_name: str, parameter_values: Dict[str, Any]) -> Optional[Dict]:
        """
        Apply parameter values to a workflow

        Args:
            workflow_name: Name of the workflow
            parameter_values: Dictionary of parameter values to apply

        Returns:
            Modified workflow or None if workflow not found
        """
        if workflow_name not in self.workflows:
            self.load_workflow(workflow_name)

        if workflow_name not in self.workflows:
            return None

        # Create a copy of the workflow
        workflow = json.loads(json.dumps(self.workflows[workflow_name]))

        # Apply parameter values (strict override semantics)
        for param_key, value in parameter_values.items():
            if param_key in self.workflow_parameters.get(workflow_name, {}):
                param_info = self.workflow_parameters[workflow_name][param_key]
                node_id = param_info['node_id']
                param_name = param_info['param_name']
                ptype = (param_info.get('type') or '').lower()

                # Coerce strings to plain str and strip trailing newlines/spaces
                if ptype == 'string' and not isinstance(value, str):
                    try:
                        value = str(value)
                    except Exception:
                        pass
                if isinstance(value, str):
                    value = value.replace('\r\n', '\n').replace('\r', '\n')
                    # Avoid accidental concatenations due to stray whitespace
                    # (we do not append original values; we always replace)
                    value = value.strip('\n')

                if node_id in workflow and 'inputs' in workflow[node_id]:
                    # Always replace the existing value; never append to it
                    workflow[node_id]['inputs'][param_name] = value

        return workflow
    def get_image_param_keys(self, workflow_name: str) -> List[str]:
        """Return parameter keys corresponding to image file inputs (e.g., LoadImage.image)."""
        params = self.get_workflow_parameters(workflow_name)
        keys: List[str] = []
        for k, info in params.items():
            if isinstance(info, dict) and info.get('type') in ('image',):
                keys.append(k)
        return keys

    def workflow_requires_image(self, workflow_name: str) -> bool:
        """Determine if the workflow has any explicit image file inputs."""
        return len(self.get_image_param_keys(workflow_name)) > 0


    def save_workflow(self, workflow_name: str, workflow: Dict) -> bool:
        """
        Save a workflow to file

        Args:
            workflow_name: Name for the workflow
            workflow: Workflow dictionary

        Returns:
            True if saved successfully
        """
        try:
            file_path = os.path.join(self.workflow_directory, f"{workflow_name}.json")
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(workflow, f, indent=2)
            return True
        except Exception as e:
            print(f"Error saving workflow {workflow_name}: {e}")
            return False
