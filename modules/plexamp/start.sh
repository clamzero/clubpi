#!/bin/bash
# Avvio di Plexamp headless. Se PipeWire del computer riparte, Plexamp perderebbe l'audio:
# in quel caso il container esce e Docker lo riavvia.
set -u
SOCK=$XDG_RUNTIME_DIR/pipewire-0
if [ ! -f "$HOME/plexamp/js/index.js" ]; then
  echo "Plexamp: scarico la versione $PLEXAMP_VERSION"
  wget -q -O /tmp/plexamp.tar.bz2 "https://plexamp.plex.tv/headless/Plexamp-Linux-headless-v$PLEXAMP_VERSION.tar.bz2"
  tar -xjf /tmp/plexamp.tar.bz2 -C "$HOME" && rm -f /tmp/plexamp.tar.bz2
fi
echo "Plexamp: attendo l'audio del computer (clubmusic)…"
until [ -S "$SOCK" ] && pactl list short sinks 2>/dev/null | awk '{print $2}' | grep -qx clubmusic; do sleep 2; done
if [ ! -d "$HOME/.local/share/Plexamp/Settings" ]; then
  echo "Plexamp: non ancora collegato. Ferma il container e collegalo con:"
  echo "  ./clubpi.sh plexamp-claim   (chiede il codice di https://plex.tv/claim)"
fi
node js/index.js &
NODE=$!
INODE=$(stat -c %i "$SOCK")
while kill -0 $NODE 2>/dev/null; do
  sleep 5
  if [ ! -S "$SOCK" ] || [ "$(stat -c %i "$SOCK" 2>/dev/null)" != "$INODE" ]; then
    echo "Plexamp: l'audio del computer è ripartito, riavvio"
    kill $NODE; wait $NODE; exit 1
  fi
done
wait $NODE
