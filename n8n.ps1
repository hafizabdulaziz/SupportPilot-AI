# n8n management script for SupportPilot-AI
Write-Host "Checking n8n Docker container..." -ForegroundColor Cyan
$containerStatus = docker ps -a --filter "name=n8n" --format "{{.Status}}"

if (-not $containerStatus) {
    Write-Host "n8n container not found. Creating and starting n8n container..." -ForegroundColor Yellow
    # Bind to loopback only: FastAPI is the only intended caller of n8n.
    docker run -d --name n8n -p 127.0.0.1:5678:5678 -v n8n_data:/home/node/.n8n docker.n8n.io/n8nio/n8n
} elseif ($containerStatus -notmatch "Up") {
    Write-Host "Starting existing stopped n8n container..." -ForegroundColor Yellow
    docker start n8n
} else {
    Write-Host "n8n container is already running!" -ForegroundColor Green
}

Write-Host "Opening n8n dashboard in browser (http://localhost:5678)..." -ForegroundColor Cyan
Start-Process "http://localhost:5678"
