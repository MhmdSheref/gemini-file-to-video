/**
 * AI Video Generator - Frontend JavaScript
 */

// State management
const state = {
    files: [],
    jobId: null,
    eventSource: null,
    status: 'idle' // idle, generating, completed, error
};

// DOM Elements
const elements = {
    dropzone: document.getElementById('dropzone'),
    fileInput: document.getElementById('file-input'),
    fileList: document.getElementById('file-list'),
    generateBtn: document.getElementById('generate-btn'),
    progressSection: document.getElementById('progress-section'),
    progressBar: document.getElementById('progress-bar'),
    progressText: document.getElementById('progress-text'),
    progressStages: document.getElementById('progress-stages'),
    resultSection: document.getElementById('result-section'),
    videoPlayer: document.getElementById('video-player'),
    downloadBtn: document.getElementById('download-btn'),
    newBtn: document.getElementById('new-btn'),
    errorSection: document.getElementById('error-section'),
    errorMessage: document.getElementById('error-message'),
    retryBtn: document.getElementById('retry-btn'),
    voiceSelect: document.getElementById('voice-select'),
    voiceStyle: document.getElementById('voice-style'),
    maxDuration: document.getElementById('max-duration'),
    durationValue: document.getElementById('duration-value')
};

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    setupDropzone();
    setupSliders();
    setupButtons();
});

// Dropzone setup
function setupDropzone() {
    const { dropzone, fileInput } = elements;

    // Drag events
    ['dragenter', 'dragover'].forEach(event => {
        dropzone.addEventListener(event, (e) => {
            e.preventDefault();
            dropzone.classList.add('dragover');
        });
    });

    ['dragleave', 'drop'].forEach(event => {
        dropzone.addEventListener(event, (e) => {
            e.preventDefault();
            dropzone.classList.remove('dragover');
        });
    });

    // Drop handler
    dropzone.addEventListener('drop', (e) => {
        const files = Array.from(e.dataTransfer.files);
        addFiles(files);
    });

    // Click handler
    fileInput.addEventListener('change', (e) => {
        const files = Array.from(e.target.files);
        addFiles(files);
        fileInput.value = ''; // Reset for re-selection
    });
}

// Add files to state
function addFiles(files) {
    const codeExtensions = [
        '.py', '.js', '.ts', '.java', '.cpp', '.c', '.go', '.rs',
        '.rb', '.php', '.cs', '.swift', '.kt', '.md', '.json',
        '.yaml', '.yml', '.xml', '.html', '.css', '.txt', '.pdf'
    ];
    const imageExtensions = ['.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp'];

    // Check if native analysis is enabled
    const nativeAnalysis = document.getElementById('native-analysis')?.checked ?? true;
    const validExtensions = nativeAnalysis
        ? [...codeExtensions, ...imageExtensions]
        : codeExtensions;

    files.forEach(file => {
        const ext = '.' + file.name.split('.').pop().toLowerCase();
        if (validExtensions.includes(ext)) {
            // Check if already added
            if (!state.files.find(f => f.name === file.name)) {
                state.files.push(file);
            }
        }
    });

    renderFileList();
    updateGenerateButton();
}

// Render file list
function renderFileList() {
    const { fileList } = elements;

    fileList.innerHTML = state.files.map((file, index) => `
        <div class="file-item" data-index="${index}">
            <span>📄 ${file.name}</span>
            <button class="remove-btn" onclick="removeFile(${index})">×</button>
        </div>
    `).join('');
}

// Remove file
function removeFile(index) {
    state.files.splice(index, 1);
    renderFileList();
    updateGenerateButton();
}

// Update generate button state
function updateGenerateButton() {
    elements.generateBtn.disabled = state.files.length === 0;
}

// Slider setup
function setupSliders() {
    const { maxDuration, durationValue } = elements;

    maxDuration.addEventListener('input', () => {
        const seconds = parseInt(maxDuration.value);
        const minutes = Math.floor(seconds / 60);
        const secs = seconds % 60;
        durationValue.textContent = `${minutes}:${secs.toString().padStart(2, '0')}`;
    });
}

// Button setup
function setupButtons() {
    elements.generateBtn.addEventListener('click', startGeneration);
    elements.downloadBtn.addEventListener('click', downloadVideo);
    elements.newBtn.addEventListener('click', resetApp);
    elements.retryBtn.addEventListener('click', resetApp);

    // Toggle label update
    const nativeToggle = document.getElementById('native-analysis');
    const nativeLabel = document.getElementById('native-analysis-label');
    if (nativeToggle && nativeLabel) {
        nativeToggle.addEventListener('change', () => {
            nativeLabel.textContent = nativeToggle.checked
                ? 'ON - AI sees visuals'
                : 'OFF - Text only';
        });
    }
}

// Get configuration from UI
function getConfig() {
    return {
        voice: elements.voiceSelect?.value || 'Charon',
        voice_style: elements.voiceStyle?.value || 'educational',
        detail_level: document.querySelector('input[name="detail"]:checked')?.value || 'medium',
        max_duration: parseInt(elements.maxDuration?.value || 180),
        native_analysis: document.getElementById('native-analysis')?.checked ?? true
    };
}

// Get MIME type from filename
function getMimeType(filename) {
    const ext = filename.toLowerCase().split('.').pop();
    const mimeTypes = {
        'pdf': 'application/pdf',
        'png': 'image/png',
        'jpg': 'image/jpeg',
        'jpeg': 'image/jpeg',
        'gif': 'image/gif',
        'webp': 'image/webp',
        'bmp': 'image/bmp'
    };
    return mimeTypes[ext] || 'application/octet-stream';
}

// Start video generation
async function startGeneration() {
    if (state.files.length === 0) return;

    const { generateBtn, progressSection, resultSection, errorSection } = elements;

    // Update UI
    generateBtn.classList.add('loading');
    generateBtn.disabled = true;
    progressSection.style.display = 'block';
    resultSection.style.display = 'none';
    errorSection.style.display = 'none';

    // Get configuration
    const config = getConfig();

    // Check if file needs base64 encoding (binary files)
    const isBinaryFile = (filename) => {
        const ext = filename.toLowerCase().split('.').pop();
        return ['pdf', 'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'].includes(ext);
    };

    // Read file contents (handle PDFs and images as base64)
    const filesData = await Promise.all(
        state.files.map(async (file) => {
            if (isBinaryFile(file.name)) {
                // Read binary files as base64
                const arrayBuffer = await file.arrayBuffer();
                const base64 = btoa(
                    new Uint8Array(arrayBuffer)
                        .reduce((data, byte) => data + String.fromCharCode(byte), '')
                );
                return {
                    filename: file.name,
                    content: base64,
                    base64: true,
                    mimeType: file.type || getMimeType(file.name)
                };
            } else {
                // Read text files normally
                return {
                    filename: file.name,
                    content: await file.text()
                };
            }
        })
    );

    try {
        // Start generation
        const response = await fetch('/api/generate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ files: filesData, config })
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Failed to start generation');
        }

        const data = await response.json();
        state.jobId = data.job_id;
        state.status = 'generating';

        // Start SSE for progress updates
        startProgressStream(data.job_id);

    } catch (error) {
        showError(error.message);
        generateBtn.classList.remove('loading');
    }
}

// Get configuration from UI
function getConfig() {
    const detailLevel = document.querySelector('input[name="detail"]:checked')?.value || 'medium';
    const voiceStyle = elements.voiceStyle?.value || 'educational';

    return {
        voice: elements.voiceSelect.value,
        voice_style: voiceStyle,
        detail_level: detailLevel,
        max_duration: parseInt(elements.maxDuration.value)
    };
}

// Start SSE stream for progress
function startProgressStream(jobId) {
    // Close existing connection
    if (state.eventSource) {
        state.eventSource.close();
    }

    state.eventSource = new EventSource(`/api/status/stream/${jobId}`);

    state.eventSource.onmessage = (event) => {
        const data = JSON.parse(event.data);

        if (data.error) {
            showError(data.error);
            state.eventSource.close();
            return;
        }

        updateProgress(data);

        if (data.finished) {
            state.eventSource.close();

            if (data.status === 'completed') {
                showResult(jobId);
            } else if (data.status === 'failed') {
                showError(data.error || 'Video generation failed');
            }
        }
    };

    state.eventSource.onerror = () => {
        state.eventSource.close();
        // Fallback to polling
        pollStatus(jobId);
    };
}

// Fallback polling
async function pollStatus(jobId) {
    const poll = async () => {
        try {
            const response = await fetch(`/api/jobs/${jobId}`);
            const data = await response.json();

            updateProgress(data);

            if (data.status === 'completed') {
                showResult(jobId);
            } else if (data.status === 'failed' || data.status === 'cancelled') {
                showError(data.error || 'Video generation failed');
            } else {
                setTimeout(poll, 1000);
            }
        } catch (error) {
            showError('Lost connection to server');
        }
    };

    poll();
}

// Update progress UI
function updateProgress(data) {
    const { progressBar, progressText, progressStages } = elements;
    const progress = data.progress || {};

    // Update progress bar
    progressBar.style.width = `${progress.percent || 0}%`;

    // Update text
    progressText.textContent = progress.message || data.status || 'Processing...';

    // Update stages
    const stages = progressStages.querySelectorAll('.stage');
    const stageOrder = [
        'analyzing', 'generating_script', 'generating_audio',
        'generating_manim', 'rendering', 'composing'
    ];

    const currentIndex = stageOrder.indexOf(data.status);

    stages.forEach((stage, index) => {
        const stageName = stage.dataset.stage;
        const stageIndex = stageOrder.indexOf(stageName);

        stage.classList.remove('active', 'completed');

        if (stageIndex < currentIndex) {
            stage.classList.add('completed');
        } else if (stageIndex === currentIndex) {
            stage.classList.add('active');
        }
    });
}

// Show result
function showResult(jobId) {
    const { generateBtn, progressSection, resultSection, videoPlayer } = elements;

    state.status = 'completed';

    generateBtn.classList.remove('loading');
    progressSection.style.display = 'none';
    resultSection.style.display = 'block';

    // Set video source
    videoPlayer.querySelector('source').src = `/api/video/${jobId}`;
    videoPlayer.load();
}

// Download video
function downloadVideo() {
    if (!state.jobId) return;

    const link = document.createElement('a');
    link.href = `/api/video/${state.jobId}`;
    link.download = `video_${state.jobId.slice(0, 8)}.mp4`;
    link.click();
}

// Show error
function showError(message) {
    const { generateBtn, progressSection, errorSection, errorMessage } = elements;

    state.status = 'error';

    generateBtn.classList.remove('loading');
    generateBtn.disabled = false;
    progressSection.style.display = 'none';
    errorSection.style.display = 'block';
    errorMessage.textContent = message;
}

// Reset app
function resetApp() {
    // Close SSE
    if (state.eventSource) {
        state.eventSource.close();
    }

    // Reset state
    state.files = [];
    state.jobId = null;
    state.status = 'idle';

    // Reset UI
    elements.fileList.innerHTML = '';
    elements.generateBtn.classList.remove('loading');
    elements.generateBtn.disabled = true;
    elements.progressSection.style.display = 'none';
    elements.resultSection.style.display = 'none';
    elements.errorSection.style.display = 'none';
    elements.progressBar.style.width = '0%';

    // Reset stages
    elements.progressStages.querySelectorAll('.stage').forEach(stage => {
        stage.classList.remove('active', 'completed');
    });
}
