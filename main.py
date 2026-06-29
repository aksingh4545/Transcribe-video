import os
import re
import sys
import uuid
import shutil
import threading
import traceback
import time
from typing import Optional

# Set up ffmpeg path from imageio_ffmpeg so Whisper can find it
try:
    import imageio_ffmpeg
    import shutil
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    ffmpeg_dir = os.path.dirname(ffmpeg_exe)
    
    # Whisper expects a binary named exactly 'ffmpeg' (or 'ffmpeg.exe' on Windows)
    # But imageio_ffmpeg names it e.g. 'ffmpeg-win-x86_64-v7.1.exe'
    target_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    ffmpeg_target_path = os.path.join(ffmpeg_dir, target_name)
    
    path_added = False
    if not os.path.exists(ffmpeg_target_path):
        try:
            # Try to create a hard link in the same directory to save space/time
            os.link(ffmpeg_exe, ffmpeg_target_path)
            print(f"Created hard link for ffmpeg: {ffmpeg_target_path}")
        except Exception as e_link:
            try:
                # Fallback to copying
                shutil.copy2(ffmpeg_exe, ffmpeg_target_path)
                print(f"Copied ffmpeg to: {ffmpeg_target_path}")
            except Exception as e_copy:
                print(f"Could not write to site-packages directory: {e_copy}")
                # If we cannot write to site-packages, write to the workspace folder
                workspace_bin = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bin")
                os.makedirs(workspace_bin, exist_ok=True)
                workspace_target = os.path.join(workspace_bin, target_name)
                if not os.path.exists(workspace_target):
                    try:
                        os.link(ffmpeg_exe, workspace_target)
                    except Exception:
                        shutil.copy2(ffmpeg_exe, workspace_target)
                os.environ["PATH"] = workspace_bin + os.pathsep + os.environ["PATH"]
                print(f"Added local FFmpeg to PATH: {workspace_bin}")
                path_added = True
                
    if not path_added:
        os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ["PATH"]
        print(f"Added FFmpeg to PATH: {ffmpeg_dir}")
except ImportError:
    print("Warning: imageio_ffmpeg not installed. Whisper may fail if FFmpeg is not in system PATH.")


from fastapi import FastAPI, UploadFile, File, Form, BackgroundTasks, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

# We import torch and whisper inside functions or after startup to allow installation to complete
# in the background.

app = FastAPI(title="Video Transcribe Tool API")

# Allow CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Directories
WORKSPACE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMP_DIR = os.path.join(WORKSPACE_DIR, "temp_uploads")
STATIC_DIR = os.path.join(WORKSPACE_DIR, "static")

os.makedirs(TEMP_DIR, exist_ok=True)
os.makedirs(STATIC_DIR, exist_ok=True)

# Global task storage
TASKS = {}
# Whisper model cache to avoid reloading the same model
MODEL_CACHE = {}
MODEL_CACHE_LOCK = threading.Lock()

def get_gpu_info():
    try:
        import torch
        cuda_available = torch.cuda.is_available()
        device_name = torch.cuda.get_device_name(0) if cuda_available else "None"
        vram_total = 0
        vram_free = 0
        
        if cuda_available:
            # Estimate VRAM using torch
            vram_total = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3) # GB
            # Since torch doesn't have a direct free VRAM call without nvidia-ml-py, we report total and let torch manage memory
            
        return {
            "cuda_available": cuda_available,
            "device_name": device_name,
            "vram_total_gb": round(vram_total, 2),
            "pytorch_version": torch.__version__
        }
    except Exception as e:
        return {
            "cuda_available": False,
            "device_name": "Error checking: " + str(e),
            "vram_total_gb": 0,
            "pytorch_version": "Unknown"
        }

@app.get("/api/gpu-status")
def gpu_status():
    return get_gpu_info()

# Helper formatting functions for subtitles
def format_time_srt(seconds):
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds - int(seconds)) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

def format_time_vtt(seconds):
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds - int(seconds)) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"

def generate_srt(segments):
    srt_content = ""
    for i, seg in enumerate(segments, start=1):
        start = format_time_srt(seg["start"])
        end = format_time_srt(seg["end"])
        text = seg["text"].strip()
        srt_content += f"{i}\n{start} --> {end}\n{text}\n\n"
    return srt_content

def generate_vtt(segments):
    vtt_content = "WEBVTT\n\n"
    for i, seg in enumerate(segments, start=1):
        start = format_time_vtt(seg["start"])
        end = format_time_vtt(seg["end"])
        text = seg["text"].strip()
        vtt_content += f"{i}\n{start} --> {end}\n{text}\n\n"
    return vtt_content

def generate_txt(segments):
    return "\n".join([seg["text"].strip() for seg in segments])

# Background transcription worker
def run_transcription(task_id: str, file_path: str, model_name: str, language: Optional[str], task_type: str):
    TASKS[task_id]["status"] = "processing"
    TASKS[task_id]["logs"].append("Task status set to processing...")
    
    temp_audio_path = None
    try:
        import torch
        import whisper
        import subprocess
        
        device = "cuda" if torch.cuda.is_available() else "cpu"
        TASKS[task_id]["logs"].append(f"Using device: {device.upper()}")
        if device == "cuda":
            TASKS[task_id]["logs"].append(f"GPU: {torch.cuda.get_device_name(0)}")
            
        # 1. Extract audio using FFmpeg
        temp_audio_path = os.path.join(TEMP_DIR, f"{task_id}.wav")
        TASKS[task_id]["logs"].append("Extracting audio from video file...")
        
        ffmpeg_cmd = [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-y",
            "-i", file_path,
            "-vn",
            "-acodec", "pcm_s16le",
            "-ar", "16000",
            "-ac", "1",
            temp_audio_path
        ]
        
        # Run FFmpeg and capture errors
        process = subprocess.run(ffmpeg_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if process.returncode != 0:
            raise RuntimeError(f"FFmpeg audio extraction failed: {process.stderr.decode('utf-8', errors='ignore')}")
            
        TASKS[task_id]["logs"].append("Audio extraction complete. File size: " + 
                                     f"{round(os.path.getsize(temp_audio_path) / (1024*1024), 2)} MB")
        
        # Get audio duration using FFmpeg
        try:
            probe_cmd = [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-i", temp_audio_path,
                "-f", "null", "-"
            ]
            probe_process = subprocess.run(probe_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            stderr_text = probe_process.stderr.decode('utf-8', errors='ignore')
            # Parse duration from FFmpeg output: "Duration: HH:MM:SS.xx"
            duration_match = re.search(r'Duration:\s*(\d+):(\d+):(\d+\.\d+)', stderr_text)
            if duration_match:
                h, m, s = duration_match.groups()
                audio_duration = int(h) * 3600 + int(m) * 60 + float(s)
            else:
                audio_duration = 0
        except Exception:
            audio_duration = 0
        
        TASKS[task_id]["audio_duration"] = round(audio_duration, 1)
        TASKS[task_id]["logs"].append(f"Audio duration: {round(audio_duration, 1)} seconds")
        
        # 2. Load model (with cache lock to prevent multiple models loading concurrently)
        TASKS[task_id]["logs"].append(f"Loading Whisper '{model_name}' model on {device.upper()} (this may take a while if downloading)...")
        with MODEL_CACHE_LOCK:
            # We cache models to avoid loading them from disk/downloading every time
            # Key is (model_name, device)
            cache_key = (model_name, device)
            if cache_key not in MODEL_CACHE:
                TASKS[task_id]["logs"].append(f"Downloading/Loading '{model_name}' into memory...")
                MODEL_CACHE[cache_key] = whisper.load_model(model_name, device=device)
            model = MODEL_CACHE[cache_key]
            
        TASKS[task_id]["logs"].append(f"Whisper '{model_name}' model loaded successfully.")
        
        # 3. Perform transcription
        
        # Estimated transcription speed (seconds of audio processed per second of real time)
        # These are approximate ratios for RTX 3050 6GB CUDA
        SPEED_RATIOS_CUDA = {
            "tiny": 32, "base": 16, "small": 8, "medium": 3, "large": 1.5
        }
        SPEED_RATIOS_CPU = {
            "tiny": 4, "base": 2, "small": 1, "medium": 0.4, "large": 0.15
        }
        speed_map = SPEED_RATIOS_CUDA if device == "cuda" else SPEED_RATIOS_CPU
        speed_ratio = speed_map.get(model_name, 8)
        if audio_duration > 0:
            est_seconds = audio_duration / speed_ratio
            est_min = int(est_seconds // 60)
            est_sec = int(est_seconds % 60)
            est_str = f"{est_min}m {est_sec}s" if est_min > 0 else f"{est_sec}s"
            TASKS[task_id]["estimated_time"] = round(est_seconds)
            TASKS[task_id]["logs"].append(f"Estimated transcription time: ~{est_str} ({device.upper()}, {model_name} model)")
        else:
            TASKS[task_id]["estimated_time"] = 0
        
        TASKS[task_id]["logs"].append(f"Starting transcription (Language: {language or 'Auto-Detect'}, Task: {task_type})...")
        
        # Optional arguments
        kwargs = {}
        if language and language != "auto":
            kwargs["language"] = language
            
        # whisper transcribe supports task="transcribe" or task="translate"
        kwargs["task"] = task_type
        
        # Track progress in a background thread using elapsed time vs estimate
        TASKS[task_id]["progress"] = 0
        TASKS[task_id]["transcription_start_time"] = time.time()

        def update_progress():
            est = TASKS[task_id].get("estimated_time", 0)
            while TASKS[task_id].get("status") == "processing" and TASKS[task_id].get("progress", 0) < 100:
                elapsed = time.time() - TASKS[task_id]["transcription_start_time"]
                if est > 0:
                    pct = min(int((elapsed / est) * 100), 95)  # Cap at 95% until truly done
                else:
                    # If no estimate, use a slow logarithmic approximation
                    pct = min(int(50 * (1 - 1 / (1 + elapsed / 30))), 95)
                TASKS[task_id]["progress"] = pct
                time.sleep(1)

        progress_thread = threading.Thread(target=update_progress, daemon=True)
        progress_thread.start()

        # Run Whisper
        result = model.transcribe(temp_audio_path, **kwargs)

        # Mark progress 100% on completion
        TASKS[task_id]["progress"] = 100
        
        TASKS[task_id]["logs"].append("Transcription finished! Processing output files...")
        
        # 4. Generate transcript files
        segments = result.get("segments", [])
        srt_text = generate_srt(segments)
        vtt_text = generate_vtt(segments)
        txt_text = generate_txt(segments)
        
        # Save results to task folder
        task_output_dir = os.path.join(TEMP_DIR, task_id)
        os.makedirs(task_output_dir, exist_ok=True)
        
        with open(os.path.join(task_output_dir, "transcript.srt"), "w", encoding="utf-8") as f:
            f.write(srt_text)
        with open(os.path.join(task_output_dir, "transcript.vtt"), "w", encoding="utf-8") as f:
            f.write(vtt_text)
        with open(os.path.join(task_output_dir, "transcript.txt"), "w", encoding="utf-8") as f:
            f.write(txt_text)
            
        TASKS[task_id]["status"] = "completed"
        TASKS[task_id]["logs"].append("Task completed successfully!")
        TASKS[task_id]["result"] = {
            "text": result.get("text", ""),
            "language": result.get("language", ""),
            "segments": segments,
            "srt_path": f"/api/subtitles/{task_id}/srt",
            "vtt_path": f"/api/subtitles/{task_id}/vtt",
            "txt_path": f"/api/subtitles/{task_id}/txt"
        }
        
    except Exception as e:
        error_msg = f"Error during transcription: {str(e)}\n{traceback.format_exc()}"
        print(error_msg)
        TASKS[task_id]["status"] = "failed"
        TASKS[task_id]["logs"].append(f"Error: {str(e)}")
        TASKS[task_id]["error"] = str(e)
    finally:
        # Cleanup temporary audio file to free disk space
        if temp_audio_path and os.path.exists(temp_audio_path):
            try:
                os.remove(temp_audio_path)
            except Exception as cleanup_err:
                print(f"Failed to remove temp audio file {temp_audio_path}: {cleanup_err}")

@app.post("/api/transcribe")
def start_transcription(
    background_tasks: BackgroundTasks,
    file: Optional[UploadFile] = File(None),
    local_path: Optional[str] = Form(None),
    model_name: str = Form("base"),
    language: str = Form("auto"),
    task_type: str = Form("transcribe") # transcribe or translate
):
    # Determine the file to process
    target_file_path = None
    original_filename = ""
    file_size = 0
    
    if file:
        # User uploaded a file through browser
        task_id = str(uuid.uuid4())
        original_filename = file.filename
        target_file_path = os.path.join(TEMP_DIR, f"{task_id}_upload_{original_filename}")
        
        # Save uploaded file
        try:
            with open(target_file_path, "wb") as buffer:
                shutil.copyfileobj(file.file, buffer)
            file_size = os.path.getsize(target_file_path)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to save uploaded file: {str(e)}")
    elif local_path:
        # User specified a local absolute file path
        if not os.path.exists(local_path):
            raise HTTPException(status_code=400, detail=f"Local file path does not exist: {local_path}")
        if not os.path.isfile(local_path):
            raise HTTPException(status_code=400, detail=f"Local path is not a file: {local_path}")
            
        task_id = str(uuid.uuid4())
        original_filename = os.path.basename(local_path)
        target_file_path = local_path
        file_size = os.path.getsize(local_path)
    else:
        raise HTTPException(status_code=400, detail="Must provide either a file upload or a local_path")
        
    # Initialize task state
    TASKS[task_id] = {
        "status": "pending",
        "logs": [
            f"Task initialized for file: {original_filename}",
            f"File size: {round(file_size / (1024*1024), 2)} MB",
            f"Parameters: Model={model_name}, Language={language}, Task={task_type}"
        ],
        "result": None,
        "error": None,
        "filename": original_filename,
        "file_path": target_file_path,
        "is_uploaded": (file is not None),
        "timestamp": time.time(),
        "progress": 0,
        "audio_duration": 0,
        "estimated_time": 0
    }
    
    # Start task in background thread
    background_tasks.add_task(
        run_transcription,
        task_id,
        target_file_path,
        model_name,
        language,
        task_type
    )
    
    return {"task_id": task_id, "status": "pending"}

@app.get("/api/task/{task_id}")
def get_task_status(task_id: str):
    if task_id not in TASKS:
        raise HTTPException(status_code=404, detail="Task not found")
    
    task = TASKS[task_id]
    return {
        "task_id": task_id,
        "status": task["status"],
        "logs": task["logs"],
        "result": task["result"],
        "error": task["error"],
        "filename": task["filename"],
        "progress": task.get("progress", 0),
        "audio_duration": task.get("audio_duration", 0),
        "estimated_time": task.get("estimated_time", 0)
    }

@app.get("/api/subtitles/{task_id}/{format}")
def get_subtitles(task_id: str, format: str):
    if task_id not in TASKS:
        raise HTTPException(status_code=404, detail="Task not found")
        
    if format not in ["srt", "vtt", "txt"]:
        raise HTTPException(status_code=400, detail="Invalid subtitle format. Supported: srt, vtt, txt")
        
    task_output_dir = os.path.join(TEMP_DIR, task_id)
    file_path = os.path.join(task_output_dir, f"transcript.{format}")
    
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Subtitle file not found or task is not completed yet")
        
    # Set proper Content-Type for VTT (webvtt)
    media_type = "text/vtt" if format == "vtt" else "text/plain"
    
    return FileResponse(
        file_path,
        media_type=media_type,
        filename=f"{TASKS[task_id]['filename']}.{format}"
    )

# Expose videos — Starlette 1.3.1 FileResponse handles Range requests natively.
# Using content_disposition_type='inline' ensures the browser plays the file instead of downloading it.
@app.get("/api/video/{task_id}")
@app.get("/api/video/{task_id}/{filename}")
def get_video_stream(task_id: str, filename: Optional[str] = None):
    if task_id not in TASKS:
        raise HTTPException(status_code=404, detail="Task not found")

    task = TASKS[task_id]
    file_path = task["file_path"]

    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Video file not found")

    ext = os.path.splitext(file_path)[1].lower()
    media_types = {
        ".mp4": "video/mp4", ".webm": "video/webm", ".ogg": "video/ogg",
        ".ogv": "video/ogg", ".mkv": "video/x-matroska",
        ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4",
        ".flac": "audio/flac", ".aac": "audio/aac",
    }
    media_type = media_types.get(ext, "video/mp4")

    return FileResponse(
        file_path,
        media_type=media_type,
        content_disposition_type="inline",   # play in browser, not download
    )

# Mount static files at root
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")

if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8080, reload=True)
