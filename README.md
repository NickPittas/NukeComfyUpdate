# NukeComfy - Nuke 16 Plugin for ComfyUI Integration

A comprehensive Nuke 16 plugin that provides seamless integration with ComfyUI, allowing artists to send frames and sequences to ComfyUI workflows and receive generated results back into the Nuke node graph.

## Features

### 🎯 Core Functionality
- **Bidirectional Communication**: Send images from Nuke to ComfyUI and receive results back automatically
- **Multiple Processing Modes**: Single frame, frame sequences, first-last interpolation, and video generation
- **Dynamic Parameter Loading**: Automatically extract and expose workflow parameters in Nuke's UI
- **Real-time Progress Tracking**: Monitor ComfyUI execution progress with live updates

### 🔧 Node Types
- **ComfyUI_Controller**: Manage server connections and workflow selection
- **ComfyUI_Process**: Main processing node for workflow execution
- **ComfyUI_Inspect**: Debug and inspect ComfyUI outputs and server status

### 🎨 Workflow Support
- **Text-to-Image**: Generate images from text prompts
- **Image-to-Image**: Transform existing images with AI
- **Inpainting/Outpainting**: Fill or extend image areas using alpha masks
- **Frame Interpolation**: Generate intermediate frames between keyframes
- **Video Generation**: Create video sequences from image inputs

### 🛠️ Technical Features
- **Cross-platform Compatibility**: Works on Windows and Linux
- **Multiple Image Formats**: Support for PNG, EXR, JPEG with proper colorspace handling
- **Automatic File Management**: Temporary file handling with cleanup
- **Error Handling**: Comprehensive error reporting and recovery
- **Settings Management**: Persistent configuration with user-friendly dialog

## Installation

### Prerequisites
- **Nuke 16.x** (required for PySide6 support)
- ComfyUI server running locally or on network
- Python packages: `requests`, `websocket-client`
- **PySide6** (included with Nuke 16+)

### Installation Steps

1. **Download the Plugin**
   ```bash
   git clone https://github.com/your-repo/nukecomfy.git
   cd nukecomfy
   ```

2. **Copy to Nuke Plugin Directory**
   
   **Windows:**
   ```
   Copy the entire folder to:
   C:\Users\[username]\.nuke\NukeComfy\
   ```
   
   **Linux:**
   ```
   Copy the entire folder to:
   ~/.nuke/NukeComfy/
   ```

3. **Add to init.py**
   Add this line to your Nuke `init.py` file:
   ```python
   nuke.pluginAddPath('./NukeComfy')
   ```

4. **Restart Nuke**
   The ComfyUI menu should appear in the main menu bar and node creation menu.

## Quick Start

### 1. Setup ComfyUI Server
Ensure ComfyUI is running and accessible:
```bash
# Default ComfyUI startup
python main.py --listen 127.0.0.1 --port 8188
```

### 2. Configure Connection
1. Go to **ComfyUI > Settings** in Nuke's main menu
2. Set the server URL (default: `http://127.0.0.1:8188`)
3. Set the workflow directory path
4. Click **Test Connection** to verify

### 3. Create Your First Node
1. Create a **ComfyUI_Process** node from the **ComfyUI** menu
2. Connect an image input (Read node, etc.)
3. Select a workflow from the dropdown
4. Click **Load Parameters** to see workflow-specific controls
5. Adjust parameters as needed
6. Click **Process** to execute

## Usage Guide

### ComfyUI_Controller Node
The controller manages your connection to ComfyUI and provides server monitoring.

**Key Features:**
- Server connection management
- Workflow discovery and loading
- Queue monitoring and control
- System information display

**Workflow:**
1. Set server URL and workflow directory
2. Click **Refresh Workflows** to scan for available workflows
3. Select a workflow and click **Load Workflow** to see details
4. Enable **Monitor Server** for real-time queue updates

### ComfyUI_Process Node
The main processing node handles workflow execution and result integration.

**Processing Modes:**
- **Single Frame**: Process current frame only
- **Frame Sequence**: Process multiple frames individually
- **First-Last Interpolation**: Generate frames between first and last
- **Video Generation**: Create video from image sequence

**Parameters:**
- **Workflow**: Select ComfyUI workflow to execute
- **Input Format**: PNG, EXR, or JPEG for sending to ComfyUI
- **Output Format**: Format for received results
- **Colorspace**: Input and output colorspace handling
- **Replace Input**: Whether to replace input with ComfyUI result

**Workflow:**
1. Connect input image/sequence
2. Select workflow and load parameters
3. Adjust workflow-specific parameters
4. Choose processing mode and frame range
5. Click **Process** or **Process Range**

### ComfyUI_Inspect Node
Debug and inspect ComfyUI operations for troubleshooting.

**Inspection Modes:**
- **Server Status**: Connection and system information
- **Queue Status**: Current queue and running tasks
- **Workflow Analysis**: Analyze workflow structure and parameters
- **History**: View execution history and results
- **Object Info**: Available ComfyUI node types

## Workflow Creation

### Basic Workflow Structure
ComfyUI workflows are JSON files that define the processing pipeline. The plugin automatically detects configurable parameters.

### Parameter Detection
The plugin automatically extracts these parameter types:
- **Sampler Settings**: seed, steps, cfg, sampler_name, scheduler
- **Text Prompts**: positive and negative prompts
- **Model Settings**: checkpoint selection
- **Image Inputs**: input images and masks
- **Dimensions**: width, height, batch_size

### Example Workflow
See the included example workflows in the `workflows/` directory:
- `text_to_image_basic.json`: Basic text-to-image generation
- `image_to_image.json`: Image transformation
- `inpainting.json`: Inpainting with mask support

## Advanced Features

### Custom Parameter Mapping
You can customize how parameters are extracted and displayed by modifying the `WorkflowManager` class.

### Batch Processing
Use the **Process Range** feature to process multiple frames:
1. Set frame range in node or use script range
2. Select appropriate processing mode
3. Monitor progress in the progress bar

### Alpha Channel Support
Enable **Send Alpha as Mask** to automatically extract and send alpha channels as mask images for inpainting workflows.

### Performance Optimization
- Use appropriate image formats (PNG for compatibility, EXR for quality)
- Enable auto-cleanup to manage disk space
- Adjust timeout settings for large operations
- Use temporary directory on fast storage

## Troubleshooting

### Common Issues

**Connection Failed**
- Verify ComfyUI server is running
- Check server URL and port
- Ensure no firewall blocking connection

**Workflow Not Loading**
- Check workflow file format (must be valid JSON)
- Verify workflow directory path
- Ensure workflow contains required nodes

**Processing Errors**
- Check ComfyUI server logs for detailed errors
- Verify input image format compatibility
- Ensure sufficient disk space for temporary files

**Performance Issues**
- Reduce image resolution for faster processing
- Use PNG format for better compatibility
- Check ComfyUI server resources (GPU memory, etc.)

### Debug Mode
Enable debug mode in settings to get detailed logging:
1. Go to **ComfyUI > Settings**
2. Check **Enable debug logging** in Performance tab
3. Check Nuke's Script Editor for detailed messages

## API Reference

### Core Classes
- `ComfyUIConnector`: HTTP communication with ComfyUI server
- `WorkflowManager`: Workflow loading and parameter extraction
- `ImageConverter`: Image format conversion between Nuke and ComfyUI
- `BaseComfyUINode`: Base class for all ComfyUI nodes

### Settings
Settings are stored in `~/.nuke/comfyui_settings.json` and include:
- Server connection settings
- Default file formats and colorspaces
- Performance preferences
- Workflow directories

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Support

For issues and questions:
- Check the troubleshooting section above
- Review ComfyUI server logs
- Submit issues on GitHub with detailed error information

## Changelog

### Version 1.0.0
- Initial release
- Basic ComfyUI integration
- Three main node types
- Workflow parameter extraction
- Cross-platform support
