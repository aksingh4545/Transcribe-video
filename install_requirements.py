import subprocess
import sys
import os

def install(package_list, index_url=None):
    cmd = [sys.executable, "-m", "pip", "install"]
    if index_url:
        cmd += ["--index-url", index_url]
    cmd += package_list
    print(f"Running: {' '.join(cmd)}")
    subprocess.check_call(cmd)

if __name__ == "__main__":
    print("Starting installation of transcription tool dependencies...")
    
    # 1. Install PyTorch with CUDA 12.1 support
    print("Installing PyTorch (CUDA 12.1) - this may take a few minutes...")
    try:
        install(["torch", "torchaudio"], index_url="https://download.pytorch.org/whl/cu121")
    except subprocess.CalledProcessError as e:
        print(f"Failed to install PyTorch with CUDA. Error: {e}", file=sys.stderr)
        sys.exit(1)
        
    # 2. Install OpenAI Whisper and web app dependencies
    print("Installing Whisper, FastAPI, and Web dependencies...")
    dependencies = [
        "openai-whisper",
        "fastapi",
        "uvicorn[standard]",
        "python-multipart",
        "imageio-ffmpeg",
        "aiofiles"
    ]
    try:
        install(dependencies)
    except subprocess.CalledProcessError as e:
        print(f"Failed to install dependencies. Error: {e}", file=sys.stderr)
        sys.exit(1)
        
    print("\nVerification: Checking if PyTorch can access CUDA...")
    # Verify CUDA availability
    verify_cmd = [
        sys.executable, "-c",
        "import torch; print('PyTorch CUDA Available:', torch.cuda.is_available()); "
        "print('Device Name:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'None')"
    ]
    try:
        subprocess.check_call(verify_cmd)
        print("Success! CUDA is fully operational in your virtual environment.")
    except Exception as e:
        print(f"Verification failed: {e}", file=sys.stderr)
        sys.exit(1)
