# Lance les 4 services du projet, chacun dans sa propre fenetre.
# Utilisation : clic droit > "Executer avec PowerShell", ou dans un terminal :
#   powershell -ExecutionPolicy Bypass -File .\start.ps1
# Pour arreter : fermer les 4 fenetres.
#
# Les commandes utilisent des chemins RELATIFS : le chemin du dossier contient
# une apostrophe (de l'Enseignement) qui casserait une commande entre guillemets.

$root = $PSScriptRoot

function Start-ServiceWindow($title, $dir, $command) {
    Start-Process powershell -WorkingDirectory $dir -ArgumentList @(
        "-NoExit", "-ExecutionPolicy", "Bypass", "-Command",
        "`$Host.UI.RawUI.WindowTitle = '$title'; `$env:PYTHONIOENCODING = 'utf-8'; $command"
    )
}

# API (IPv4 explicite)
Start-ServiceWindow "API client 8001" $root `
    ".\venv\Scripts\python.exe -m uvicorn api.server:app --host 127.0.0.1 --port 8001"
Start-ServiceWindow "API admin 8002" $root `
    ".\venv\Scripts\python.exe -m uvicorn admin.api.admin_server:app --host 127.0.0.1 --port 8002"

# Frontends (meme adresse IPv4 que les API)
Start-ServiceWindow "Frontend client 5173" (Join-Path $root "frontend") `
    "`$env:VITE_API_URL = 'http://127.0.0.1:8001'; .\node_modules\.bin\vite.cmd --host 127.0.0.1 --port 5173 --strictPort"
Start-ServiceWindow "Frontend admin 5174" (Join-Path $root "admin_frontend") `
    "`$env:VITE_ADMIN_API_URL = 'http://127.0.0.1:8002'; .\node_modules\.bin\vite.cmd --host 127.0.0.1 --port 5174 --strictPort"

Write-Host ""
Write-Host "Demarrage en cours (le premier message au chatbot peut prendre ~20 s) :"
Write-Host "  Client : http://127.0.0.1:5173"
Write-Host "  Admin  : http://127.0.0.1:5174  (token = ligne ADMIN_SECRET_TOKEN du fichier .env)"
Start-Sleep -Seconds 5
Start-Process "http://127.0.0.1:5173"
