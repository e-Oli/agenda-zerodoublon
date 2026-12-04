#!/usr/bin/env bash
set -e
echo "🚀 Installation de Agenda ZéroDoublon (Co-créé par e-Oli & Gemini)..."
mkdir -p ~/.local/bin ~/.config/radar-agenda/cache ~/.local/share/applications ~/.local/share/icons/hicolor/256x256/apps ~/.config/systemd/user
cp radar-agenda-server.py ~/.local/bin/radar-agenda-server
chmod +x ~/.local/bin/radar-agenda-server
cp index.html ~/.config/radar-agenda/index.html
cp agenda-zerodoublon.png ~/.local/share/icons/hicolor/256x256/apps/agenda-zerodoublon.png

cat << "SVC" > ~/.config/systemd/user/radar-agenda.service
[Unit]
Description=Agenda ZéroDoublon Server
After=network.target
[Service]
ExecStart=/usr/bin/python3 %h/.local/bin/radar-agenda-server
Restart=always
[Install]
WantedBy=default.target
SVC

cat << "DSK" > ~/.local/share/applications/chrome-127.0.0.1__-Default.desktop
[Desktop Entry]
Version=1.0
Type=Application
Name=Agenda ZéroDoublon
Exec=chromium --app=http://127.0.0.1:8765
Icon=agenda-zerodoublon
Terminal=false
Categories=Office;Calendar;
StartupWMClass=chrome-127.0.0.1__-Default
DSK

systemctl --user daemon-reload
systemctl --user enable --now radar-agenda.service
update-desktop-database ~/.local/share/applications/ 2>/dev/null || true
echo "✅ Agenda ZéroDoublon installé et prêt dans votre menu Applications !"
