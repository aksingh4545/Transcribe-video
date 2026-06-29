let currentInputMethod = 'upload';
let selectedFile = null;
let pollInterval = null;
let currentTaskId = null;
let currentSegments = [];
let transcriptionStartTime = null;

// DOM Elements
const gpuBadge = document.getElementById('gpu-badge');
const transcribeForm = document.getElementById('transcribe-form');
const submitBtn = document.getElementById('submit-btn');
const dropZone = document.getElementById('drop-zone');
const fileInput = document.getElementById('file-input');
const selectedFileInfo = document.getElementById('selected-file-info');
const localPathInput = document.getElementById('local-path-input');

// State Panels
const stateIdle = document.getElementById('state-idle');
const stateProcessing = document.getElementById('state-processing');
const stateFinished = document.getElementById('state-finished');
const processingFilename = document.getElementById('processing-filename');
const terminalLogs = document.getElementById('terminal-logs');

// Video Player
const videoPlayerContainer = document.getElementById('video-player-container');
const player = document.getElementById('player');

// Tabs & Content
const tabPanes = document.querySelectorAll('.tab-pane');
const tabBtns = document.querySelectorAll('.tab-btn');
const subtitlesList = document.getElementById('subtitles-list');
const fullTranscriptText = document.getElementById('full-transcript-text');

// Init
document.addEventListener('DOMContentLoaded', () => {
    checkGpuStatus();
    setupDragAndDrop();
    setupPlaybackSpeedControls();
    
    // Auto-focus path input if local mode
    localPathInput.addEventListener('change', () => {
        if (localPathInput.value) {
            submitBtn.disabled = false;
        }
    });
});

// 1. GPU Status Check
async function checkGpuStatus() {
    try {
        const response = await fetch('/api/gpu-status');
        const data = await response.json();
        
        gpuBadge.className = 'gpu-status-card';
        const nameEl = gpuBadge.querySelector('.gpu-name');
        const vramEl = gpuBadge.querySelector('.gpu-vram');
        
        if (data.cuda_available) {
            gpuBadge.classList.add('active-cuda');
            nameEl.textContent = data.device_name;
            vramEl.textContent = `CUDA Active | VRAM: ${data.vram_total_gb} GB`;
        } else {
            gpuBadge.classList.add('cpu-only');
            nameEl.textContent = 'CPU Mode Only';
            vramEl.textContent = 'CUDA not detected. Transcription will be slow.';
        }
    } catch (e) {
        console.error('Error fetching GPU status:', e);
        gpuBadge.className = 'gpu-status-card cpu-only';
        gpuBadge.querySelector('.gpu-name').textContent = 'GPU Connection Failed';
        gpuBadge.querySelector('.gpu-vram').textContent = 'Could not verify CUDA availability';
    }
}

// 2. Input Method Switching
function switchInputMethod(method) {
    currentInputMethod = method;
    document.getElementById('toggle-upload').classList.toggle('active', method === 'upload');
    document.getElementById('toggle-local').classList.toggle('active', method === 'local');
    
    document.getElementById('upload-method').classList.toggle('active', method === 'upload');
    document.getElementById('local-method').classList.toggle('active', method === 'local');
    
    validateForm();
}

function validateForm() {
    if (currentInputMethod === 'upload') {
        submitBtn.disabled = !selectedFile;
    } else {
        submitBtn.disabled = !localPathInput.value.trim();
    }
}

// 3. Drag & Drop Upload
function setupDragAndDrop() {
    // Click to browse
    dropZone.addEventListener('click', (e) => {
        if (!selectedFile) {
            fileInput.click();
        }
    });
    
    fileInput.addEventListener('change', (e) => {
        if (fileInput.files.length > 0) {
            handleFileSelect(fileInput.files[0]);
        }
    });
    
    // Drag events
    ['dragenter', 'dragover'].forEach(eventName => {
        dropZone.addEventListener(eventName, (e) => {
            e.preventDefault();
            e.stopPropagation();
            dropZone.classList.add('dragover');
        }, false);
    });
    
    ['dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, (e) => {
            e.preventDefault();
            e.stopPropagation();
            dropZone.classList.remove('dragover');
        }, false);
    });
    
    dropZone.addEventListener('drop', (e) => {
        const dt = e.dataTransfer;
        const files = dt.files;
        if (files.length > 0) {
            handleFileSelect(files[0]);
        }
    });
}

function handleFileSelect(file) {
    // Basic media format validation
    const fileType = file.type;
    const isVideo = fileType.startsWith('video/');
    const isAudio = fileType.startsWith('audio/');
    
    if (!isVideo && !isAudio) {
        alert('Unsupported file type. Please select a valid video or audio file.');
        return;
    }
    
    selectedFile = file;
    
    // Update file display UI
    const nameEl = selectedFileInfo.querySelector('.file-name');
    const sizeEl = selectedFileInfo.querySelector('.file-size');
    
    nameEl.textContent = file.name;
    sizeEl.textContent = `(${roundSize(file.size)})`;
    selectedFileInfo.classList.remove('hidden');
    
    validateForm();
}

function removeSelectedFile(e) {
    e.stopPropagation(); // prevent opening file browser dialog
    selectedFile = null;
    fileInput.value = '';
    selectedFileInfo.classList.add('hidden');
    validateForm();
}

function roundSize(bytes) {
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
}

// 4. Form Submit
transcribeForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const formData = new FormData();
    const model = document.getElementById('model-select').value;
    const lang = document.getElementById('language-select').value;
    const task = document.getElementById('task-select').value;
    
    formData.append('model_name', model);
    formData.append('language', lang);
    formData.append('task_type', task);
    
    let filenameDisplay = "";
    
    if (currentInputMethod === 'upload') {
        if (!selectedFile) return;
        formData.append('file', selectedFile);
        filenameDisplay = selectedFile.name;
    } else {
        const localPath = localPathInput.value.trim();
        if (!localPath) return;
        formData.append('local_path', localPath);
        filenameDisplay = localPath.split(/[/\\]/).pop(); // get basename
    }
    
    // Switch state UI to Processing
    switchState('processing');
    processingFilename.textContent = filenameDisplay;
    
    // Reset progress bar
    transcriptionStartTime = Date.now();
    resetProgressBar();
    
    // Clear log console
    terminalLogs.innerHTML = '';
    addLogLine('System', 'Starting transcription task API request...', 'system');
    
    try {
        const response = await fetch('/api/transcribe', {
            method: 'POST',
            body: formData
        });
        
        if (!response.ok) {
            const errData = await response.json();
            throw new Error(errData.detail || 'Server responded with an error');
        }
        
        const data = await response.json();
        currentTaskId = data.task_id;
        
        addLogLine('System', `Task submitted successfully. ID: ${currentTaskId}`, 'system');
        addLogLine('System', 'Waiting in transcription queue...', 'system');
        
        // Start polling logs
        startPolling(currentTaskId);
        
    } catch (err) {
        addLogLine('Error', err.message, 'error');
        console.error(err);
        setTimeout(() => {
            alert(`Transcription submission failed: ${err.message}`);
            switchState('idle');
        }, 1500);
    }
});

// 5. Polling and Logging
function startPolling(taskId) {
    if (pollInterval) clearInterval(pollInterval);
    
    let lastLogIndex = 0;
    
    pollInterval = setInterval(async () => {
        try {
            const response = await fetch(`/api/task/${taskId}`);
            if (!response.ok) throw new Error('Task query failed');
            
            const data = await response.json();
            
            // Output new logs
            if (data.logs && data.logs.length > lastLogIndex) {
                for (let i = lastLogIndex; i < data.logs.length; i++) {
                    const log = data.logs[i];
                    let logType = 'normal';
                    if (log.startsWith('Error:')) logType = 'error';
                    else if (log.includes('successfully') || log.includes('Success')) logType = 'system';
                    
                    addLogLine('CUDA', log, logType);
                }
                lastLogIndex = data.logs.length;
            }
            
            // Update progress bar
            updateProgressBar(data);
            
            // Check status
            if (data.status === 'completed') {
                clearInterval(pollInterval);
                addLogLine('System', 'Task execution finished. Formatting outputs...', 'system');
                setTimeout(() => handleTranscriptionComplete(data), 1000);
            } else if (data.status === 'failed') {
                clearInterval(pollInterval);
                addLogLine('Error', `Transcription failed: ${data.error}`, 'error');
                alert(`Transcription failed: ${data.error}`);
            }
            
        } catch (err) {
            console.error('Polling error:', err);
        }
    }, 2000);
}

function addLogLine(sender, message, type = 'normal') {
    const line = document.createElement('div');
    line.className = `log-line ${type}`;
    
    const timeStr = new Date().toLocaleTimeString();
    line.innerHTML = `<span class="timestamp">[${timeStr}]</span> <span class="sender">${sender}:</span> ${escapeHtml(message)}`;
    
    terminalLogs.appendChild(line);
    terminalLogs.scrollTop = terminalLogs.scrollHeight;
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.innerText = text;
    return div.innerHTML;
}

function switchState(state) {
    stateIdle.classList.toggle('active', state === 'idle');
    stateProcessing.classList.toggle('active', state === 'processing');
    stateFinished.classList.toggle('active', state === 'finished');
}

// 6. Handling complete and building interactive transcription
function handleTranscriptionComplete(taskData) {
    switchState('finished');
    document.getElementById('finished-filename').textContent = taskData.filename;
    
    const result = taskData.result;
    currentSegments = result.segments;
    
    // Set text box
    fullTranscriptText.value = result.text;
    
    // Set downloads
    document.getElementById('download-srt').href = result.srt_path;
    document.getElementById('download-vtt').href = result.vtt_path;
    document.getElementById('download-txt').href = result.txt_path;
    
    // Try to setup Video Player
    setupVideoPlayer(taskData.task_id, taskData.filename, result.vtt_path);
    
    // Render segments
    renderSegments(currentSegments);
}

function setupVideoPlayer(taskId, filename, vttUrl) {
    // Append the original filename and a cache-buster timestamp so the browser
    // fetches the media stream fresh and avoids playing any cached silent segments.
    const videoUrl = `/api/video/${taskId}/${encodeURIComponent(filename)}?t=${Date.now()}`;

    // Fully reset the video element — clears any stale src/track from previous runs
    player.pause();
    player.removeAttribute('src');
    player.innerHTML = '';   // removes all child <source>/<track> nodes cleanly

    // Set the new source directly on the element (triggers media load)
    player.src = videoUrl;

    // Explicitly unmute and set full volume initially
    player.muted = false;
    player.volume = 1.0;

    // Ensure it unmutes and sets volume when play actually starts (overrides browser-level tab muting/gestures)
    const unmuteOnPlay = () => {
        player.muted = false;
        player.volume = 1.0;
    };
    player.removeEventListener('play', unmuteOnPlay);
    player.addEventListener('play', unmuteOnPlay, { once: true });

    // Attach the VTT subtitle track
    const track = document.createElement('track');
    track.kind = 'subtitles';
    track.label = 'Whisper Subtitles';
    track.srclang = 'en';
    track.src = vttUrl;
    track.default = true;
    player.appendChild(track);

    // Show player + speed controls
    videoPlayerContainer.classList.remove('hidden');
    const controlsContainer = document.getElementById('video-controls-container');
    if (controlsContainer) controlsContainer.classList.remove('hidden');

    // Reset speed buttons to 1×
    player.playbackRate = 1.0;
    document.querySelectorAll('.speed-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.speed === '1');
    });

    // Wire up subtitle sync (guard against duplicate listeners)
    player.removeEventListener('timeupdate', handleTimeUpdate);
    player.addEventListener('timeupdate', handleTimeUpdate);
}

function formatTimestamp(seconds) {
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    const ms = Math.floor((seconds % 1) * 100);
    return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}.${ms.toString().padStart(2, '0')}`;
}

function renderSegments(segments) {
    subtitlesList.innerHTML = '';
    
    if (segments.length === 0) {
        subtitlesList.innerHTML = '<div class="no-results">No transcription segments generated.</div>';
        return;
    }
    
    segments.forEach((seg, index) => {
        const segCard = document.createElement('div');
        segCard.className = 'sub-segment';
        segCard.dataset.start = seg.start;
        segCard.dataset.end = seg.end;
        segCard.dataset.index = index;
        
        segCard.innerHTML = `
            <div class="timestamp">${formatTimestamp(seg.start)}</div>
            <div class="text">${escapeHtml(seg.text)}</div>
        `;
        
        // Jump playhead on click!
        segCard.addEventListener('click', () => {
            player.currentTime = seg.start;
            player.play();
            
            // Highlight clicked card
            highlightSegment(index);
        });
        
        subtitlesList.appendChild(segCard);
    });
}

// Subtitles follow video playback
function handleTimeUpdate() {
    const time = player.currentTime;
    
    // Find active segment
    const activeIndex = currentSegments.findIndex(seg => time >= seg.start && time <= seg.end);
    
    if (activeIndex !== -1) {
        highlightSegment(activeIndex);
    }
}

let lastHighlightedIndex = -1;
function highlightSegment(index) {
    if (index === lastHighlightedIndex) return;
    
    // Remove active class from all
    const cards = subtitlesList.querySelectorAll('.sub-segment');
    cards.forEach(card => card.classList.remove('active-segment'));
    
    const activeCard = cards[index];
    if (activeCard) {
        activeCard.classList.add('active-segment');
        
        // Scroll only the subtitles list container (leaving the main window and video player static)
        const container = subtitlesList;
        const containerRect = container.getBoundingClientRect();
        const cardRect = activeCard.getBoundingClientRect();
        const relativeTop = cardRect.top - containerRect.top + container.scrollTop;
        
        container.scrollTo({
            top: relativeTop - (container.clientHeight / 2) + (cardRect.height / 2),
            behavior: 'smooth'
        });
        
        lastHighlightedIndex = index;
    }
}

// 7. Tabs Switching
function switchTab(tabId) {
    tabBtns.forEach(btn => {
        const match = btn.getAttribute('onclick').includes(tabId);
        btn.classList.toggle('active', match);
    });
    
    tabPanes.forEach(pane => {
        pane.classList.toggle('active', pane.id === `tab-${tabId}`);
    });
}

// 8. Filters Subtitles
function filterSubtitles(query) {
    const cleanQuery = query.toLowerCase().trim();
    const cards = subtitlesList.querySelectorAll('.sub-segment');
    
    cards.forEach(card => {
        const text = card.querySelector('.text').textContent.toLowerCase();
        if (text.includes(cleanQuery)) {
            card.style.display = 'flex';
        } else {
            card.style.display = 'none';
        }
    });
}

// 9. Plain Text Copy
function copyToClipboard() {
    fullTranscriptText.select();
    document.execCommand('copy');
    
    // Temporary alert/indicator change
    const btn = document.querySelector('.plain-text-actions .icon-btn');
    const originalText = btn.innerHTML;
    btn.innerHTML = '<i data-lucide="check"></i> Copied!';
    lucide.createIcons();
    
    setTimeout(() => {
        btn.innerHTML = originalText;
        lucide.createIcons();
    }, 2000);
}

// Progress bar management
function resetProgressBar() {
    const container = document.getElementById('progress-container');
    const fill = document.getElementById('progress-bar-fill');
    const percent = document.getElementById('progress-percent');
    const eta = document.getElementById('progress-eta');
    const elapsed = document.getElementById('progress-elapsed');
    const duration = document.getElementById('progress-duration');
    
    container.classList.remove('hidden');
    fill.style.width = '0%';
    percent.textContent = '0%';
    eta.textContent = 'Estimating...';
    elapsed.textContent = 'Elapsed: 0s';
    duration.textContent = 'Duration: --';
}

function updateProgressBar(data) {
    const container = document.getElementById('progress-container');
    const fill = document.getElementById('progress-bar-fill');
    const percent = document.getElementById('progress-percent');
    const eta = document.getElementById('progress-eta');
    const elapsedEl = document.getElementById('progress-elapsed');
    const durationEl = document.getElementById('progress-duration');
    
    container.classList.remove('hidden');
    
    const progress = data.progress || 0;
    fill.style.width = `${progress}%`;
    percent.textContent = `${progress}%`;
    
    // Update elapsed time
    if (transcriptionStartTime) {
        const elapsedSec = Math.floor((Date.now() - transcriptionStartTime) / 1000);
        const elapsedMin = Math.floor(elapsedSec / 60);
        const elapsedRemSec = elapsedSec % 60;
        elapsedEl.textContent = `Elapsed: ${elapsedMin > 0 ? elapsedMin + 'm ' : ''}${elapsedRemSec}s`;
    }
    
    // Show audio duration
    if (data.audio_duration && data.audio_duration > 0) {
        const durMin = Math.floor(data.audio_duration / 60);
        const durSec = Math.floor(data.audio_duration % 60);
        durationEl.textContent = `Audio: ${durMin > 0 ? durMin + 'm ' : ''}${durSec}s`;
    }
    
    // Calculate remaining time
    const estTotal = data.estimated_time || 0;
    if (estTotal > 0 && progress > 0 && progress < 100) {
        const elapsedSec = Math.floor((Date.now() - transcriptionStartTime) / 1000);
        const remaining = Math.max(0, estTotal - elapsedSec);
        const remMin = Math.floor(remaining / 60);
        const remSec = remaining % 60;
        eta.textContent = `~${remMin > 0 ? remMin + 'm ' : ''}${remSec}s remaining`;
    } else if (progress >= 100) {
        eta.textContent = 'Finalizing...';
    } else if (estTotal > 0) {
        const estMin = Math.floor(estTotal / 60);
        const estSec = estTotal % 60;
        eta.textContent = `~${estMin > 0 ? estMin + 'm ' : ''}${estSec}s estimated`;
    }
}

// 10. Reset application
function resetApp() {
    // Stop video
    player.pause();
    player.src = '';
    player.playbackRate = 1.0;
    
    // Clear local cache
    selectedFile = null;
    fileInput.value = '';
    selectedFileInfo.classList.add('hidden');
    localPathInput.value = '';
    
    // Reset buttons
    validateForm();
    
    // Clear polling
    if (pollInterval) {
        clearInterval(pollInterval);
        pollInterval = null;
    }
    
    currentTaskId = null;
    currentSegments = [];
    transcriptionStartTime = null;
    const progressContainer = document.getElementById('progress-container');
    if (progressContainer) progressContainer.classList.add('hidden');
    
    const controlsContainer = document.getElementById('video-controls-container');
    if (controlsContainer) controlsContainer.classList.add('hidden');
    
    lastHighlightedIndex = -1;
    
    // Tabs back to interactive
    switchTab('interactive');
    
    // Change state
    switchState('idle');
}

// 11. Playback Speed Controls Setup
function setupPlaybackSpeedControls() {
    const speedButtons = document.querySelectorAll('.speed-btn');
    speedButtons.forEach(btn => {
        btn.addEventListener('click', () => {
            const speed = parseFloat(btn.dataset.speed);
            player.playbackRate = speed;
            
            // Toggle active state
            speedButtons.forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
        });
    });
}
