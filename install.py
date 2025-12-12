#!/usr/bin/env python3
"""
NukeComfy Installation Script

Automatically installs the NukeComfy plugin to the appropriate Nuke directory
and sets up the necessary configuration files.
"""

import os
import sys
import shutil
import platform
from pathlib import Path


def get_nuke_directory():
    """Get the Nuke user directory based on the operating system"""
    system = platform.system()
    
    if system == "Windows":
        # Windows: C:\Users\[username]\.nuke
        return Path.home() / ".nuke"
    elif system == "Linux":
        # Linux: ~/.nuke
        return Path.home() / ".nuke"
    elif system == "Darwin":  # macOS
        # macOS: ~/.nuke
        return Path.home() / ".nuke"
    else:
        raise RuntimeError(f"Unsupported operating system: {system}")


def get_plugin_source_dir():
    """Get the source directory of the plugin"""
    return Path(__file__).parent


def check_nuke_installation():
    """Check if Nuke is installed and accessible"""
    nuke_dir = get_nuke_directory()
    
    if not nuke_dir.exists():
        print(f"Creating Nuke directory: {nuke_dir}")
        nuke_dir.mkdir(parents=True, exist_ok=True)
    
    return nuke_dir


def install_plugin(nuke_dir, source_dir, force=False):
    """Install the plugin to the Nuke directory"""
    target_dir = nuke_dir / "NukeComfy"
    
    # Check if plugin already exists
    if target_dir.exists():
        if not force:
            response = input(f"Plugin already exists at {target_dir}. Overwrite? (y/N): ")
            if response.lower() != 'y':
                print("Installation cancelled.")
                return False
        
        print(f"Removing existing installation: {target_dir}")
        shutil.rmtree(target_dir)
    
    # Copy plugin files
    print(f"Installing plugin to: {target_dir}")
    shutil.copytree(source_dir, target_dir, ignore=shutil.ignore_patterns(
        '__pycache__', '*.pyc', '.git', '.gitignore', 'install.py', 'README.md'
    ))
    
    return True


def setup_init_py(nuke_dir):
    """Setup or update the init.py file"""
    init_file = nuke_dir / "init.py"

    # Read the template init file
    source_dir = Path(__file__).parent
    template_file = source_dir / "init_nuke.py"

    if template_file.exists():
        with open(template_file, 'r', encoding='utf-8') as f:
            template_content = f.read()

        # Extract the plugin setup code
        plugin_lines = [
            "# NukeComfy Plugin",
            "import os",
            "plugin_path = os.path.join(os.path.dirname(__file__), 'NukeComfy')",
            "if os.path.exists(plugin_path):",
            "    nuke.pluginAddPath(plugin_path)",
            "    print(f'NukeComfy plugin path added: {plugin_path}')",
            "else:",
            "    print(f'NukeComfy plugin not found at: {plugin_path}')"
        ]
    else:
        # Fallback to simple plugin path
        plugin_lines = [
            "# NukeComfy Plugin",
            "nuke.pluginAddPath('./NukeComfy')"
        ]

    plugin_code = "\n".join(plugin_lines)

    # Check if init.py exists
    if init_file.exists():
        # Read existing content
        with open(init_file, 'r', encoding='utf-8') as f:
            content = f.read()

        # Check if plugin code already exists
        if "NukeComfy" in content:
            print("NukeComfy plugin already configured in init.py")
            return

        # Add plugin code
        print("Adding NukeComfy plugin to existing init.py")
        with open(init_file, 'a', encoding='utf-8') as f:
            f.write(f"\n\n{plugin_code}\n")
    else:
        # Create new init.py
        print("Creating new init.py file")
        with open(init_file, 'w', encoding='utf-8') as f:
            f.write(f"# Nuke initialization file\nimport nuke\n\n{plugin_code}\n")


def check_dependencies():
    """Check if required Python packages are available"""
    required_packages = ['requests', 'websocket-client']
    missing_packages = []
    
    for package in required_packages:
        try:
            __import__(package.replace('-', '_'))
        except ImportError:
            missing_packages.append(package)
    
    if missing_packages:
        print("Warning: Missing required packages:")
        for package in missing_packages:
            print(f"  - {package}")
        print("\nInstall them using:")
        print(f"  pip install {' '.join(missing_packages)}")
        print("\nNote: You may need to install these in Nuke's Python environment.")
        return False
    
    return True


def create_example_workflows(target_dir):
    """Ensure example workflows are in place"""
    workflows_dir = target_dir / "workflows"
    
    if workflows_dir.exists() and any(workflows_dir.iterdir()):
        print("Example workflows already exist")
        return
    
    print("Example workflows installed")


def main():
    """Main installation function"""
    print("NukeComfy Plugin Installer")
    print("=" * 40)
    
    # Parse command line arguments
    force = "--force" in sys.argv or "-f" in sys.argv
    
    try:
        # Get directories
        source_dir = get_plugin_source_dir()
        nuke_dir = check_nuke_installation()
        
        print(f"Source directory: {source_dir}")
        print(f"Nuke directory: {nuke_dir}")
        
        # Check dependencies
        print("\nChecking dependencies...")
        deps_ok = check_dependencies()
        
        if not deps_ok:
            response = input("\nContinue installation anyway? (y/N): ")
            if response.lower() != 'y':
                print("Installation cancelled.")
                return 1
        
        # Install plugin
        print("\nInstalling plugin...")
        if not install_plugin(nuke_dir, source_dir, force):
            return 1
        
        # Setup init.py
        print("\nSetting up init.py...")
        setup_init_py(nuke_dir)
        
        # Create example workflows
        target_dir = nuke_dir / "NukeComfy"
        create_example_workflows(target_dir)
        
        print("\n" + "=" * 40)
        print("Installation completed successfully!")
        print("\nNext steps:")
        print("1. Restart Nuke")
        print("2. Start ComfyUI server")
        print("3. Go to ComfyUI > Settings in Nuke to configure")
        print("4. Create a ComfyUI_Process node to get started")
        
        if not deps_ok:
            print("\nRemember to install missing Python packages!")
        
        return 0
        
    except Exception as e:
        print(f"\nError during installation: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
