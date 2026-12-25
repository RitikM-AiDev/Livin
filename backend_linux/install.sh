#!/usr/bin/env bash
set -e
REPO="https://github.com/RitikM-AiDev/Livin"
INSTALL_DIR="$HOME/.local/share/livin"
BIN_DIR="$HOME/.local/bin"
TEMP_DIR=$(mktemp -d)
trap 'rm -rf "$TEMP_DIR"' EXIT
echo "Downloading Livin..."
curl -fL "$REPO/archive/refs/heads/main.tar.gz" -o "$TEMP_DIR/livin.tar.gz"
tar -xzf "$TEMP_DIR/livin.tar.gz" -C "$TEMP_DIR"
mkdir -p "$INSTALL_DIR/backend_linux"
mkdir -p "$BIN_DIR"
cp -r "$TEMP_DIR/Livin-main/backend_linux/." "$INSTALL_DIR/backend_linux/"
echo "Creating Python environment..."
python3 -m venv "$INSTALL_DIR/.venv"
echo "Installing dependencies..."
"$INSTALL_DIR/.venv/bin/python" -m pip install -r "$INSTALL_DIR/backend_linux/requirements.txt"
if [ -f "$INSTALL_DIR/backend_linux/telegram/requirements.txt" ]; then
    "$INSTALL_DIR/.venv/bin/python" -m pip install -r "$INSTALL_DIR/backend_linux/telegram/requirements.txt"
fi
cat > "$BIN_DIR/livin" <<EOF
#!/usr/bin/env bash
cd "$INSTALL_DIR/backend_linux"
exec "$INSTALL_DIR/.venv/bin/python" interface.py "\$@"
EOF
chmod +x "$BIN_DIR/livin"
PROFILE="$HOME/.profile"
if ! grep -Fq 'export PATH="$HOME/.local/bin:$PATH"' "$PROFILE" 2>/dev/null; then
    echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$PROFILE"
fi
echo "Livin installed successfully."
echo 'Run: export PATH="$HOME/.local/bin:$PATH"'
echo "Then type: livin"