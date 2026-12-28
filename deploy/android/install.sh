#!/data/data/com.termux/files/usr/bin/bash
# Installs the Jarvis phone server in Termux. Safe to run again to update it.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
app="$HOME/jarvis-phone"
env_file="$app/env"

pkg install -y python termux-api
mkdir -p "$app" "$HOME/.termux/boot"
cp "$here/phone_server.py" "$app/phone_server.py"

# Keep the existing token on updates so the computer stays connected.
if [ ! -s "$env_file" ]; then
    token="$(python -c 'import secrets; print(secrets.token_hex(16))')"
    (umask 077 && printf 'export JARVIS_PHONE_TOKEN=%s\n' "$token" > "$env_file")
fi

cat > "$HOME/.termux/boot/jarvis-phone" <<'BOOT'
#!/data/data/com.termux/files/usr/bin/bash
termux-wake-lock
. "$HOME/jarvis-phone/env"
while true; do
    python "$HOME/jarvis-phone/phone_server.py" > "$HOME/jarvis-phone/server.log" 2>&1
    sleep 10
done
BOOT
chmod 700 "$HOME/.termux/boot/jarvis-phone"

echo
echo "Listo. Reinicia el teléfono, o arráncalo ahora con:"
echo "  ~/.termux/boot/jarvis-phone &"
echo "Para ver el token que necesita el ordenador:"
echo "  cat ~/jarvis-phone/env"
