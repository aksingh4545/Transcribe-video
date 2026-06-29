# Use the official PyTorch image with CUDA 12.1 support
FROM pytorch/pytorch:2.4.0-cuda12.1-cudnn9-runtime

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive

# Install system dependencies (ffmpeg is required for Whisper)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    git \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Install Python dependencies
RUN pip install --no-cache-dir \
    openai-whisper \
    fastapi \
    "uvicorn[standard]" \
    python-multipart \
    imageio-ffmpeg \
    aiofiles

# Copy the application code
COPY . .

# Ensure temp directory exists
RUN mkdir -p temp_uploads

# Expose the application port
EXPOSE 8080

# Command to run the application
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]
