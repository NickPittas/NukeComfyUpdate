"""
Settings Dialog

Provides a user interface for configuring ComfyUI plugin settings including:
- Server connection settings
- Default workflow directories
- File format preferences
- Performance settings
"""

import nuke
import nukescripts
import os
import json
from PySide6 import QtWidgets, QtCore, QtGui
from typing import Dict, Any


class SettingsDialog(QtWidgets.QDialog):
    """Settings dialog for ComfyUI plugin configuration"""
    
    def __init__(self, parent=None):
        """Initialize settings dialog"""
        super().__init__(parent)
        self.setWindowTitle("ComfyUI Plugin Settings")
        self.setModal(True)
        self.resize(500, 600)
        
        # Load current settings
        self.settings = self.load_settings()
        
        # Setup UI
        self.setup_ui()
        self.load_values()
        
    def setup_ui(self):
        """Setup the user interface"""
        layout = QtWidgets.QVBoxLayout(self)
        
        # Create tab widget
        tab_widget = QtWidgets.QTabWidget()
        layout.addWidget(tab_widget)
        
        # Connection tab
        connection_tab = self.create_connection_tab()
        tab_widget.addTab(connection_tab, "Connection")

        # Transfer tab (shared folder support)
        transfer_tab = self.create_transfer_tab()
        tab_widget.addTab(transfer_tab, "Transfer")

        # Workflow tab
        workflow_tab = self.create_workflow_tab()
        tab_widget.addTab(workflow_tab, "Workflows")

        # Format tab
        format_tab = self.create_format_tab()
        tab_widget.addTab(format_tab, "Formats")

        # Performance tab
        performance_tab = self.create_performance_tab()
        tab_widget.addTab(performance_tab, "Performance")
        
        # Buttons
        button_layout = QtWidgets.QHBoxLayout()
        
        # Test connection button
        self.test_button = QtWidgets.QPushButton("Test Connection")
        self.test_button.clicked.connect(self.test_connection)
        button_layout.addWidget(self.test_button)
        
        button_layout.addStretch()
        
        # Reset to defaults
        reset_button = QtWidgets.QPushButton("Reset to Defaults")
        reset_button.clicked.connect(self.reset_to_defaults)
        button_layout.addWidget(reset_button)
        
        # Cancel/OK buttons
        cancel_button = QtWidgets.QPushButton("Cancel")
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(cancel_button)
        
        ok_button = QtWidgets.QPushButton("OK")
        ok_button.clicked.connect(self.accept)
        ok_button.setDefault(True)
        button_layout.addWidget(ok_button)
        
        layout.addLayout(button_layout)
    
    def create_connection_tab(self) -> QtWidgets.QWidget:
        """Create connection settings tab"""
        widget = QtWidgets.QWidget()
        layout = QtWidgets.QFormLayout(widget)
        
        # Server URL
        self.server_url_edit = QtWidgets.QLineEdit()
        self.server_url_edit.setPlaceholderText("http://127.0.0.1:8188")
        layout.addRow("Server URL:", self.server_url_edit)
        
        # Timeout
        self.timeout_spin = QtWidgets.QSpinBox()
        self.timeout_spin.setRange(5, 600)
        self.timeout_spin.setSuffix(" seconds")
        layout.addRow("Timeout:", self.timeout_spin)
        
        # Auto-connect
        self.auto_connect_check = QtWidgets.QCheckBox("Auto-connect on startup")
        layout.addRow("", self.auto_connect_check)
        
        # Connection status
        self.status_label = QtWidgets.QLabel("Not tested")
        self.status_label.setStyleSheet("color: gray;")
        layout.addRow("Status:", self.status_label)

        return widget

    def create_transfer_tab(self) -> QtWidgets.QWidget:
        """Create transfer settings tab for shared folder support"""
        widget = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(widget)

        # Transfer mode group
        mode_group = QtWidgets.QGroupBox("Transfer Mode")
        mode_layout = QtWidgets.QVBoxLayout(mode_group)

        self.transfer_mode_http = QtWidgets.QRadioButton("HTTP Upload/Download")
        self.transfer_mode_http.setToolTip(
            "Transfer files via HTTP API (default).\n"
            "Works across networks but may be slower for large files."
        )
        mode_layout.addWidget(self.transfer_mode_http)

        self.transfer_mode_shared = QtWidgets.QRadioButton("Shared Folder")
        self.transfer_mode_shared.setToolTip(
            "Use a shared folder accessible to both Nuke and ComfyUI.\n"
            "Faster for local setups or when using network shares."
        )
        self.transfer_mode_shared.toggled.connect(self._on_transfer_mode_changed)
        mode_layout.addWidget(self.transfer_mode_shared)

        layout.addWidget(mode_group)

        # Shared folder settings group
        self.shared_folder_group = QtWidgets.QGroupBox("Shared Folder Settings")
        shared_layout = QtWidgets.QFormLayout(self.shared_folder_group)

        # Nuke-side path (where Nuke reads/writes files)
        nuke_path_layout = QtWidgets.QHBoxLayout()
        self.shared_nuke_path_edit = QtWidgets.QLineEdit()
        self.shared_nuke_path_edit.setPlaceholderText("Path as seen by Nuke...")
        nuke_path_layout.addWidget(self.shared_nuke_path_edit)

        nuke_browse_btn = QtWidgets.QPushButton("Browse...")
        nuke_browse_btn.clicked.connect(self._browse_shared_nuke_path)
        nuke_path_layout.addWidget(nuke_browse_btn)

        shared_layout.addRow("Nuke Path:", nuke_path_layout)

        # ComfyUI-side path (how ComfyUI sees the same folder)
        self.shared_comfy_path_edit = QtWidgets.QLineEdit()
        self.shared_comfy_path_edit.setPlaceholderText("Path as seen by ComfyUI...")
        self.shared_comfy_path_edit.setToolTip(
            "The path to the same folder as seen by ComfyUI.\n"
            "This may differ if using mapped drives or different OS paths.\n"
            "Leave empty if paths are identical on both systems."
        )
        shared_layout.addRow("ComfyUI Path:", self.shared_comfy_path_edit)

        # Input subfolder
        self.shared_input_subdir_edit = QtWidgets.QLineEdit()
        self.shared_input_subdir_edit.setPlaceholderText("input")
        self.shared_input_subdir_edit.setToolTip("Subfolder for input images (sent to ComfyUI)")
        shared_layout.addRow("Input Subfolder:", self.shared_input_subdir_edit)

        # Output subfolder
        self.shared_output_subdir_edit = QtWidgets.QLineEdit()
        self.shared_output_subdir_edit.setPlaceholderText("output")
        self.shared_output_subdir_edit.setToolTip("Subfolder for output images (received from ComfyUI)")
        shared_layout.addRow("Output Subfolder:", self.shared_output_subdir_edit)

        # Clean up shared folder
        self.shared_cleanup_check = QtWidgets.QCheckBox("Clean up after transfer")
        self.shared_cleanup_check.setToolTip("Delete temporary files from shared folder after processing")
        shared_layout.addRow("", self.shared_cleanup_check)

        layout.addWidget(self.shared_folder_group)

        # Test shared folder button
        test_layout = QtWidgets.QHBoxLayout()
        self.test_shared_btn = QtWidgets.QPushButton("Test Shared Folder")
        self.test_shared_btn.clicked.connect(self._test_shared_folder)
        test_layout.addWidget(self.test_shared_btn)

        self.shared_status_label = QtWidgets.QLabel("")
        test_layout.addWidget(self.shared_status_label)
        test_layout.addStretch()

        layout.addLayout(test_layout)

        # Info label
        info_label = QtWidgets.QLabel(
            "<i>Shared folder mode is faster for local setups where both Nuke and ComfyUI "
            "can access the same filesystem location.</i>"
        )
        info_label.setWordWrap(True)
        info_label.setStyleSheet("color: gray; font-size: 11px;")
        layout.addWidget(info_label)

        layout.addStretch()

        return widget

    def _on_transfer_mode_changed(self, checked: bool):
        """Handle transfer mode radio button change"""
        self.shared_folder_group.setEnabled(checked)
        self.test_shared_btn.setEnabled(checked)

    def _browse_shared_nuke_path(self):
        """Browse for shared folder path"""
        directory = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Select Shared Folder", self.shared_nuke_path_edit.text()
        )
        if directory:
            self.shared_nuke_path_edit.setText(directory)

    def _test_shared_folder(self):
        """Test that the shared folder is accessible"""
        nuke_path = self.shared_nuke_path_edit.text()
        if not nuke_path:
            self.shared_status_label.setText("Please enter a path")
            self.shared_status_label.setStyleSheet("color: red;")
            return

        if not os.path.exists(nuke_path):
            self.shared_status_label.setText("✗ Path does not exist")
            self.shared_status_label.setStyleSheet("color: red;")
            return

        if not os.path.isdir(nuke_path):
            self.shared_status_label.setText("✗ Path is not a directory")
            self.shared_status_label.setStyleSheet("color: red;")
            return

        # Try to create a test file
        import tempfile
        test_file = os.path.join(nuke_path, ".nukecomfy_test")
        try:
            with open(test_file, 'w') as f:
                f.write("test")
            os.remove(test_file)
            self.shared_status_label.setText("✓ Folder is accessible and writable")
            self.shared_status_label.setStyleSheet("color: green;")
        except Exception as e:
            self.shared_status_label.setText(f"✗ Cannot write: {e}")
            self.shared_status_label.setStyleSheet("color: red;")

    def create_workflow_tab(self) -> QtWidgets.QWidget:
        """Create workflow settings tab"""
        widget = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(widget)
        
        # Default workflow directory
        dir_layout = QtWidgets.QHBoxLayout()
        self.workflow_dir_edit = QtWidgets.QLineEdit()
        self.workflow_dir_edit.setPlaceholderText("Select workflow directory...")
        dir_layout.addWidget(self.workflow_dir_edit)
        
        browse_button = QtWidgets.QPushButton("Browse...")
        browse_button.clicked.connect(self.browse_workflow_directory)
        dir_layout.addWidget(browse_button)
        
        layout.addLayout(dir_layout)
        
        # Auto-refresh workflows
        self.auto_refresh_check = QtWidgets.QCheckBox("Auto-refresh workflows on directory change")
        layout.addWidget(self.auto_refresh_check)
        
        # Default workflow
        form_layout = QtWidgets.QFormLayout()
        self.default_workflow_combo = QtWidgets.QComboBox()
        self.default_workflow_combo.setEditable(True)
        form_layout.addRow("Default Workflow:", self.default_workflow_combo)
        layout.addLayout(form_layout)
        
        # Workflow validation
        self.validate_workflows_check = QtWidgets.QCheckBox("Validate workflows on load")
        layout.addWidget(self.validate_workflows_check)
        
        layout.addStretch()
        
        return widget
    
    def create_format_tab(self) -> QtWidgets.QWidget:
        """Create format settings tab"""
        widget = QtWidgets.QWidget()
        layout = QtWidgets.QFormLayout(widget)
        
        # Default input format
        self.input_format_combo = QtWidgets.QComboBox()
        self.input_format_combo.addItems(["PNG", "EXR", "JPEG"])
        layout.addRow("Default Input Format:", self.input_format_combo)
        
        # Default output format
        self.output_format_combo = QtWidgets.QComboBox()
        self.output_format_combo.addItems(["PNG", "EXR", "JPEG"])
        layout.addRow("Default Output Format:", self.output_format_combo)
        
        # Default input colorspace
        self.input_colorspace_combo = QtWidgets.QComboBox()
        self.input_colorspace_combo.addItems(["sRGB", "Rec709", "Linear", "ACES"])
        layout.addRow("Default Input Colorspace:", self.input_colorspace_combo)
        
        # Default output colorspace
        self.output_colorspace_combo = QtWidgets.QComboBox()
        self.output_colorspace_combo.addItems(["sRGB", "Rec709", "Linear", "ACES"])
        layout.addRow("Default Output Colorspace:", self.output_colorspace_combo)
        
        # Compression settings
        self.compression_check = QtWidgets.QCheckBox("Use compression for EXR files")
        layout.addRow("", self.compression_check)
        
        return widget
    
    def create_performance_tab(self) -> QtWidgets.QWidget:
        """Create performance settings tab"""
        widget = QtWidgets.QWidget()
        layout = QtWidgets.QFormLayout(widget)
        
        # Temporary directory
        temp_layout = QtWidgets.QHBoxLayout()
        self.temp_dir_edit = QtWidgets.QLineEdit()
        self.temp_dir_edit.setPlaceholderText("Use system default...")
        temp_layout.addWidget(self.temp_dir_edit)
        
        temp_browse_button = QtWidgets.QPushButton("Browse...")
        temp_browse_button.clicked.connect(self.browse_temp_directory)
        temp_layout.addWidget(temp_browse_button)
        
        layout.addRow("Temp Directory:", temp_layout)
        
        # Auto cleanup
        self.auto_cleanup_check = QtWidgets.QCheckBox("Auto-cleanup temporary files")
        layout.addRow("", self.auto_cleanup_check)
        
        # Max concurrent tasks
        self.max_tasks_spin = QtWidgets.QSpinBox()
        self.max_tasks_spin.setRange(1, 10)
        layout.addRow("Max Concurrent Tasks:", self.max_tasks_spin)
        
        # Progress update interval
        self.progress_interval_spin = QtWidgets.QDoubleSpinBox()
        self.progress_interval_spin.setRange(0.1, 5.0)
        self.progress_interval_spin.setSingleStep(0.1)
        self.progress_interval_spin.setSuffix(" seconds")
        layout.addRow("Progress Update Interval:", self.progress_interval_spin)
        
        # Debug mode
        self.debug_check = QtWidgets.QCheckBox("Enable debug logging")
        layout.addRow("", self.debug_check)
        
        return widget
    
    def browse_workflow_directory(self):
        """Browse for workflow directory"""
        directory = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Select Workflow Directory", self.workflow_dir_edit.text()
        )
        if directory:
            self.workflow_dir_edit.setText(directory)
            self.refresh_workflow_list()
    
    def browse_temp_directory(self):
        """Browse for temporary directory"""
        directory = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Select Temporary Directory", self.temp_dir_edit.text()
        )
        if directory:
            self.temp_dir_edit.setText(directory)
    
    def refresh_workflow_list(self):
        """Refresh the workflow list"""
        workflow_dir = self.workflow_dir_edit.text()
        if workflow_dir and os.path.exists(workflow_dir):
            try:
                from ..core.workflow_manager import WorkflowManager
                manager = WorkflowManager(workflow_dir)
                workflows = manager.scan_workflows()
                
                self.default_workflow_combo.clear()
                self.default_workflow_combo.addItems(workflows)
            except Exception as e:
                print(f"Error refreshing workflows: {e}")
    
    def test_connection(self):
        """Test connection to ComfyUI server"""
        server_url = self.server_url_edit.text()
        timeout = self.timeout_spin.value()
        
        if not server_url:
            self.status_label.setText("Please enter server URL")
            self.status_label.setStyleSheet("color: red;")
            return
        
        try:
            ok = False
            try:
                from ..core.comfyui_connector import ComfyUIConnector
                connector = ComfyUIConnector(server_url, timeout)
                ok = connector.test_connection()
            except ImportError as ie:
                # Fallback: simple GET without external dependencies
                try:
                    import urllib.request
                    url = server_url.rstrip('/') + '/system_stats'
                    with urllib.request.urlopen(url, timeout=5) as resp:
                        ok = (resp.status == 200)
                except Exception as e2:
                    self.status_label.setText(f"✗ Error: {str(ie)}")
                    self.status_label.setStyleSheet("color: red;")
                    return
            if ok:
                self.status_label.setText("✓ Connected")
                self.status_label.setStyleSheet("color: green;")
            else:
                self.status_label.setText("✗ Connection failed")
                self.status_label.setStyleSheet("color: red;")
        except Exception as e:
            self.status_label.setText(f"✗ Error: {str(e)}")
            self.status_label.setStyleSheet("color: red;")
    
    def load_values(self):
        """Load current settings into UI"""
        # Connection settings
        self.server_url_edit.setText(self.settings.get('server_url', 'http://127.0.0.1:8188'))
        self.timeout_spin.setValue(self.settings.get('timeout', 30))
        self.auto_connect_check.setChecked(self.settings.get('auto_connect', False))

        # Transfer settings
        transfer_mode = self.settings.get('transfer_mode', 'http')
        if transfer_mode == 'shared':
            self.transfer_mode_shared.setChecked(True)
        else:
            self.transfer_mode_http.setChecked(True)

        self.shared_nuke_path_edit.setText(self.settings.get('shared_nuke_path', ''))
        self.shared_comfy_path_edit.setText(self.settings.get('shared_comfy_path', ''))
        self.shared_input_subdir_edit.setText(self.settings.get('shared_input_subdir', 'input'))
        self.shared_output_subdir_edit.setText(self.settings.get('shared_output_subdir', 'output'))
        self.shared_cleanup_check.setChecked(self.settings.get('shared_cleanup', True))

        # Update shared folder group enabled state
        self._on_transfer_mode_changed(self.transfer_mode_shared.isChecked())

        # Workflow settings
        self.workflow_dir_edit.setText(self.settings.get('workflow_directory', ''))
        self.auto_refresh_check.setChecked(self.settings.get('auto_refresh_workflows', True))
        self.default_workflow_combo.setCurrentText(self.settings.get('default_workflow', ''))
        self.validate_workflows_check.setChecked(self.settings.get('validate_workflows', True))

        # Format settings
        self.input_format_combo.setCurrentText(self.settings.get('default_input_format', 'PNG'))
        self.output_format_combo.setCurrentText(self.settings.get('default_output_format', 'PNG'))
        self.input_colorspace_combo.setCurrentText(self.settings.get('default_input_colorspace', 'sRGB'))
        self.output_colorspace_combo.setCurrentText(self.settings.get('default_output_colorspace', 'sRGB'))
        self.compression_check.setChecked(self.settings.get('use_compression', True))

        # Performance settings
        self.temp_dir_edit.setText(self.settings.get('temp_directory', ''))
        self.auto_cleanup_check.setChecked(self.settings.get('auto_cleanup', True))
        self.max_tasks_spin.setValue(self.settings.get('max_concurrent_tasks', 3))
        self.progress_interval_spin.setValue(self.settings.get('progress_update_interval', 1.0))
        self.debug_check.setChecked(self.settings.get('debug_mode', False))

        # Refresh workflow list if directory is set
        if self.workflow_dir_edit.text():
            self.refresh_workflow_list()
    
    def save_values(self) -> Dict[str, Any]:
        """Save UI values to settings dictionary"""
        settings = {}

        # Connection settings
        settings['server_url'] = self.server_url_edit.text()
        settings['timeout'] = self.timeout_spin.value()
        settings['auto_connect'] = self.auto_connect_check.isChecked()

        # Transfer settings
        settings['transfer_mode'] = 'shared' if self.transfer_mode_shared.isChecked() else 'http'
        settings['shared_nuke_path'] = self.shared_nuke_path_edit.text()
        settings['shared_comfy_path'] = self.shared_comfy_path_edit.text()
        settings['shared_input_subdir'] = self.shared_input_subdir_edit.text() or 'input'
        settings['shared_output_subdir'] = self.shared_output_subdir_edit.text() or 'output'
        settings['shared_cleanup'] = self.shared_cleanup_check.isChecked()

        # Workflow settings
        settings['workflow_directory'] = self.workflow_dir_edit.text()
        settings['auto_refresh_workflows'] = self.auto_refresh_check.isChecked()
        settings['default_workflow'] = self.default_workflow_combo.currentText()
        settings['validate_workflows'] = self.validate_workflows_check.isChecked()

        # Format settings
        settings['default_input_format'] = self.input_format_combo.currentText()
        settings['default_output_format'] = self.output_format_combo.currentText()
        settings['default_input_colorspace'] = self.input_colorspace_combo.currentText()
        settings['default_output_colorspace'] = self.output_colorspace_combo.currentText()
        settings['use_compression'] = self.compression_check.isChecked()

        # Performance settings
        settings['temp_directory'] = self.temp_dir_edit.text()
        settings['auto_cleanup'] = self.auto_cleanup_check.isChecked()
        settings['max_concurrent_tasks'] = self.max_tasks_spin.value()
        settings['progress_update_interval'] = self.progress_interval_spin.value()
        settings['debug_mode'] = self.debug_check.isChecked()

        return settings
    
    def reset_to_defaults(self):
        """Reset all settings to defaults"""
        self.settings = self.get_default_settings()
        self.load_values()
    
    def accept(self):
        """Accept dialog and save settings, then apply to existing nodes"""
        self.settings = self.save_values()
        self.save_settings(self.settings)
        try:
            # Apply to existing nodes
            for node in nuke.allNodes():
                if not node.knob('server_url'):
                    continue  # not a ComfyUI node
                # Basic settings
                try:
                    node['server_url'].setValue(self.settings.get('server_url', ''))
                    node['timeout'].setValue(int(self.settings.get('timeout', 30)))
                    node['workflow_dir'].setValue(self.settings.get('workflow_directory', ''))
                    node['temp_dir'].setValue(self.settings.get('temp_directory', ''))
                    node['auto_cleanup'].setValue(bool(self.settings.get('auto_cleanup', True)))
                    node['debug_mode'].setValue(bool(self.settings.get('debug_mode', False)))
                except Exception:
                    pass
                # Refresh workflow enum if present
                try:
                    if node.knob('workflow_name'):
                        from ..core.workflow_manager import WorkflowManager
                        manager = WorkflowManager(node['workflow_dir'].value())
                        workflows = manager.scan_workflows()
                        node['workflow_name'].setValues(workflows)
                        default_wf = self.settings.get('default_workflow', '')
                        if default_wf in workflows:
                            node['workflow_name'].setValue(default_wf)
                except Exception as e:
                    print(f"[ComfyUI] Failed to update node workflows: {e}")
        except Exception as e:
            print(f"[ComfyUI] Failed to apply settings to nodes: {e}")
        super().accept()

    @staticmethod
    def get_settings_file_path() -> str:
        """Get path to settings file"""
        nuke_dir = os.path.expanduser("~/.nuke")
        return os.path.join(nuke_dir, "comfyui_settings.json")
    
    @staticmethod
    def get_default_settings() -> Dict[str, Any]:
        """Get default settings"""
        return {
            'server_url': 'http://127.0.0.1:8188',
            'timeout': 30,
            'auto_connect': False,
            # Transfer settings
            'transfer_mode': 'http',
            'shared_nuke_path': '',
            'shared_comfy_path': '',
            'shared_input_subdir': 'input',
            'shared_output_subdir': 'output',
            'shared_cleanup': True,
            # Workflow settings
            'workflow_directory': '',
            'auto_refresh_workflows': True,
            'default_workflow': '',
            'validate_workflows': True,
            # Format settings
            'default_input_format': 'PNG',
            'default_output_format': 'PNG',
            'default_input_colorspace': 'sRGB',
            'default_output_colorspace': 'sRGB',
            'use_compression': True,
            # Performance settings
            'temp_directory': '',
            'auto_cleanup': True,
            'max_concurrent_tasks': 3,
            'progress_update_interval': 1.0,
            'debug_mode': False
        }
    
    @staticmethod
    def load_settings() -> Dict[str, Any]:
        """Load settings from file"""
        settings_file = SettingsDialog.get_settings_file_path()
        
        if os.path.exists(settings_file):
            try:
                with open(settings_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                print(f"Error loading settings: {e}")
        
        return SettingsDialog.get_default_settings()
    
    @staticmethod
    def save_settings(settings: Dict[str, Any]):
        """Save settings to file"""
        settings_file = SettingsDialog.get_settings_file_path()
        
        try:
            # Ensure .nuke directory exists
            nuke_dir = os.path.dirname(settings_file)
            os.makedirs(nuke_dir, exist_ok=True)
            
            with open(settings_file, 'w', encoding='utf-8') as f:
                json.dump(settings, f, indent=2)
        except Exception as e:
            print(f"Error saving settings: {e}")


def show_settings_dialog():
    """Show the settings dialog"""
    dialog = SettingsDialog()
    return dialog.exec_()
