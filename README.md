# Whisper GPU Video Transcriber 🚀

A premium, GPU-accelerated local web application for transcribing and translating video and audio files using OpenAI's Whisper model on NVIDIA GPUs via PyTorch CUDA.

This application is custom-built to leverage your **NVIDIA GeForce RTX 3050 Laptop GPU (6GB VRAM)** for fast, local transcription instead of running on the CPU.

---

## Features ✨

* **Full CUDA Acceleration**: Automatically detects and leverages CUDA-capable NVIDIA GPUs for Whisper transcription (runs up to 10-15x faster than CPU).
* **Dual Input Modes**:
  * **Drag-and-Drop Web Upload**: Upload media files directly through the browser.
  * **Local File Path**: Input absolute local file paths (e.g. `C:\Users\Videos\video.mp4`) to process large video files instantly without upload times.
* **Modern Glassmorphic UI**: High-end dark theme with responsive layout, real-time CUDA execution logs, and glowing indicators.
* **Interactive Subtitle Editor**: 
  * Play the transcribed video/audio with synchronised subtitle captions.
  * Click any segment card in the transcript to jump to that exact timestamp in the media player.
  * Search/filter text in real-time.
* **Multi-Format Export**: Download transcription files instantly as **SRT**, **VTT** (WebGL Captions), or **TXT** (Plain text paragraphs).

---

## Tech Stack 🛠️

* **Backend**: FastAPI (Python 3.12+), Uvicorn, Python Multipart, Imageio-FFmpeg.
* **Deep Learning**: PyTorch (CUDA 12.1), OpenAI Whisper.
* **Frontend**: HTML5, Vanilla CSS3 (custom dark glassmorphic design), Vanilla JavaScript (ES6+), Lucide Icons.

---

## Installation & Setup ⚙️

The system has already set up the virtual environment (`env`) and initialized dependencies. Here is how you can manage and start the tool:

### 1. Verification of Dependencies
The installation script `install_requirements.py` installs:
1. PyTorch compiled with **CUDA 12.1** support.
2. OpenAI's Whisper library.
3. Web application components (FastAPI, Uvicorn, aiofiles).
4. `imageio-ffmpeg` to provide `ffmpeg` executable dynamically (handles audio conversion out-of-the-box without manual Windows PATH editing!).

### 2. How to Run the App

Once the dependencies finish installing:

1. **Activate the environment & Start the server**:
   Open a terminal (PowerShell) in the workspace directory and execute:
   ```powershell
   .\env\Scripts\python run.py
   ```

2. **Access the Web Interface**:
   Open your browser and navigate to:
   ```
   http://127.0.0.1:8000
   ```

---

## Whisper Model Recommendations (for RTX 3050 6GB VRAM) 💡

Whisper offers multiple model sizes. Since your RTX 3050 has **6GB VRAM**, here is how to select the best option:

| Model Size | VRAM Usage | Speed | Accuracy | Recommendation |
|:---|:---|:---|:---|:---|
| **Tiny** | ~1 GB | Extremely Fast | Basic | Best for quick tests or low-quality voice notes |
| **Base** | ~1.5 GB | Very Fast | Good | **Recommended default** (excellent speed/accuracy balance) |
| **Small** | ~2.0 GB | Fast | Better | **Recommended for multi-speaker / low-noise audio** |
| **Medium** | ~5.0 GB | Moderate | Excellent | Fits in 6GB VRAM, but close to limit (ideal for complex accents) |
| **Large** | ~10 GB | Slow | Best | ⚠️ Will likely trigger Out of Memory (OOM) error on RTX 3050 |

---

## Troubleshooting 🔧

* **CUDA not available error**: Make sure your NVIDIA drivers are up to date. You can check GPU status inside the web application header (it will show `CUDA Active` or `CPU Mode Only`).
* **Subprocess FFmpeg error**: The app uses `imageio-ffmpeg` to automatically bind the correct `ffmpeg` binary to Python's environment variables. If you receive an FFmpeg error, try installing FFmpeg on your system PATH manually or restarting the server.
