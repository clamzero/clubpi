#!/bin/bash
# Avvio del container ClubPi: schermo virtuale, VNC, noVNC e pannello (con Chromium).
# Se uno dei processi si ferma, il container esce e Docker lo riavvia.
set -u
# Lingua dei log: CLUBPI_LANG (it/en, da .env tramite compose.yaml).
t() { case "${CLUBPI_LANG:-en}" in it*) printf '%s' "$1";; *) printf '%s' "$2";; esac; }
CONF=$HOME/.config/clubpi
mkdir -p "$CONF" "$HOME/.local/share/clubpi"

new_token() { head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32; }

# Configurazione: al primo avvio (volume vuoto) crea clubpi.env con un token nuovo.
if [ ! -f "$CONF/clubpi.env" ]; then
  sed "s/^CLUBPI_TOKEN=.*/CLUBPI_TOKEN=$(new_token)/" \
    /opt/clubpi/clubpi.env.example > "$CONF/clubpi.env"
  echo "ClubPi: $(t "creato $CONF/clubpi.env (token nuovo)" "created $CONF/clubpi.env (new token)")"
fi
set -a; . "$CONF/clubpi.env"; set +a
# Token vuoto, assente o rimasto quello di esempio: ne crea uno nuovo (il pannello non parte senza).
case "${CLUBPI_TOKEN:-}" in
  ""|CHANGE_ME|CAMBIAMI)
    CLUBPI_TOKEN=$(new_token); export CLUBPI_TOKEN
    sed -i '/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}CLUBPI_TOKEN=/d' "$CONF/clubpi.env"
    printf '\nCLUBPI_TOKEN=%s\n' "$CLUBPI_TOKEN" >> "$CONF/clubpi.env"
    echo "ClubPi: $(t "token mancante, creato uno nuovo: ./clubpi.sh status" "token missing, created a new one: ./clubpi.sh status")";;
esac
if [ ! -f "$CONF/vnc.passwd" ]; then
  head -c 12 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 8 > "$CONF/vnc.pass"
  x11vnc -storepasswd "$(cat "$CONF/vnc.pass")" "$CONF/vnc.passwd" >/dev/null 2>&1
fi

# L'audio è quello del computer (host/setup-audio.sh: clubpi-audio e clubpi-dsp).
echo "ClubPi: $(t "attendo l'audio del computer" "waiting for the computer's audio") (clubmix, clubmic)…"
until pactl list short sinks 2>/dev/null | grep -qw clubmix && \
      pactl list short sources 2>/dev/null | grep -qw clubmic; do sleep 2; done
echo "ClubPi: $(t "audio pronto" "audio ready")"

rm -f /tmp/.X99-lock
Xvfb :99 -screen 0 "${CLUBPI_VIEWPORT_W:-500}x${CLUBPI_VIEWPORT_H:-900}x24" -nolisten tcp &
for _ in $(seq 50); do xdpyinfo -display :99 >/dev/null 2>&1 && break; sleep 0.2; done
x11vnc -display :99 -localhost -rfbport 5900 -forever -shared -rfbauth "$CONF/vnc.passwd" -noxdamage -quiet &
websockify --web /usr/share/novnc 127.0.0.1:6080 127.0.0.1:5900 >/dev/null 2>&1 &
# Il profilo di Chromium può avere un blocco rimasto da un arresto brusco.
rm -f "$HOME/.local/share/clubpi/chromium/Singleton"*
/opt/venv/bin/uvicorn clubpi.app:app --host 127.0.0.1 --port "${CLUBPI_PANEL_PORT:-8099}" &
wait -n
echo "ClubPi: $(t "un processo si è fermato, il container riparte" "a process stopped, restarting the container")"
exit 1
