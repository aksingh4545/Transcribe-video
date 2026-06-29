import subprocess
import sys
import os

if __name__ == "__main__":
    print("=" * 60)
    print("      WHISPER GPU VIDEO TRANSCRIBER SERVER STARTING")
    print("=" * 60)
    
    # Path to virtual environment python
    venv_python = os.path.join(os.path.dirname(os.path.abspath(__file__)), "env", "Scripts", "python.exe")
    
    if not os.path.exists(venv_python):
        print(f"Error: Virtual environment python not found at {venv_python}")
        print("Please ensure that 'install_requirements.py' has finished running successfully.")
        sys.exit(1)
        
    cmd = [venv_python, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8080", "--reload"]
    
    print("Server will start at: http://127.0.0.1:8080")
    print("Press Ctrl+C to stop the server.")
    print("-" * 60)
    
    try:
        subprocess.run(cmd)
    except KeyboardInterrupt:
        print("\nStopping server... Goodbye!")
    except Exception as e:
        print(f"\nFailed to start server: {e}")
        sys.exit(1)
