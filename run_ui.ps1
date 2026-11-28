# Frontend is now HTML/CSS/JS served by the API (Streamlit removed).
Write-Host "Opening DocIntel UI via backend on http://localhost:8000/"
Set-Location $PSScriptRoot
.\run_api.ps1
