#!/bin/bash
# Avvio del lettore "ClubPi" per Music Assistant. Aspetta l'audio del computer
# (sink clubmusic); se PipeWire riparte, il container esce e Docker lo riavvia.
set -u
SOCK=${PULSE_SERVER#unix:}
BIN=$(command -v squeezelite-pulse || command -v squeezelite)
echo "ma-player: attendo l'audio del computer ($MUSIC_SINK)…"
until pactl list short sinks 2>/dev/null | awk '{print $2}' | grep -qx "$MUSIC_SINK"; do sleep 2; done
echo "ma-player: lettore \"$PLAYER_NAME\" su $MUSIC_SINK"
# -C 5: chiude l'uscita dopo 5 s di pausa, così ClubPi sa quando sta suonando.
# shellcheck disable=SC2086
PULSE_SINK=$MUSIC_SINK "$BIN" -n "$PLAYER_NAME" -o "$MUSIC_SINK" -C 5 \
  ${MA_SERVER:+-s "$MA_SERVER"} ${PLAYER_MAC:+-m "$PLAYER_MAC"} &
PID=$!
INODE=$(stat -c %i "$SOCK")
while kill -0 $PID 2>/dev/null; do
  sleep 5
  if [ ! -S "$SOCK" ] || [ "$(stat -c %i "$SOCK" 2>/dev/null)" != "$INODE" ]; then
    echo "ma-player: l'audio del computer è ripartito, riavvio"
    kill $PID; wait $PID; exit 1
  fi
done
wait $PID
