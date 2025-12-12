"""
File Management Utilities

Handles file operations for the ComfyUI plugin including:
- Temporary file management
- Path validation and normalization
- File format detection and conversion
- Cross-platform compatibility
"""

import os
import tempfile
import shutil
import glob
from typing import List, Optional, Tuple
import nuke


class FileManager:
    """Manages file operations for ComfyUI plugin"""
    
    def __init__(self, temp_dir: str = None):
        """
        Initialize file manager
        
        Args:
            temp_dir: Custom temporary directory (uses system temp if None)
        """
        self.temp_dir = temp_dir or tempfile.gettempdir()
        self.temp_files = []
        self.temp_dirs = []
        
        # Ensure temp directory exists
        os.makedirs(self.temp_dir, exist_ok=True)
    
    def create_temp_file(self, suffix: str = '', prefix: str = 'comfyui_', 
                        content: bytes = None) -> str:
        """
        Create a temporary file
        
        Args:
            suffix: File extension (e.g., '.png', '.json')
            prefix: Filename prefix
            content: Optional content to write to file
            
        Returns:
            Path to temporary file
        """
        temp_file = tempfile.NamedTemporaryFile(
            suffix=suffix,
            prefix=prefix,
            dir=self.temp_dir,
            delete=False
        )
        
        if content:
            temp_file.write(content)
        
        temp_file.close()
        self.temp_files.append(temp_file.name)
        return temp_file.name
    
    def create_temp_dir(self, prefix: str = 'comfyui_') -> str:
        """
        Create a temporary directory
        
        Args:
            prefix: Directory name prefix
            
        Returns:
            Path to temporary directory
        """
        temp_dir = tempfile.mkdtemp(prefix=prefix, dir=self.temp_dir)
        self.temp_dirs.append(temp_dir)
        return temp_dir
    
    def normalize_path(self, path: str) -> str:
        """
        Normalize path for cross-platform compatibility
        
        Args:
            path: Input path
            
        Returns:
            Normalized path
        """
        if not path:
            return ""
        
        # Expand user directory
        path = os.path.expanduser(path)
        
        # Normalize path separators
        path = os.path.normpath(path)
        
        # Convert to absolute path if relative
        if not os.path.isabs(path):
            path = os.path.abspath(path)
        
        return path
    
    def validate_path(self, path: str, must_exist: bool = True) -> bool:
        """
        Validate file or directory path
        
        Args:
            path: Path to validate
            must_exist: Whether path must exist
            
        Returns:
            True if path is valid
        """
        if not path:
            return False
        
        normalized_path = self.normalize_path(path)
        
        if must_exist:
            return os.path.exists(normalized_path)
        else:
            # Check if parent directory exists
            parent_dir = os.path.dirname(normalized_path)
            return os.path.exists(parent_dir)
    
    def get_file_extension(self, path: str) -> str:
        """
        Get file extension from path
        
        Args:
            path: File path
            
        Returns:
            File extension (including dot)
        """
        return os.path.splitext(path)[1].lower()
    
    def is_image_file(self, path: str) -> bool:
        """
        Check if file is a supported image format
        
        Args:
            path: File path
            
        Returns:
            True if file is an image
        """
        image_extensions = {'.png', '.jpg', '.jpeg', '.exr', '.tiff', '.tif', '.bmp'}
        return self.get_file_extension(path) in image_extensions
    
    def is_workflow_file(self, path: str) -> bool:
        """
        Check if file is a ComfyUI workflow
        
        Args:
            path: File path
            
        Returns:
            True if file is a workflow
        """
        workflow_extensions = {'.json', '.workflow'}
        return self.get_file_extension(path) in workflow_extensions
    
    def find_files(self, directory: str, pattern: str = "*", 
                   recursive: bool = False) -> List[str]:
        """
        Find files matching pattern in directory
        
        Args:
            directory: Directory to search
            pattern: File pattern (e.g., "*.png")
            recursive: Search subdirectories
            
        Returns:
            List of matching file paths
        """
        if not os.path.exists(directory):
            return []
        
        if recursive:
            search_pattern = os.path.join(directory, "**", pattern)
            return glob.glob(search_pattern, recursive=True)
        else:
            search_pattern = os.path.join(directory, pattern)
            return glob.glob(search_pattern)
    
    def find_workflows(self, directory: str) -> List[str]:
        """
        Find ComfyUI workflow files in directory
        
        Args:
            directory: Directory to search
            
        Returns:
            List of workflow file paths
        """
        workflow_files = []
        
        # Search for .json files
        json_files = self.find_files(directory, "*.json")
        workflow_files.extend(json_files)
        
        # Search for .workflow files
        workflow_files_ext = self.find_files(directory, "*.workflow")
        workflow_files.extend(workflow_files_ext)
        
        return sorted(workflow_files)
    
    def copy_file(self, src: str, dst: str) -> bool:
        """
        Copy file from source to destination
        
        Args:
            src: Source file path
            dst: Destination file path
            
        Returns:
            True if successful
        """
        try:
            # Ensure destination directory exists
            dst_dir = os.path.dirname(dst)
            os.makedirs(dst_dir, exist_ok=True)
            
            shutil.copy2(src, dst)
            return True
        except Exception as e:
            print(f"Error copying file: {e}")
            return False
    
    def move_file(self, src: str, dst: str) -> bool:
        """
        Move file from source to destination
        
        Args:
            src: Source file path
            dst: Destination file path
            
        Returns:
            True if successful
        """
        try:
            # Ensure destination directory exists
            dst_dir = os.path.dirname(dst)
            os.makedirs(dst_dir, exist_ok=True)
            
            shutil.move(src, dst)
            return True
        except Exception as e:
            print(f"Error moving file: {e}")
            return False
    
    def get_file_size(self, path: str) -> int:
        """
        Get file size in bytes
        
        Args:
            path: File path
            
        Returns:
            File size in bytes, -1 if error
        """
        try:
            return os.path.getsize(path)
        except Exception:
            return -1
    
    def get_file_info(self, path: str) -> dict:
        """
        Get comprehensive file information
        
        Args:
            path: File path
            
        Returns:
            Dictionary with file information
        """
        info = {
            'path': path,
            'exists': False,
            'size': -1,
            'extension': '',
            'is_image': False,
            'is_workflow': False,
            'modified_time': None
        }
        
        try:
            if os.path.exists(path):
                info['exists'] = True
                info['size'] = os.path.getsize(path)
                info['extension'] = self.get_file_extension(path)
                info['is_image'] = self.is_image_file(path)
                info['is_workflow'] = self.is_workflow_file(path)
                info['modified_time'] = os.path.getmtime(path)
        except Exception as e:
            print(f"Error getting file info: {e}")
        
        return info
    
    def cleanup_temp_files(self):
        """Clean up all temporary files and directories"""
        # Clean up temporary files
        for temp_file in self.temp_files:
            try:
                if os.path.exists(temp_file):
                    os.remove(temp_file)
            except Exception as e:
                print(f"Error removing temp file {temp_file}: {e}")
        
        # Clean up temporary directories
        for temp_dir in self.temp_dirs:
            try:
                if os.path.exists(temp_dir):
                    shutil.rmtree(temp_dir)
            except Exception as e:
                print(f"Error removing temp directory {temp_dir}: {e}")
        
        self.temp_files.clear()
        self.temp_dirs.clear()
    
    def __del__(self):
        """Cleanup on destruction"""
        self.cleanup_temp_files()
