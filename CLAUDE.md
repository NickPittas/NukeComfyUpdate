# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

NukeComfy is a Nuke 16 plugin that integrates ComfyUI (AI image generation framework) with The Foundry's Nuke compositing software. Artists can send frames/sequences from Nuke to ComfyUI workflows and receive AI-generated results back into their compositions.

## Architecture

```
NukeComfy/
├── core/                    # API communication & workflow management
│   ├── comfyui_connector.py # HTTP/WebSocket client with retry logic
│   ├── workflow_manager.py  # Workflow discovery & parameter extraction
│   ├── image_utils.py       # Image format conversion (PNG/EXR/JPEG)
│   └── job_manager.py       # Job queue management with persistence
├── nodes/                   # Custom Nuke node implementations
│   ├── base_node.py         # Base class with shared functionality
│   ├── comfyui_controller.py# Connection & workflow management node
│   ├── comfyui_process.py   # Main processing node (frame/sequence)
│   └── comfyui_inspect.py   # Debug & inspection node (hidden)
├── ui/                      # PySide6 UI components
│   ├── settings_dialog.py   # Settings dialog with transfer options
│   └── queue_manager.py     # Job queue management UI
├── utils/                   # Helper modules
│   ├── file_utils.py        # Temp file & path handling
│   ├── progress_utils.py    # Progress tracking & background tasks
│   ├── validation_utils.py  # Input validation
│   └── logging_utils.py     # Centralized logging system
├── workflows/               # Example ComfyUI workflows (33 included)
├── menu.py                  # Nuke UI integration & menu callbacks
└── install.py               # Automated installation script
```

## Two Main Node Types

- **ComfyUI_Controller**: Server connection, workflow discovery, queue monitoring
- **ComfyUI_Process**: Core processing node with modes: Single Frame, Frame Sequence, First-Last Interpolation, Video Generation

Note: `comfyui_inspect.py` exists for debugging but is hidden from menus.

## Key Features

### Output Naming & Versioning
- Custom filename patterns with tokens: `[workflow]`, `[frame]`, `[date]`, `[time]`, `[version]`, `[seed]`
- Automatic version tracking with optional auto-increment
- Version metadata saved to `versions.json` for render history

### Job Queue Management
- Queue multiple jobs with priority levels (Urgent, High, Normal, Low)
- Pause, resume, cancel, and retry jobs
- Persistent job queue across sessions
- Queue Manager UI accessible from ComfyUI menu

### Connection Features
- Exponential backoff retry logic for network resilience
- Enhanced WebSocket message handling (progress, status, errors)
- Health monitoring with connection status tracking
- Support for HTTP upload/download or shared folder transfer modes

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run automated installation to ~/.nuke/
python install.py

# Run functional tests
python test_plugin.py
```

## Key Technical Details

**Communication:**
- HTTP/REST for workflow execution, image upload/download, queue management
- WebSocket for real-time progress updates with message type handling
- Exponential backoff retry with configurable max retries
- Falls back to `urllib` if `requests` unavailable

**Threading:**
- Non-blocking operations to preserve Nuke UI responsiveness
- Uses `nuke.executeInMainThread()` for UI updates from background threads
- Queue-based async communication with job manager

**Settings:** Stored in `~/.nuke/comfyui_settings.json`

**Transfer Modes:**
- HTTP: Upload/download via ComfyUI API (works across networks)
- Shared Folder: Direct filesystem access (faster for local setups)

**File Formats:** PNG (preferred for compatibility), EXR (for quality/alpha), JPEG (lossy)

**Output Directory:** Results are automatically saved to `<nuke_script_dir>/comfyui/`. The Nuke script must be saved before processing.

## Development Notes

- Extend `BaseComfyUINode` class when adding new nodes
- Place new workflows as JSON files in `workflows/` directory
- Uses `sys.path` insertion for Nuke's plugin system with absolute imports
- All UI operations must be thread-safe using Nuke's main thread execution
- Use `NukeComfy.utils.logging_utils` for consistent logging
- Job manager is a singleton accessible via `get_job_manager()`

## API Compatibility

The connector handles various ComfyUI WebSocket message types:
- `progress`: Step-by-step progress updates
- `status`: Queue status changes
- `executing`: Node execution tracking
- `executed`: Completion notifications
- `execution_start`/`execution_cached`: Workflow lifecycle
- `execution_error`: Error handling with details
