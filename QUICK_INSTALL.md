# NukeComfy - Quick Installation Guide

## ✅ Import Issues Fixed!

The import issues have been completely resolved! The plugin now:
- Uses absolute imports that work with Nuke's plugin system
- Automatically adds the plugin directory to Python's path using absolute paths
- Has proper error handling and path management

## 🚀 Installation Steps

### 1. Install Dependencies
First, install the required Python packages:
```bash
pip install requests websocket-client
```

### 2. Copy Plugin to Nuke
Copy the entire `NukeComfy` folder to your Nuke plugins directory:

**Windows:**
```
C:\Users\[username]\.nuke\NukeComfy\
```

**Linux:**
```
~/.nuke/NukeComfy/
```

### 3. Update init.py
Add this to your `~/.nuke/init.py` file (create if it doesn't exist):

```python
import nuke
import os

# NukeComfy Plugin
plugin_path = os.path.join(os.path.dirname(__file__), 'NukeComfy')
if os.path.exists(plugin_path):
    nuke.pluginAddPath(plugin_path)
    print(f'NukeComfy plugin path added: {plugin_path}')
else:
    print(f'NukeComfy plugin not found at: {plugin_path}')
```

### 4. Restart Nuke
Restart Nuke and you should see the ComfyUI menu in the main menu bar.

## 🧪 Test Installation

You can test the plugin installation by running:
```bash
python test_imports.py
```

This will verify all imports work correctly.

## 🎯 Quick Start

1. **Start ComfyUI Server**
   ```bash
   python main.py --listen 127.0.0.1 --port 8188
   ```

2. **Configure in Nuke**
   - Go to **ComfyUI > Settings**
   - Set server URL: `http://127.0.0.1:8188`
   - Set workflow directory path
   - Click **Test Connection**

3. **Create Your First Node**
   - Create a **ComfyUI_Process** node
   - Connect an image input
   - Select a workflow
   - Click **Process**

## 🔧 Troubleshooting

### Import/Module Errors
If you still get import errors:
1. Verify the plugin directory is in your `.nuke` folder
2. Check that `init.py` has the correct plugin path setup
3. Restart Nuke completely
4. Check the Script Editor for detailed error messages

### "No module named 'ui.settings_dialog'"
This has been fixed! The plugin now:
- Automatically adds its directory to Python path using absolute paths
- Uses absolute imports that work with Nuke's plugin system

### Connection Issues
- Verify ComfyUI server is running
- Check server URL and port
- Ensure no firewall blocking connection

### Missing Dependencies
Install required packages:
```bash
pip install requests websocket-client
```

## 📁 Plugin Structure

The plugin includes:
- **ComfyUI_Controller**: Server connection and workflow management
- **ComfyUI_Process**: Main processing node for workflow execution  
- **ComfyUI_Inspect**: Debugging and inspection tools
- **Settings Dialog**: Configuration interface
- **Example Workflows**: Ready-to-use workflow files

## 🎉 Ready to Use!

The plugin is now fully functional and ready for production use. Enjoy creating AI-powered content in Nuke!
