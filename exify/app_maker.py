import os
import sys
import subprocess
import shutil

def main():
    print("=" * 50)
    print(" Exify - Windows App Builder")
    print("=" * 50)
    
    # Ensure PyInstaller is installed
    try:
        import PyInstaller
    except ImportError:
        print("Error: PyInstaller is not installed.")
        print("Please run: pip install pyinstaller")
        sys.exit(1)
        
    script_dir = os.path.dirname(os.path.abspath(__file__))
    app_script = os.path.join(script_dir, "app.py")
    
    if not os.path.exists(app_script):
        print(f"Error: Could not find app.py at {app_script}")
        sys.exit(1)
        
    print("Building application using PyInstaller...")
    print("This will create a standalone executable in the 'PixelsEditor_App' folder.")
    
    # Clean up previous builds if they exist
    for dir_name in ["build", "dist", "PixelsEditor_App"]:
        path = os.path.join(script_dir, dir_name)
        if os.path.exists(path):
            shutil.rmtree(path, ignore_errors=True)
            
    spec_path = os.path.join(script_dir, "Exify.spec")
    if os.path.exists(spec_path):
        os.remove(spec_path)
    
    # PyInstaller arguments
    args = [
        "pyinstaller",
        "--noconfirm",
        "--windowed",
        "--onefile",
        "--name=Exify",
        f"--add-data=index.html;.",
        f"--add-data=script.js;.",
        f"--add-data=style.css;.",
        f"--add-data=fonts.css;.",
        f"--add-data=logo-white.png;.",
        f"--add-data=logo-black.png;.",
        "--exclude-module=numpy",
        "--exclude-module=pandas",
        "--exclude-module=PyQt5",
        "--exclude-module=PySide2",
        "--exclude-module=PyQt6",
        "--exclude-module=PySide6",
        "app.py"
    ]
    
    # Run PyInstaller
    result = subprocess.run(args, cwd=script_dir)
    
    if result.returncode == 0:
        print("\nCleaning up build artifacts...")
        exe_path = os.path.join(script_dir, "dist", "Exify.exe")
        pixels_dir = os.path.dirname(script_dir)
        final_path = os.path.join(pixels_dir, "Exify.exe")
        
        if os.path.exists(exe_path):
            if os.path.exists(final_path):
                os.remove(final_path)
            shutil.move(exe_path, final_path)
            
        shutil.rmtree(os.path.join(script_dir, "build"), ignore_errors=True)
        shutil.rmtree(os.path.join(script_dir, "dist"), ignore_errors=True)
        if os.path.exists(spec_path):
            os.remove(spec_path)
            
        print("\n" + "=" * 50)
        print(" Build Successful!")
        print("=" * 50)
        print(f"You can find your Windows app at: {final_path}")
        print("Run 'Exify.exe' to launch the app.")
        print("Note: To make it work fully, ensure 'exiftool' is installed on the target machine,")
        print("or copy 'exiftool.exe' into the same folder as 'Exify.exe'.")
    else:
        print("\n" + "=" * 50)
        print(" Build Failed!")
        print("=" * 50)
        print("Please check the PyInstaller output above for errors.")

if __name__ == "__main__":
    main()
