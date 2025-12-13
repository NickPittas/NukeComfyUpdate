"""
Image Conversion Utilities

Handles conversion between Nuke image formats and ComfyUI-compatible formats
including proper color space handling, frame extraction, and temporary file management.
"""

import os
import tempfile
import shutil
from typing import Optional, Tuple, List
import nuke
import nukescripts


class ImageConverter:
    """Handles image format conversion between Nuke and ComfyUI"""
    
    def __init__(self, temp_dir: str = None):
        """
        Initialize image converter
        
        Args:
            temp_dir: Directory for temporary files (uses system temp if None)
        """
        self.temp_dir = temp_dir or tempfile.gettempdir()
        self.temp_files = []  # Track temporary files for cleanup
        
    def nuke_to_comfy_image(self, node: nuke.Node, frame: int = None, 
                           format: str = 'png', colorspace: str = 'sRGB') -> Optional[str]:
        """
        Convert Nuke node output to ComfyUI-compatible image file
        
        Args:
            node: Nuke node to extract image from
            frame: Frame number (uses current frame if None)
            format: Output format ('png', 'exr', 'jpg')
            colorspace: Target colorspace
            
        Returns:
            Path to temporary image file or None if failed
        """
        if not node:
            print("No node provided for image conversion")
            return None
            
        try:
            # Use current frame if not specified
            if frame is None:
                frame = int(nuke.frame())
            
            # Create temporary file
            temp_file = self._create_temp_file(format)
            
            # Create Write node for export
            write_node = nuke.createNode('Write', inpanel=False)
            write_node.setInput(0, node)
            # Use forward slashes for Nuke compatibility on Windows
            write_node['file'].setValue(temp_file.replace('\\', '/'))

            # Ensure alpha channel is written when available
            try:
                if write_node.knob('channels'):
                    write_node['channels'].setValue('rgba')
            except Exception:
                pass

            # Set format-specific parameters
            if format.lower() == 'png':
                write_node['file_type'].setValue('png')
                if write_node.knob('datatype'):
                    write_node['datatype'].setValue('8 bit')
                if colorspace and write_node.knob('colorspace'):
                    try:
                        vals = list(write_node['colorspace'].values())
                        target = colorspace
                        if target.lower() in ('rec709', 'rec.709', 'bt709', 'bt.709'):
                            match = next((v for v in vals if '709' in str(v)), None)
                            target = match or target
                        elif target.lower() in ('srgb',):
                            match = next((v for v in vals if str(v).lower() == 'srgb' or 'srgb' in str(v).lower()), None)
                            target = match or target
                        if target in vals:
                            write_node['colorspace'].setValue(target)
                    except Exception:
                        pass
            elif format.lower() == 'exr':
                write_node['file_type'].setValue('exr')
                if write_node.knob('datatype'):
                    write_node['datatype'].setValue('16 bit half')
                if write_node.knob('compression'):
                    write_node['compression'].setValue('Zip (1 scanline)')
            elif format.lower() in ['jpg', 'jpeg']:
                write_node['file_type'].setValue('jpeg')
                if write_node.knob('_jpeg_quality'):
                    write_node['_jpeg_quality'].setValue(0.95)
                if colorspace and write_node.knob('colorspace'):
                    try:
                        vals = list(write_node['colorspace'].values())
                        target = colorspace
                        if target.lower() in ('rec709', 'rec.709', 'bt709', 'bt.709'):
                            match = next((v for v in vals if '709' in str(v)), None)
                            target = match or target
                        elif target.lower() in ('srgb',):
                            match = next((v for v in vals if str(v).lower() == 'srgb' or 'srgb' in str(v).lower()), None)
                            target = match or target
                        if target in vals:
                            write_node['colorspace'].setValue(target)
                    except Exception:
                        pass

            # Execute write
            nuke.execute(write_node, frame, frame)
            
            # Clean up write node
            nuke.delete(write_node)
            
            # Verify file was created
            if os.path.exists(temp_file):
                self.temp_files.append(temp_file)
                return temp_file
            else:
                print(f"Failed to create temporary image file: {temp_file}")
                return None
                
        except Exception as e:
            print(f"Error converting Nuke image: {e}")
            return None
    
    def comfy_to_nuke_image(self, image_path: str, target_node: nuke.Node = None,
                           colorspace: str = 'sRGB') -> Optional[nuke.Node]:
        """
        Import ComfyUI image into Nuke
        
        Args:
            image_path: Path to image file from ComfyUI
            target_node: Existing node to replace (creates new Read node if None)
            colorspace: Source colorspace
            
        Returns:
            Nuke Read node or None if failed
        """
        if not os.path.exists(image_path):
            print(f"Image file not found: {image_path}")
            return None
            
        try:
            if target_node and target_node.Class() == 'Read':
                # Update existing Read node
                read_node = target_node
                # Use forward slashes for Nuke compatibility
                read_node['file'].setValue(image_path.replace('\\', '/'))
            else:
                # Create new Read node
                read_node = nuke.createNode('Read', inpanel=False)
                # Name node from filename so versions don't collide in the nodegraph.
                try:
                    base = os.path.splitext(os.path.basename(image_path))[0]
                    safe = ''.join(c if (c.isalnum() or c == '_') else '_' for c in base).strip('_')
                    if not safe:
                        safe = 'ComfyUI_Result'
                    if len(safe) > 60:
                        safe = safe[:60]
                    read_node.setName(f"ComfyUI_{safe}")
                except Exception:
                    read_node.setName('ComfyUI_Result')
                # Use forward slashes for Nuke compatibility
                read_node['file'].setValue(image_path.replace('\\', '/'))
            
            # Set colorspace
            if colorspace:
                read_node['colorspace'].setValue(colorspace)
            
            # Auto-detect format settings
            file_ext = os.path.splitext(image_path)[1].lower()
            if file_ext == '.exr':
                read_node['raw'].setValue(True)
            
            return read_node
            
        except Exception as e:
            print(f"Error importing ComfyUI image: {e}")
            return None
    
    def extract_frame_sequence(self, node: nuke.Node, frame_range: Tuple[int, int],
                              format: str = 'png', colorspace: str = 'sRGB') -> List[str]:
        """
        Extract a sequence of frames from Nuke node
        
        Args:
            node: Nuke node to extract frames from
            frame_range: Tuple of (start_frame, end_frame)
            format: Output format
            colorspace: Target colorspace
            
        Returns:
            List of temporary image file paths
        """
        if not node:
            return []
            
        start_frame, end_frame = frame_range
        frame_paths = []
        
        try:
            for frame in range(start_frame, end_frame + 1):
                frame_path = self.nuke_to_comfy_image(node, frame, format, colorspace)
                if frame_path:
                    frame_paths.append(frame_path)
                else:
                    print(f"Failed to extract frame {frame}")
                    
        except Exception as e:
            print(f"Error extracting frame sequence: {e}")
            
        return frame_paths
    
    def create_sequence_from_images(self, image_paths: List[str], 
                                   output_path: str = None) -> Optional[str]:
        """
        Create a Nuke-compatible image sequence from individual images
        
        Args:
            image_paths: List of image file paths
            output_path: Base path for sequence (auto-generated if None)
            
        Returns:
            Sequence path pattern or None if failed
        """
        if not image_paths:
            return None
            
        try:
            if output_path is None:
                output_path = self._create_temp_sequence_path()
            
            # Copy images to sequence format
            for i, image_path in enumerate(image_paths):
                if os.path.exists(image_path):
                    frame_num = i + 1
                    ext = os.path.splitext(image_path)[1]
                    sequence_file = f"{output_path}.{frame_num:04d}{ext}"
                    shutil.copy2(image_path, sequence_file)
                    self.temp_files.append(sequence_file)
            
            # Return sequence pattern
            ext = os.path.splitext(image_paths[0])[1]
            return f"{output_path}.#####{ext}"
            
        except Exception as e:
            print(f"Error creating image sequence: {e}")
            return None
    
    def extract_alpha_mask(self, node: nuke.Node, frame: int = None) -> Optional[str]:
        """
        Extract alpha channel as a separate mask image
        
        Args:
            node: Nuke node with alpha channel
            frame: Frame number
            
        Returns:
            Path to alpha mask image or None if failed
        """
        if not node:
            return None
            
        try:
            # Use current frame if not specified
            if frame is None:
                frame = int(nuke.frame())
            
            # Create Shuffle node to extract alpha
            shuffle_node = nuke.createNode('Shuffle', inpanel=False)
            shuffle_node.setInput(0, node)
            shuffle_node['in'].setValue('alpha')
            shuffle_node['out'].setValue('rgb')
            
            # Convert to image
            mask_path = self.nuke_to_comfy_image(shuffle_node, frame, 'png', 'linear')
            
            # Clean up shuffle node
            nuke.delete(shuffle_node)
            
            return mask_path
            
        except Exception as e:
            print(f"Error extracting alpha mask: {e}")
            return None
    
    def get_image_info(self, node: nuke.Node) -> dict:
        """
        Get image information from Nuke node
        
        Args:
            node: Nuke node to analyze
            
        Returns:
            Dictionary with image information
        """
        info = {
            'width': 0,
            'height': 0,
            'channels': 0,
            'format': '',
            'colorspace': '',
            'frame_range': (0, 0)
        }
        
        try:
            if node:
                format_obj = node.format()
                if format_obj:
                    info['width'] = format_obj.width()
                    info['height'] = format_obj.height()
                
                info['channels'] = node.channels()
                
                if hasattr(node, 'colorspace'):
                    info['colorspace'] = node['colorspace'].value()
                
                # Get frame range for Read nodes
                if node.Class() == 'Read':
                    first_frame = node['first'].value()
                    last_frame = node['last'].value()
                    info['frame_range'] = (int(first_frame), int(last_frame))
                
        except Exception as e:
            print(f"Error getting image info: {e}")
            
        return info
    
    def _create_temp_file(self, format: str) -> str:
        """Create temporary file with appropriate extension"""
        ext = format.lower()
        if ext == 'jpg':
            ext = 'jpeg'
        
        temp_file = tempfile.NamedTemporaryFile(
            suffix=f'.{ext}',
            dir=self.temp_dir,
            delete=False
        )
        temp_file.close()
        return temp_file.name
    
    def _create_temp_sequence_path(self) -> str:
        """Create temporary sequence base path"""
        temp_dir = tempfile.mkdtemp(dir=self.temp_dir)
        return os.path.join(temp_dir, 'sequence')
    
    def cleanup_temp_files(self):
        """Clean up all temporary files created by this converter"""
        for temp_file in self.temp_files:
            try:
                if os.path.exists(temp_file):
                    os.remove(temp_file)
            except Exception as e:
                print(f"Error cleaning up temp file {temp_file}: {e}")
        
        self.temp_files.clear()
    
    def __del__(self):
        """Cleanup on destruction"""
        self.cleanup_temp_files()
