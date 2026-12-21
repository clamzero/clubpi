#!/usr/bin/env bash
# Audio di base di ClubPi sul computer che ospita i container (Debian 12/13,
# Raspberry Pi OS, Ubuntu). Va lanciato una volta come utente normale; si può
# rilanciare senza problemi (aggiorna solo quello che è cambiato).
#
# Installa e configura, per l'utente che lo lancia:
#   - PipeWire (sessione utente sempre attiva, anche senza login)
#   - il compressore/limitatore "clubpi-dsp" (filter-chain + swh-plugins)
#   - i dispositivi virtuali "clubpi-audio" (clubmix, clubmic, clubout, clubmusic)
#
# I container usano questo PipeWire tramite /run/user/<uid>.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.local/share/clubpi-host"
UNITS="$HOME/.config/systemd/user"
# Lingua dei messaggi: CLUBPI_LANG (lo passa clubpi.sh da .env), altrimenti la lingua del sistema.
is_it() { case "${CLUBPI_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}}" in it*) return 0;; *) return 1;; esac; }
t() { if is_it; then printf '%s' "$1"; else printf '%s' "$2"; fi; }   # t "italiano" "english"
[ "$(id -u)" -ne 0 ] || { t "Lancialo con il tuo utente, non come root (sudo viene chiesto quando serve)" \
                            "Run it as your normal user, not as root (sudo is asked for when needed)"; echo; exit 1; }

echo "==> $(t "Pacchetti audio" "Audio packages")"
PKGS="pipewire pipewire-pulse wireplumber pulseaudio-utils swh-plugins libspa-0.2-bluetooth bluez dbus-user-session"
missing=$(for p in $PKGS; do dpkg -s "$p" >/dev/null 2>&1 || echo "$p"; done)
if [ -n "$missing" ]; then
  sudo apt-get update
  # shellcheck disable=SC2086
  sudo apt-get install -y --no-install-recommends $missing
fi

echo "==> $(t "Sessione utente sempre attiva (PipeWire senza login)" "User session always on (PipeWire without login)")"
loginctl show-user "$USER" -p Linger 2>/dev/null | grep -q yes || sudo loginctl enable-linger "$USER"
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
systemctl --user enable --now pipewire pipewire-pulse wireplumber >/dev/null

echo "==> $(t "Compressore e dispositivi virtuali" "Compressor and virtual devices")"
mkdir -p "$DEST" "$UNITS"
changed=0
put() {  # sorgente destinazione
  if ! cmp -s "$1" "$2"; then install -m "${3:-644}" "$1" "$2"; changed=1; fi
}
put "$HERE/clubpi-dsp.conf" "$DEST/clubpi-dsp.conf"
put "$HERE/audio-setup.sh" "$DEST/audio-setup.sh" 755

tmp=$(mktemp -d)
cat > "$tmp/clubpi-dsp.service" <<EOF
[Unit]
Description=ClubPi - compressore/limitatore sul mix (PipeWire filter-chain)
After=pipewire.service pipewire-pulse.service wireplumber.service
Wants=pipewire.service pipewire-pulse.service
Before=clubpi-audio.service
# Senza swh-plugins il servizio non parte e clubpi-audio crea la catena semplice.
ConditionPathExists=/usr/lib/ladspa/sc4_1882.so

[Service]
ExecStart=/usr/bin/pipewire -c $DEST/clubpi-dsp.conf
Restart=on-failure
RestartSec=2

[Install]
WantedBy=default.target
EOF
cat > "$tmp/clubpi-audio.service" <<EOF
[Unit]
Description=ClubPi - dispositivi audio virtuali
After=pipewire-pulse.service wireplumber.service clubpi-dsp.service
Wants=pipewire-pulse.service wireplumber.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=$DEST/audio-setup.sh

[Install]
WantedBy=default.target
EOF
put "$tmp/clubpi-dsp.service" "$UNITS/clubpi-dsp.service"
put "$tmp/clubpi-audio.service" "$UNITS/clubpi-audio.service"
rm -rf "$tmp"

systemctl --user daemon-reload
systemctl --user enable clubpi-dsp clubpi-audio >/dev/null 2>&1
if [ "$changed" = 1 ] || ! systemctl --user is-active -q clubpi-audio; then
  systemctl --user restart clubpi-dsp 2>/dev/null || true
  systemctl --user restart clubpi-audio
  echo "   $(t "audio (ri)avviato" "audio (re)started")"
  echo "changed" > "$DEST/.restarted"   # clubpi.sh riavvia i container che usano l'audio
else
  echo "   $(t "già aggiornato" "already up to date")"
fi

pactl list short sinks | awk '{print "   " $2}' | grep -E "club" || true
