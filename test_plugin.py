#!/usr/bin/env python3
"""
NukeComfy Plugin Test Script

Tests the basic functionality of the NukeComfy plugin without requiring
a full Nuke environment. Useful for development and debugging.
"""

import sys
import os
import json
import tempfile
from pathlib import Path

# Add the plugin directory to Python path
plugin_dir = Path(__file__).parent
sys.path.insert(0, str(plugin_dir))


def test_imports():
    """Test that all modules can be imported"""
    print("Testing imports...")
    
    try:
        # Test core modules
        from core.comfyui_connector import ComfyUIConnector
        from core.workflow_manager import WorkflowManager
        from core.image_utils import ImageConverter
        
        # Test utility modules
        from utils.file_utils import FileManager
        from utils.progress_utils import ProgressManager
        from utils.validation_utils import ValidationUtils
        
        print("✓ All imports successful")
        return True
        
    except ImportError as e:
        print(f"✗ Import error: {e}")
        return False


def test_comfyui_connector():
    """Test ComfyUI connector functionality"""
    print("\nTesting ComfyUI connector...")
    
    try:
        from core.comfyui_connector import ComfyUIConnector
        
        # Test connector creation
        connector = ComfyUIConnector("http://127.0.0.1:8188")
        print("✓ Connector created")
        
        # Test connection (will fail if ComfyUI not running, but shouldn't crash)
        try:
            connected = connector.test_connection()
            if connected:
                print("✓ ComfyUI server connection successful")
            else:
                print("⚠ ComfyUI server not reachable (expected if not running)")
        except Exception as e:
            print(f"⚠ Connection test failed: {e}")
        
        return True
        
    except Exception as e:
        print(f"✗ Connector test failed: {e}")
        return False


def test_workflow_manager():
    """Test workflow manager functionality"""
    print("\nTesting workflow manager...")
    
    try:
        from core.workflow_manager import WorkflowManager
        
        # Test with workflows directory
        workflows_dir = plugin_dir / "workflows"
        manager = WorkflowManager(str(workflows_dir))
        print("✓ Workflow manager created")
        
        # Test workflow scanning
        workflows = manager.scan_workflows()
        print(f"✓ Found {len(workflows)} workflows")
        
        # Test loading a workflow if available
        if workflows:
            workflow_name = workflows[0]
            workflow = manager.load_workflow(workflow_name)
            if workflow:
                print(f"✓ Loaded workflow: {workflow_name}")
                
                # Test parameter extraction
                parameters = manager.get_workflow_parameters(workflow_name)
                print(f"✓ Extracted {len(parameters)} parameters")
            else:
                print(f"⚠ Failed to load workflow: {workflow_name}")
        
        return True
        
    except Exception as e:
        print(f"✗ Workflow manager test failed: {e}")
        return False


def test_file_utils():
    """Test file utilities"""
    print("\nTesting file utilities...")
    
    try:
        from utils.file_utils import FileManager
        
        # Test file manager creation
        file_manager = FileManager()
        print("✓ File manager created")
        
        # Test temporary file creation
        temp_file = file_manager.create_temp_file('.txt', 'test_', b'test content')
        if os.path.exists(temp_file):
            print("✓ Temporary file created")
        else:
            print("✗ Temporary file creation failed")
            return False
        
        # Test file validation
        valid, error = ValidationUtils.validate_workflow_file(str(plugin_dir / "workflows" / "text_to_image_basic.json"))
        if valid:
            print("✓ Workflow file validation passed")
        else:
            print(f"⚠ Workflow validation failed: {error}")
        
        # Cleanup
        file_manager.cleanup_temp_files()
        print("✓ Cleanup completed")
        
        return True
        
    except Exception as e:
        print(f"✗ File utilities test failed: {e}")
        return False


def test_validation_utils():
    """Test validation utilities"""
    print("\nTesting validation utilities...")
    
    try:
        from utils.validation_utils import ValidationUtils
        
        # Test URL validation
        valid, error = ValidationUtils.validate_server_url("http://127.0.0.1:8188")
        if valid:
            print("✓ URL validation passed")
        else:
            print(f"✗ URL validation failed: {error}")
            return False
        
        # Test invalid URL
        valid, error = ValidationUtils.validate_server_url("invalid-url")
        if not valid:
            print("✓ Invalid URL correctly rejected")
        else:
            print("✗ Invalid URL incorrectly accepted")
            return False
        
        # Test parameter validation
        param_info = {'type': 'int', 'min': 1, 'max': 100}
        valid, error = ValidationUtils.validate_parameter_value('test_param', 50, param_info)
        if valid:
            print("✓ Parameter validation passed")
        else:
            print(f"✗ Parameter validation failed: {error}")
            return False
        
        return True
        
    except Exception as e:
        print(f"✗ Validation utilities test failed: {e}")
        return False


def test_workflow_files():
    """Test example workflow files"""
    print("\nTesting workflow files...")
    
    workflows_dir = plugin_dir / "workflows"
    if not workflows_dir.exists():
        print("⚠ Workflows directory not found")
        return True
    
    workflow_files = list(workflows_dir.glob("*.json"))
    if not workflow_files:
        print("⚠ No workflow files found")
        return True
    
    try:
        from utils.validation_utils import ValidationUtils
        
        for workflow_file in workflow_files:
            valid, error = ValidationUtils.validate_workflow_file(str(workflow_file))
            if valid:
                print(f"✓ {workflow_file.name} is valid")
            else:
                print(f"✗ {workflow_file.name} is invalid: {error}")
                return False
        
        return True
        
    except Exception as e:
        print(f"✗ Workflow file test failed: {e}")
        return False


def test_settings():
    """Test settings functionality"""
    print("\nTesting settings...")
    
    try:
        from ui.settings_dialog import SettingsDialog
        
        # Test default settings
        default_settings = SettingsDialog.get_default_settings()
        print(f"✓ Default settings loaded ({len(default_settings)} keys)")
        
        # Test settings validation
        from utils.validation_utils import ValidationUtils
        required_keys = ['server_url', 'timeout', 'workflow_directory']
        valid, error = ValidationUtils.validate_settings_dict(default_settings, required_keys)
        if valid:
            print("✓ Settings validation passed")
        else:
            print(f"✗ Settings validation failed: {error}")
            return False
        
        return True
        
    except Exception as e:
        print(f"✗ Settings test failed: {e}")
        return False


def main():
    """Run all tests"""
    print("NukeComfy Plugin Test Suite")
    print("=" * 40)
    
    tests = [
        test_imports,
        test_comfyui_connector,
        test_workflow_manager,
        test_file_utils,
        test_validation_utils,
        test_workflow_files,
        test_settings
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            if test():
                passed += 1
            else:
                failed += 1
        except Exception as e:
            print(f"✗ Test {test.__name__} crashed: {e}")
            failed += 1
    
    print("\n" + "=" * 40)
    print(f"Test Results: {passed} passed, {failed} failed")
    
    if failed == 0:
        print("🎉 All tests passed! Plugin appears to be working correctly.")
        return 0
    else:
        print("❌ Some tests failed. Please check the errors above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
