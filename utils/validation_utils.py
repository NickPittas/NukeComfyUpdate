"""
Validation Utilities

Provides validation functions for ComfyUI plugin including:
- Parameter validation
- Workflow validation
- Server connection validation
- File format validation
"""

import os
import json
import re
from typing import Dict, List, Optional, Any, Tuple
import nuke


class ValidationUtils:
    """Utility class for various validation operations"""
    
    @staticmethod
    def validate_server_url(url: str) -> Tuple[bool, str]:
        """
        Validate ComfyUI server URL
        
        Args:
            url: Server URL to validate
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        if not url:
            return False, "URL cannot be empty"
        
        # Basic URL pattern validation
        url_pattern = re.compile(
            r'^https?://'  # http:// or https://
            r'(?:(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,6}\.?|'  # domain...
            r'localhost|'  # localhost...
            r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})'  # ...or ip
            r'(?::\d+)?'  # optional port
            r'(?:/?|[/?]\S+)$', re.IGNORECASE)
        
        if not url_pattern.match(url):
            return False, "Invalid URL format"
        
        # Check for common ComfyUI ports
        if ':' in url:
            try:
                port = int(url.split(':')[-1].split('/')[0])
                if port < 1 or port > 65535:
                    return False, "Invalid port number"
            except ValueError:
                return False, "Invalid port format"
        
        return True, ""
    
    @staticmethod
    def validate_workflow_file(file_path: str) -> Tuple[bool, str]:
        """
        Validate ComfyUI workflow file
        
        Args:
            file_path: Path to workflow file
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        if not file_path:
            return False, "File path cannot be empty"
        
        if not os.path.exists(file_path):
            return False, "File does not exist"
        
        # Check file extension
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in ['.json', '.workflow']:
            return False, "File must be .json or .workflow format"
        
        # Try to parse as JSON
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                workflow = json.load(f)
            
            # Basic workflow structure validation
            if not isinstance(workflow, dict):
                return False, "Workflow must be a JSON object"
            
            # Check for required workflow structure
            valid, error = ValidationUtils.validate_workflow_structure(workflow)
            if not valid:
                return False, f"Invalid workflow structure: {error}"
            
        except json.JSONDecodeError as e:
            return False, f"Invalid JSON format: {str(e)}"
        except Exception as e:
            return False, f"Error reading file: {str(e)}"
        
        return True, ""
    
    @staticmethod
    def validate_workflow_structure(workflow: Dict) -> Tuple[bool, str]:
        """
        Validate ComfyUI workflow structure
        
        Args:
            workflow: Workflow dictionary
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        if not isinstance(workflow, dict):
            return False, "Workflow must be a dictionary"
        
        if not workflow:
            return False, "Workflow cannot be empty"
        
        # Check each node in the workflow
        for node_id, node_data in workflow.items():
            if not isinstance(node_data, dict):
                return False, f"Node {node_id} must be a dictionary"
            
            # Check for required fields
            if 'class_type' not in node_data:
                return False, f"Node {node_id} missing 'class_type'"
            
            if 'inputs' not in node_data:
                return False, f"Node {node_id} missing 'inputs'"
            
            if not isinstance(node_data['inputs'], dict):
                return False, f"Node {node_id} 'inputs' must be a dictionary"
            
            # Validate node connections
            valid, error = ValidationUtils.validate_node_connections(node_id, node_data, workflow)
            if not valid:
                return False, error
        
        return True, ""
    
    @staticmethod
    def validate_node_connections(node_id: str, node_data: Dict, workflow: Dict) -> Tuple[bool, str]:
        """
        Validate node connections in workflow
        
        Args:
            node_id: ID of the node to validate
            node_data: Node data dictionary
            workflow: Complete workflow dictionary
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        inputs = node_data.get('inputs', {})
        
        for input_name, input_value in inputs.items():
            # Check if input is a connection (list with 2 elements)
            if isinstance(input_value, list) and len(input_value) == 2:
                source_node_id, output_index = input_value
                
                # Check if source node exists
                if source_node_id not in workflow:
                    return False, f"Node {node_id} references non-existent node {source_node_id}"
                
                # Check output index
                if not isinstance(output_index, int) or output_index < 0:
                    return False, f"Invalid output index {output_index} in node {node_id}"
        
        return True, ""
    
    @staticmethod
    def validate_parameter_value(param_name: str, value: Any, param_info: Dict) -> Tuple[bool, str]:
        """
        Validate parameter value against parameter definition
        
        Args:
            param_name: Parameter name
            value: Parameter value to validate
            param_info: Parameter definition dictionary
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        param_type = param_info.get('type', 'string')
        
        # Type validation
        if param_type == 'int':
            if not isinstance(value, int):
                try:
                    value = int(value)
                except (ValueError, TypeError):
                    return False, f"Parameter {param_name} must be an integer"
            
            # Range validation
            if 'min' in param_info and value < param_info['min']:
                return False, f"Parameter {param_name} must be >= {param_info['min']}"
            if 'max' in param_info and value > param_info['max']:
                return False, f"Parameter {param_name} must be <= {param_info['max']}"
        
        elif param_type == 'float':
            if not isinstance(value, (int, float)):
                try:
                    value = float(value)
                except (ValueError, TypeError):
                    return False, f"Parameter {param_name} must be a number"
            
            # Range validation
            if 'min' in param_info and value < param_info['min']:
                return False, f"Parameter {param_name} must be >= {param_info['min']}"
            if 'max' in param_info and value > param_info['max']:
                return False, f"Parameter {param_name} must be <= {param_info['max']}"
        
        elif param_type == 'bool':
            if not isinstance(value, bool):
                return False, f"Parameter {param_name} must be a boolean"
        
        elif param_type == 'string':
            if not isinstance(value, str):
                return False, f"Parameter {param_name} must be a string"
            
            # Length validation
            if 'max_length' in param_info and len(value) > param_info['max_length']:
                return False, f"Parameter {param_name} exceeds maximum length"
        
        elif param_type == 'enum':
            options = param_info.get('options', [])
            if value not in options:
                return False, f"Parameter {param_name} must be one of: {', '.join(options)}"
        
        elif param_type == 'file':
            if value and not os.path.exists(value):
                return False, f"File not found: {value}"
        
        return True, ""
    
    @staticmethod
    def validate_image_format(file_path: str, supported_formats: List[str] = None) -> Tuple[bool, str]:
        """
        Validate image file format
        
        Args:
            file_path: Path to image file
            supported_formats: List of supported extensions (default: common formats)
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        if supported_formats is None:
            supported_formats = ['.png', '.jpg', '.jpeg', '.exr', '.tiff', '.tif', '.bmp']
        
        if not file_path:
            return False, "File path cannot be empty"
        
        if not os.path.exists(file_path):
            return False, "File does not exist"
        
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in supported_formats:
            return False, f"Unsupported format. Supported: {', '.join(supported_formats)}"
        
        # Check if file is readable
        try:
            with open(file_path, 'rb') as f:
                # Read first few bytes to check if it's a valid file
                header = f.read(16)
                if not header:
                    return False, "File appears to be empty"
        except Exception as e:
            return False, f"Cannot read file: {str(e)}"
        
        return True, ""
    
    @staticmethod
    def validate_frame_range(start_frame: int, end_frame: int) -> Tuple[bool, str]:
        """
        Validate frame range
        
        Args:
            start_frame: Start frame number
            end_frame: End frame number
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        if not isinstance(start_frame, int) or not isinstance(end_frame, int):
            return False, "Frame numbers must be integers"
        
        if start_frame > end_frame:
            return False, "Start frame cannot be greater than end frame"
        
        if end_frame - start_frame > 10000:
            return False, "Frame range too large (maximum 10000 frames)"
        
        return True, ""
    
    @staticmethod
    def validate_nuke_node(node: nuke.Node, required_inputs: int = 0) -> Tuple[bool, str]:
        """
        Validate Nuke node
        
        Args:
            node: Nuke node to validate
            required_inputs: Number of required inputs
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        if not node:
            return False, "Node cannot be None"
        
        # Check if node still exists in the script
        try:
            node.name()  # This will raise an exception if node is deleted
        except:
            return False, "Node no longer exists in script"
        
        # Check inputs
        if required_inputs > 0:
            connected_inputs = 0
            for i in range(required_inputs):
                if node.input(i):
                    connected_inputs += 1
            
            if connected_inputs < required_inputs:
                return False, f"Node requires {required_inputs} input(s), only {connected_inputs} connected"
        
        return True, ""
    
    @staticmethod
    def validate_colorspace(colorspace: str) -> Tuple[bool, str]:
        """
        Validate colorspace name
        
        Args:
            colorspace: Colorspace name
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        if not colorspace:
            return False, "Colorspace cannot be empty"
        
        # Get available colorspaces from Nuke
        try:
            available_colorspaces = nuke.getColorspaceList()
            if colorspace not in available_colorspaces:
                return False, f"Unknown colorspace: {colorspace}"
        except:
            # If we can't get the list, just check for common ones
            common_colorspaces = ['sRGB', 'Rec709', 'Linear', 'ACES', 'ACEScg']
            if colorspace not in common_colorspaces:
                return False, f"Colorspace should be one of: {', '.join(common_colorspaces)}"
        
        return True, ""
    
    @staticmethod
    def validate_settings_dict(settings: Dict, required_keys: List[str] = None) -> Tuple[bool, str]:
        """
        Validate settings dictionary
        
        Args:
            settings: Settings dictionary to validate
            required_keys: List of required keys
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        if not isinstance(settings, dict):
            return False, "Settings must be a dictionary"
        
        if required_keys:
            for key in required_keys:
                if key not in settings:
                    return False, f"Missing required setting: {key}"
        
        return True, ""
