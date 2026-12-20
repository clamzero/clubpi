# Lettore "ClubPi" per Music Assistant: Squeezelite con uscita PulseAudio
# (PipeWire del computer), sul sink comune della musica "clubmusic".
FROM debian:trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      squeezelite-pulseaudio pulseaudio-utils procps tini \
 && rm -rf /var/lib/apt/lists/*
COPY --chmod=755 modules/ma-player/start.sh /usr/local/bin/ma-player-start
ENV HOME=/tmp XDG_RUNTIME_DIR=/run/user/1000 PULSE_SERVER=unix:/run/user/1000/pulse/native \
    PLAYER_NAME=ClubPi MUSIC_SINK=clubmusic
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/ma-player-start"]
