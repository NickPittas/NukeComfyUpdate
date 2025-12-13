"""
ComfyUI Controller Node

Manages connection to ComfyUI server and provides workflow selection and monitoring.
This node serves as the central control point for ComfyUI integration.
"""

import nuke
import nukescripts
import json
import threading
import time
from typing import Dict, List, Optional
from .base_node import BaseComfyUINode

class ComfyUIControllerNode(BaseComfyUINode):
    """Controller node for managing ComfyUI connections and workflows"""
    
    def __init__(self):
        super().__init__("ComfyUI_Controller")
        self.monitoring_thread = None
        self.monitoring_active = False
        
    @classmethod
    def create_node(cls) -> nuke.Node:
        """Create a new ComfyUI Controller node"""
        # Create group node
        node = nuke.createNode('Group', inpanel=False)
        node.setName('ComfyUI_Controller')
        
        # Create instance and setup
        instance = cls()
        instance.setup_controller_knobs(node)
        
        # Store instance reference in node
        node.addKnob(nuke.Text_Knob('instance_id', '', str(id(instance))))
        
        return node
    
    def setup_controller_knobs(self, node: nuke.Node):
        """Setup controller-specific knobs"""
        # Add base knobs first
        self.setup_base_knobs(node)
        
        # Controller-specific knobs
        controller_tab = nuke.Tab_Knob('controller_tab', 'Controller')
        node.addKnob(controller_tab)
        
        # Workflow selection
        workflow_knob = nuke.Enumeration_Knob('workflow_name', 'Workflow', [])
        workflow_knob.setTooltip('Select ComfyUI workflow to use')
        node.addKnob(workflow_knob)
        
        load_workflow_knob = nuke.PyScript_Knob('load_workflow', 'Load Workflow')
        load_workflow_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.load_workflow_callback(nuke.thisNode())')
        node.addKnob(load_workflow_knob)
        
        # Workflow info display
        workflow_info_knob = nuke.Multiline_Eval_String_Knob('workflow_info', 'Workflow Info')
        workflow_info_knob.setEnabled(False)
        workflow_info_knob.setFlag(nuke.STARTLINE)
        node.addKnob(workflow_info_knob)
        
        # Server monitoring
        monitor_knob = nuke.Boolean_Knob('monitor_server', 'Monitor Server', False)
        monitor_knob.setTooltip('Continuously monitor server status and queue')
        node.addKnob(monitor_knob)
        
        # Queue management
        queue_tab = nuke.Tab_Knob('queue_tab', 'Queue')
        node.addKnob(queue_tab)
        
        queue_status_knob = nuke.Multiline_Eval_String_Knob('queue_status', 'Queue Status')
        queue_status_knob.setEnabled(False)
        node.addKnob(queue_status_knob)
        
        clear_queue_knob = nuke.PyScript_Knob('clear_queue', 'Clear Queue')
        clear_queue_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.clear_queue_callback(nuke.thisNode())')
        node.addKnob(clear_queue_knob)

        interrupt_knob = nuke.PyScript_Knob('interrupt', 'Interrupt Execution')
        interrupt_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.interrupt_callback(nuke.thisNode())')
        node.addKnob(interrupt_knob)
        
        # System info
        system_tab = nuke.Tab_Knob('system_tab', 'System')
        node.addKnob(system_tab)
        
        system_info_knob = nuke.Multiline_Eval_String_Knob('system_info', 'System Info')
        system_info_knob.setEnabled(False)
        node.addKnob(system_info_knob)
        
        refresh_info_knob = nuke.PyScript_Knob('refresh_info', 'Refresh Info')
        refresh_info_knob.setCommand('import NukeComfy.menu as _nc_menu; _nc_menu.refresh_info_callback(nuke.thisNode())')
        node.addKnob(refresh_info_knob)
        
        # Auto-refresh workflows on startup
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
                     'ComfyUIControllerNode.knob_changed_callback(nuke.thisNode())'))

        # Append ComfyUI tab LAST (includes Debug Mode)
        try:
            self.add_comfyui_knobs_last(node)
        except Exception:
            pass
    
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
    
    def load_workflow(self, node: nuke.Node):
        """Load selected workflow and display info"""
        try:
            workflow_name = node['workflow_name'].value()
            if not workflow_name:
                self.update_status(node, "No workflow selected", True)
                return
            
            workflow_manager = self.get_workflow_manager(node)
            workflow = workflow_manager.load_workflow(workflow_name)
            
            if workflow:
                # Display workflow information
                info = self.get_workflow_info(workflow)
                node['workflow_info'].setValue(info)
                self.update_status(node, f"Loaded workflow: {workflow_name}")
            else:
                self.update_status(node, f"Failed to load workflow: {workflow_name}", True)
                
        except Exception as e:
            self.update_status(node, f"Error loading workflow: {str(e)}", True)
    
    def get_workflow_info(self, workflow: Dict) -> str:
        """Generate workflow information text"""
        info_lines = []
        
        # Count nodes by type
        node_types = {}
        for node_id, node_data in workflow.items():
            if isinstance(node_data, dict) and 'class_type' in node_data:
                class_type = node_data['class_type']
                node_types[class_type] = node_types.get(class_type, 0) + 1
        
        info_lines.append(f"Total Nodes: {len(workflow)}")
        info_lines.append("\nNode Types:")
        for class_type, count in sorted(node_types.items()):
            info_lines.append(f"  {class_type}: {count}")
        
        # Find input/output nodes
        input_nodes = []
        output_nodes = []
        
        for node_id, node_data in workflow.items():
            if isinstance(node_data, dict):
                class_type = node_data.get('class_type', '')
                if 'Load' in class_type or 'Input' in class_type:
                    input_nodes.append(f"{node_id} ({class_type})")
                elif 'Save' in class_type or 'Output' in class_type or 'Preview' in class_type:
                    output_nodes.append(f"{node_id} ({class_type})")
        
        if input_nodes:
            info_lines.append(f"\nInput Nodes:")
            for node in input_nodes:
                info_lines.append(f"  {node}")
        
        if output_nodes:
            info_lines.append(f"\nOutput Nodes:")
            for node in output_nodes:
                info_lines.append(f"  {node}")
        
        return "\n".join(info_lines)
    
    def start_monitoring(self, node: nuke.Node):
        """Start server monitoring thread"""
        if self.monitoring_active:
            return
        
        self.monitoring_active = True
        self.monitoring_thread = threading.Thread(target=self._monitor_server, args=(node,), daemon=True)
        self.monitoring_thread.start()
    
    def stop_monitoring(self):
        """Stop server monitoring"""
        self.monitoring_active = False
        if self.monitoring_thread:
            self.monitoring_thread.join(timeout=1.0)
    
    def _monitor_server(self, node: nuke.Node):
        """Monitor server status in background thread"""
        while self.monitoring_active:
            try:
                connector = self.get_connector(node)
                
                # Update queue status
                queue_status = connector.get_queue_status()
                if queue_status:
                    self._update_queue_display(node, queue_status)
                
                # Update system info periodically
                system_stats = connector.get_system_stats()
                if system_stats:
                    self._update_system_display(node, system_stats)
                
                time.sleep(2.0)  # Update every 2 seconds
                
            except Exception as e:
                if self.monitoring_active:  # Only log if still monitoring
                    self.log_error(node, f"Monitoring error: {str(e)}")
                break
    
    def _update_queue_display(self, node: nuke.Node, queue_status: Dict):
        """Update queue status display"""
        try:
            running = queue_status.get('queue_running', [])
            pending = queue_status.get('queue_pending', [])
            
            status_lines = []
            status_lines.append(f"Running: {len(running)} tasks")
            status_lines.append(f"Pending: {len(pending)} tasks")
            
            if running:
                status_lines.append("\nRunning Tasks:")
                for i, task in enumerate(running[:3]):  # Show first 3
                    prompt_id = task[1] if len(task) > 1 else "Unknown"
                    status_lines.append(f"  {i+1}. {prompt_id[:8]}...")
            
            if pending:
                status_lines.append("\nPending Tasks:")
                for i, task in enumerate(pending[:3]):  # Show first 3
                    prompt_id = task[1] if len(task) > 1 else "Unknown"
                    status_lines.append(f"  {i+1}. {prompt_id[:8]}...")
            
            # Update in main thread
            nuke.executeInMainThread(lambda: node['queue_status'].setValue("\n".join(status_lines)))
            
        except Exception as e:
            self.log_error(node, f"Error updating queue display: {str(e)}")
    
    def _update_system_display(self, node: nuke.Node, system_stats: Dict):
        """Update system info display"""
        try:
            info_lines = []
            
            # System information
            if 'system' in system_stats:
                system = system_stats['system']
                info_lines.append(f"OS: {system.get('os', 'Unknown')}")
                info_lines.append(f"Python: {system.get('python_version', 'Unknown')}")
            
            # Device information
            if 'devices' in system_stats:
                devices = system_stats['devices']
                info_lines.append(f"\nDevices:")
                for device in devices:
                    name = device.get('name', 'Unknown')
                    device_type = device.get('type', 'Unknown')
                    info_lines.append(f"  {name} ({device_type})")
            
            # Memory usage
            if 'memory' in system_stats:
                memory = system_stats['memory']
                total = memory.get('total', 0) / (1024**3)  # Convert to GB
                used = memory.get('used', 0) / (1024**3)
                info_lines.append(f"\nMemory: {used:.1f}GB / {total:.1f}GB")
            
            # Update in main thread
            nuke.executeInMainThread(lambda: node['system_info'].setValue("\n".join(info_lines)))
            
        except Exception as e:
            self.log_error(node, f"Error updating system display: {str(e)}")
    
    @staticmethod
    def load_workflow_callback(node: nuke.Node):
        """Callback for load workflow button"""
        try:
            instance = ComfyUIControllerNode()
            instance.load_workflow(node)
        except Exception as e:
            print(f"[ComfyUI] Error loading workflow: {str(e)}")
    
    @staticmethod
    def clear_queue_callback(node: nuke.Node):
        """Callback for clear queue button"""
        try:
            from NukeComfy.core.comfyui_connector import ComfyUIConnector
            server_url = node['server_url'].value()
            connector = ComfyUIConnector(server_url)

            if connector.clear_queue():
                node['status'].setValue("Queue cleared")
                print("[ComfyUI] Queue cleared successfully")
            else:
                node['status'].setValue("Failed to clear queue")
                print("[ComfyUI] Failed to clear queue")

        except Exception as e:
            node['status'].setValue(f"Error: {str(e)}")
            print(f"[ComfyUI] Error clearing queue: {str(e)}")
    
    @staticmethod
    def interrupt_callback(node: nuke.Node):
        """Callback for interrupt button"""
        try:
            from NukeComfy.core.comfyui_connector import ComfyUIConnector
            server_url = node['server_url'].value()
            connector = ComfyUIConnector(server_url)

            if connector.interrupt_execution():
                node['status'].setValue("Execution interrupted")
                print("[ComfyUI] Execution interrupted successfully")
            else:
                node['status'].setValue("Failed to interrupt")
                print("[ComfyUI] Failed to interrupt execution")

        except Exception as e:
            node['status'].setValue(f"Error: {str(e)}")
            print(f"[ComfyUI] Error interrupting execution: {str(e)}")
    
    @staticmethod
    def refresh_info_callback(node: nuke.Node):
        """Callback for refresh info button"""
        try:
            instance = ComfyUIControllerNode()
            connector = instance.get_connector(node)
            
            system_stats = connector.get_system_stats()
            if system_stats:
                instance._update_system_display(node, system_stats)
                node['status'].setValue("System info refreshed")
            else:
                node['status'].setValue("Failed to get system info")
                
        except Exception as e:
            node['status'].setValue(f"Error: {str(e)}")
    
    @staticmethod
    def knob_changed_callback(node: nuke.Node):
        """Handle knob changes"""
        try:
            knob = nuke.thisKnob()
            if not knob:
                return
            
            instance = ComfyUIControllerNode()
            
            if knob.name() == 'workflow_dir':
                instance.refresh_workflows(node)
            elif knob.name() == 'monitor_server':
                if node['monitor_server'].value():
                    instance.start_monitoring(node)
                else:
                    instance.stop_monitoring()
                    
        except Exception as e:
            print(f"Error in knob changed callback: {str(e)}")
