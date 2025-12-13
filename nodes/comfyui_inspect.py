"""
ComfyUI Inspect Node

Debugging and inspection node for:
- Visualizing workflow outputs and intermediate results
- Displaying JSON data and API responses
- Monitoring ComfyUI server status and queue
- Analyzing workflow structure and parameters
"""

import nuke
import nukescripts
import json
import os
from typing import Dict, List, Optional, Any
from .base_node import BaseComfyUINode


class ComfyUIInspectNode(BaseComfyUINode):
    """Inspection and debugging node for ComfyUI integration"""
    
    def __init__(self):
        super().__init__("ComfyUI_Inspect")
        
    @classmethod
    def create_node(cls) -> nuke.Node:
        """Create a new ComfyUI Inspect node"""
        # Create group node
        node = nuke.createNode('Group', inpanel=False)
        node.setName('ComfyUI_Inspect')
        
        # Create instance and setup
        instance = cls()
        instance.setup_inspect_knobs(node)
        
        # Store instance reference in node
        node.addKnob(nuke.Text_Knob('instance_id', '', str(id(instance))))
        
        return node
    
    def setup_inspect_knobs(self, node: nuke.Node):
        """Setup inspect-specific knobs"""
        # Add base knobs first
        self.setup_base_knobs(node)
        
        # Inspection mode
        inspect_tab = nuke.Tab_Knob('inspect_tab', 'Inspect')
        node.addKnob(inspect_tab)
        
        mode_knob = nuke.Enumeration_Knob('inspect_mode', 'Mode', 
                                         ['Server Status', 'Queue Status', 'Workflow Analysis', 'History', 'Object Info'])
        mode_knob.setTooltip('Select what to inspect')
        node.addKnob(mode_knob)
        
        refresh_knob = nuke.PyScript_Knob('refresh', 'Refresh')
        refresh_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.refresh_callback(nuke.thisNode())')
        node.addKnob(refresh_knob)
        
        auto_refresh_knob = nuke.Boolean_Knob('auto_refresh', 'Auto Refresh', False)
        auto_refresh_knob.setTooltip('Automatically refresh data every few seconds')
        node.addKnob(auto_refresh_knob)
        
        # Data display
        data_tab = nuke.Tab_Knob('data_tab', 'Data')
        node.addKnob(data_tab)
        
        raw_data_knob = nuke.Multiline_Eval_String_Knob('raw_data', 'Raw Data')
        raw_data_knob.setEnabled(False)
        raw_data_knob.setFlag(nuke.STARTLINE)
        node.addKnob(raw_data_knob)
        
        formatted_data_knob = nuke.Multiline_Eval_String_Knob('formatted_data', 'Formatted Data')
        formatted_data_knob.setEnabled(False)
        formatted_data_knob.setFlag(nuke.STARTLINE)
        node.addKnob(formatted_data_knob)
        
        # Workflow analysis
        workflow_tab = nuke.Tab_Knob('workflow_tab', 'Workflow')
        node.addKnob(workflow_tab)
        
        workflow_file_knob = nuke.File_Knob('workflow_file', 'Workflow File')
        workflow_file_knob.setTooltip('Select workflow file to analyze')
        node.addKnob(workflow_file_knob)
        
        analyze_workflow_knob = nuke.PyScript_Knob('analyze_workflow', 'Analyze Workflow')
        analyze_workflow_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.analyze_workflow_callback(nuke.thisNode())')
        node.addKnob(analyze_workflow_knob)
        
        workflow_info_knob = nuke.Multiline_Eval_String_Knob('workflow_analysis', 'Workflow Analysis')
        workflow_info_knob.setEnabled(False)
        workflow_info_knob.setFlag(nuke.STARTLINE)
        node.addKnob(workflow_info_knob)
        
        # History inspection
        history_tab = nuke.Tab_Knob('history_tab', 'History')
        node.addKnob(history_tab)
        
        prompt_id_knob = nuke.String_Knob('prompt_id', 'Prompt ID')
        prompt_id_knob.setTooltip('Enter specific prompt ID to inspect')
        node.addKnob(prompt_id_knob)
        
        get_history_knob = nuke.PyScript_Knob('get_history', 'Get History')
        get_history_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.get_history_callback(nuke.thisNode())')
        node.addKnob(get_history_knob)
        
        history_data_knob = nuke.Multiline_Eval_String_Knob('history_data', 'History Data')
        history_data_knob.setEnabled(False)
        history_data_knob.setFlag(nuke.STARTLINE)
        node.addKnob(history_data_knob)
        
        # Export/Import
        export_tab = nuke.Tab_Knob('export_tab', 'Export')
        node.addKnob(export_tab)
        
        export_path_knob = nuke.File_Knob('export_path', 'Export Path')
        export_path_knob.setTooltip('Path to save exported data')
        node.addKnob(export_path_knob)
        
        export_data_knob = nuke.PyScript_Knob('export_data', 'Export Data')
        export_data_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.export_data_callback(nuke.thisNode())')
        node.addKnob(export_data_knob)
        
        # Setup knob changed callback
        node.addKnob(nuke.PyScript_Knob('knobChanged', '', 
                     'ComfyUIInspectNode.knob_changed_callback(nuke.thisNode())'))

        # Append ComfyUI tab LAST (includes Debug Mode)
        try:
            self.add_comfyui_knobs_last(node)
        except Exception:
            pass
        
        # Initial refresh
        self.refresh_data(node)
    
    def refresh_data(self, node: nuke.Node):
        """Refresh data based on current mode"""
        try:
            mode = node['inspect_mode'].value()
            
            if mode == 'Server Status':
                self.inspect_server_status(node)
            elif mode == 'Queue Status':
                self.inspect_queue_status(node)
            elif mode == 'Workflow Analysis':
                self.analyze_current_workflow(node)
            elif mode == 'History':
                self.inspect_history(node)
            elif mode == 'Object Info':
                self.inspect_object_info(node)
                
        except Exception as e:
            self.update_status(node, f"Error refreshing data: {str(e)}", True)
    
    def inspect_server_status(self, node: nuke.Node):
        """Inspect ComfyUI server status"""
        try:
            connector = self.get_connector(node)
            
            # Test connection
            connected = connector.test_connection()
            
            # Get system stats
            system_stats = connector.get_system_stats()
            
            # Format data
            status_data = {
                'connected': connected,
                'server_url': connector.server_url,
                'system_stats': system_stats
            }
            
            # Display raw data
            raw_json = json.dumps(status_data, indent=2)
            node['raw_data'].setValue(raw_json)
            
            # Format for display
            formatted_lines = []
            formatted_lines.append(f"Connection: {'✓ Connected' if connected else '✗ Disconnected'}")
            formatted_lines.append(f"Server URL: {connector.server_url}")
            
            if system_stats:
                formatted_lines.append("\nSystem Information:")
                if 'system' in system_stats:
                    sys_info = system_stats['system']
                    formatted_lines.append(f"  OS: {sys_info.get('os', 'Unknown')}")
                    formatted_lines.append(f"  Python: {sys_info.get('python_version', 'Unknown')}")
                
                if 'devices' in system_stats:
                    formatted_lines.append("\nDevices:")
                    for device in system_stats['devices']:
                        name = device.get('name', 'Unknown')
                        device_type = device.get('type', 'Unknown')
                        formatted_lines.append(f"  {name} ({device_type})")
            
            node['formatted_data'].setValue('\n'.join(formatted_lines))
            self.update_status(node, "Server status updated")
            
        except Exception as e:
            self.update_status(node, f"Error inspecting server: {str(e)}", True)
    
    def inspect_queue_status(self, node: nuke.Node):
        """Inspect ComfyUI queue status"""
        try:
            connector = self.get_connector(node)
            queue_status = connector.get_queue_status()
            
            if queue_status:
                # Display raw data
                raw_json = json.dumps(queue_status, indent=2)
                node['raw_data'].setValue(raw_json)
                
                # Format for display
                running = queue_status.get('queue_running', [])
                pending = queue_status.get('queue_pending', [])
                
                formatted_lines = []
                formatted_lines.append(f"Running Tasks: {len(running)}")
                formatted_lines.append(f"Pending Tasks: {len(pending)}")
                
                if running:
                    formatted_lines.append("\nRunning:")
                    for i, task in enumerate(running):
                        prompt_id = task[1] if len(task) > 1 else "Unknown"
                        formatted_lines.append(f"  {i+1}. {prompt_id}")
                
                if pending:
                    formatted_lines.append("\nPending:")
                    for i, task in enumerate(pending):
                        prompt_id = task[1] if len(task) > 1 else "Unknown"
                        formatted_lines.append(f"  {i+1}. {prompt_id}")
                
                node['formatted_data'].setValue('\n'.join(formatted_lines))
                self.update_status(node, "Queue status updated")
            else:
                node['raw_data'].setValue("No queue data available")
                node['formatted_data'].setValue("No queue data available")
                self.update_status(node, "No queue data available")
                
        except Exception as e:
            self.update_status(node, f"Error inspecting queue: {str(e)}", True)
    
    def analyze_current_workflow(self, node: nuke.Node):
        """Analyze currently selected workflow"""
        try:
            workflow_file = node['workflow_file'].value()
            if not workflow_file or not os.path.exists(workflow_file):
                node['workflow_analysis'].setValue("No workflow file selected or file not found")
                return
            
            # Load workflow
            with open(workflow_file, 'r', encoding='utf-8') as f:
                workflow = json.load(f)
            
            # Analyze workflow
            analysis = self.analyze_workflow_structure(workflow)
            
            # Display raw data
            raw_json = json.dumps(workflow, indent=2)
            node['raw_data'].setValue(raw_json)
            
            # Display analysis
            node['workflow_analysis'].setValue(analysis)
            self.update_status(node, f"Analyzed workflow: {os.path.basename(workflow_file)}")
            
        except Exception as e:
            self.update_status(node, f"Error analyzing workflow: {str(e)}", True)
    
    def analyze_workflow_structure(self, workflow: Dict) -> str:
        """Analyze workflow structure and return formatted analysis"""
        analysis_lines = []
        
        # Basic statistics
        total_nodes = len(workflow)
        analysis_lines.append(f"Total Nodes: {total_nodes}")
        
        # Node type analysis
        node_types = {}
        connections = {}
        
        for node_id, node_data in workflow.items():
            if isinstance(node_data, dict):
                class_type = node_data.get('class_type', 'Unknown')
                node_types[class_type] = node_types.get(class_type, 0) + 1
                
                # Analyze connections
                inputs = node_data.get('inputs', {})
                for input_name, input_value in inputs.items():
                    if isinstance(input_value, list) and len(input_value) == 2:
                        # This is a connection [node_id, output_index]
                        source_node = input_value[0]
                        if source_node not in connections:
                            connections[source_node] = []
                        connections[source_node].append(node_id)
        
        # Display node types
        analysis_lines.append(f"\nNode Types ({len(node_types)}):")
        for class_type, count in sorted(node_types.items()):
            analysis_lines.append(f"  {class_type}: {count}")
        
        # Find input/output nodes
        input_nodes = []
        output_nodes = []
        
        for node_id, node_data in workflow.items():
            if isinstance(node_data, dict):
                class_type = node_data.get('class_type', '')
                if any(keyword in class_type.lower() for keyword in ['load', 'input']):
                    input_nodes.append(f"{node_id} ({class_type})")
                elif any(keyword in class_type.lower() for keyword in ['save', 'output', 'preview']):
                    output_nodes.append(f"{node_id} ({class_type})")
        
        if input_nodes:
            analysis_lines.append(f"\nInput Nodes ({len(input_nodes)}):")
            for node in input_nodes:
                analysis_lines.append(f"  {node}")
        
        if output_nodes:
            analysis_lines.append(f"\nOutput Nodes ({len(output_nodes)}):")
            for node in output_nodes:
                analysis_lines.append(f"  {node}")
        
        # Connection analysis
        analysis_lines.append(f"\nConnections:")
        analysis_lines.append(f"  Total connections: {sum(len(conns) for conns in connections.values())}")
        analysis_lines.append(f"  Nodes with outputs: {len(connections)}")
        
        return '\n'.join(analysis_lines)

    def inspect_history(self, node: nuke.Node):
        """Inspect execution history"""
        try:
            connector = self.get_connector(node)
            prompt_id = node['prompt_id'].value()

            if prompt_id:
                # Get specific prompt history
                history = connector.get_history(prompt_id)
            else:
                # Get all history
                history = connector.get_history()

            if history:
                # Display raw data
                raw_json = json.dumps(history, indent=2)
                node['raw_data'].setValue(raw_json)

                # Format for display
                formatted_lines = []

                if prompt_id and prompt_id in history:
                    # Single prompt analysis
                    prompt_data = history[prompt_id]
                    formatted_lines.append(f"Prompt ID: {prompt_id}")

                    if 'status' in prompt_data:
                        status = prompt_data['status']
                        formatted_lines.append(f"Status: {status.get('status_str', 'Unknown')}")
                        if 'completed' in status:
                            formatted_lines.append(f"Completed: {status['completed']}")

                    if 'outputs' in prompt_data:
                        outputs = prompt_data['outputs']
                        formatted_lines.append(f"\nOutputs ({len(outputs)} nodes):")
                        for node_id, output_data in outputs.items():
                            if 'images' in output_data:
                                image_count = len(output_data['images'])
                                formatted_lines.append(f"  {node_id}: {image_count} images")

                else:
                    # Multiple prompts summary
                    formatted_lines.append(f"Total History Entries: {len(history)}")

                    # Show recent entries
                    recent_entries = list(history.keys())[-10:]  # Last 10
                    formatted_lines.append(f"\nRecent Entries:")
                    for entry_id in recent_entries:
                        entry_data = history[entry_id]
                        status = "Unknown"
                        if 'status' in entry_data:
                            status = entry_data['status'].get('status_str', 'Unknown')
                        formatted_lines.append(f"  {entry_id[:8]}... - {status}")

                node['history_data'].setValue('\n'.join(formatted_lines))
                self.update_status(node, "History data updated")
            else:
                node['raw_data'].setValue("No history data available")
                node['history_data'].setValue("No history data available")
                self.update_status(node, "No history data available")

        except Exception as e:
            self.update_status(node, f"Error inspecting history: {str(e)}", True)

    def inspect_object_info(self, node: nuke.Node):
        """Inspect ComfyUI object information"""
        try:
            connector = self.get_connector(node)
            object_info = connector.get_object_info()

            if object_info:
                # Display raw data
                raw_json = json.dumps(object_info, indent=2)
                node['raw_data'].setValue(raw_json)

                # Format for display
                formatted_lines = []
                formatted_lines.append(f"Available Node Types: {len(object_info)}")

                # Categorize nodes
                categories = {}
                for node_type, node_info in object_info.items():
                    category = node_info.get('category', 'Unknown')
                    if category not in categories:
                        categories[category] = []
                    categories[category].append(node_type)

                formatted_lines.append(f"\nCategories ({len(categories)}):")
                for category, nodes in sorted(categories.items()):
                    formatted_lines.append(f"  {category}: {len(nodes)} nodes")

                # Show some example nodes
                formatted_lines.append(f"\nExample Nodes:")
                for i, (node_type, node_info) in enumerate(list(object_info.items())[:10]):
                    display_name = node_info.get('display_name', node_type)
                    category = node_info.get('category', 'Unknown')
                    formatted_lines.append(f"  {display_name} ({category})")

                node['formatted_data'].setValue('\n'.join(formatted_lines))
                self.update_status(node, "Object info updated")
            else:
                node['raw_data'].setValue("No object info available")
                node['formatted_data'].setValue("No object info available")
                self.update_status(node, "No object info available")

        except Exception as e:
            self.update_status(node, f"Error inspecting object info: {str(e)}", True)

    def export_data(self, node: nuke.Node):
        """Export current data to file"""
        try:
            export_path = node['export_path'].value()
            if not export_path:
                print("[ComfyUI] Please specify an export path")
                return

            # Get current raw data
            raw_data = node['raw_data'].value()
            if not raw_data:
                print("[ComfyUI] No data to export")
                return

            # Write to file
            with open(export_path, 'w', encoding='utf-8') as f:
                f.write(raw_data)

            self.update_status(node, f"Data exported to: {export_path}")
            print(f"[ComfyUI] Data exported successfully to: {export_path}")

        except Exception as e:
            self.update_status(node, f"Error exporting data: {str(e)}", True)
            print(f"[ComfyUI] Error exporting data: {str(e)}")

    @staticmethod
    def refresh_callback(node: nuke.Node):
        """Callback for refresh button"""
        try:
            instance = ComfyUIInspectNode()
            instance.refresh_data(node)
        except Exception as e:
            print(f"[ComfyUI] Error refreshing data: {str(e)}")

    @staticmethod
    def analyze_workflow_callback(node: nuke.Node):
        """Callback for analyze workflow button"""
        try:
            instance = ComfyUIInspectNode()
            instance.analyze_current_workflow(node)
        except Exception as e:
            print(f"[ComfyUI] Error analyzing workflow: {str(e)}")

    @staticmethod
    def get_history_callback(node: nuke.Node):
        """Callback for get history button"""
        try:
            instance = ComfyUIInspectNode()
            instance.inspect_history(node)
        except Exception as e:
            print(f"[ComfyUI] Error getting history: {str(e)}")

    @staticmethod
    def export_data_callback(node: nuke.Node):
        """Callback for export data button"""
        try:
            instance = ComfyUIInspectNode()
            instance.export_data(node)
        except Exception as e:
            print(f"[ComfyUI] Error exporting data: {str(e)}")

    @staticmethod
    def knob_changed_callback(node: nuke.Node):
        """Handle knob changes"""
        try:
            knob = nuke.thisKnob()
            if not knob:
                return

            instance = ComfyUIInspectNode()

            if knob.name() == 'inspect_mode':
                instance.refresh_data(node)
            elif knob.name() == 'workflow_file':
                if node['workflow_file'].value():
                    instance.analyze_current_workflow(node)

        except Exception as e:
            print(f"Error in knob changed callback: {str(e)}")
