#!/bin/bash
# Avvio del lettore "ClubPi" per Music Assistant (Sendspin). Aspetta l'audio del
# computer (sink clubmusic); se PipeWire riparte, il container esce e Docker lo
# riavvia. Lo stato (suona/fermo) viene scritto in $XDG_RUNTIME_DIR/clubpi-ma-player,
# che il pannello di ClubPi legge.
set -u
SOCK=$XDG_RUNTIME_DIR/pipewire-0
STATE=$XDG_RUNTIME_DIR/clubpi-ma-player
echo "ma-player: attendo l'audio del computer ($MUSIC_SINK)…"
until [ -S "$SOCK" ] && pactl list short sinks 2>/dev/null | awk '{print $2}' | grep -qx "$MUSIC_SINK"; do sleep 2; done
echo stopped > "$STATE"
echo "ma-player: lettore \"$PLAYER_NAME\" su $MUSIC_SINK"
sendspin daemon --name "$PLAYER_NAME" --audio-device default --settings-dir /data \
  --hardware-volume false --disable-mpris \
  --hook-start "sh -c 'echo playing > $STATE'" --hook-stop "sh -c 'echo stopped > $STATE'" &
PID=$!
INODE=$(stat -c %i "$SOCK")
while kill -0 $PID 2>/dev/null; do
  sleep 5
  if [ ! -S "$SOCK" ] || [ "$(stat -c %i "$SOCK" 2>/dev/null)" != "$INODE" ]; then
    echo "ma-player: l'audio del computer è ripartito, riavvio"
    kill $PID; wait $PID; exit 1
  fi
done
echo stopped > "$STATE"
wait $PID
