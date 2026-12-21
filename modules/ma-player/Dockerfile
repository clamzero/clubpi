# "ClubPi" player for Music Assistant: a Sendspin client (Music Assistant's native
# protocol), playing on the shared "clubmusic" music sink of the computer's
# PipeWire (via pipewire-alsa).
# --
# Lettore "ClubPi" per Music Assistant: client Sendspin (il protocollo nativo di
# Music Assistant), con uscita sul sink comune della musica "clubmusic" del
# PipeWire del computer (via pipewire-alsa).
FROM debian:trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3-venv libportaudio2 pipewire-alsa pulseaudio-utils procps tini \
 && rm -rf /var/lib/apt/lists/*
ARG SENDSPIN_VERSION=9.1.0
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir "sendspin${SENDSPIN_VERSION:+==$SENDSPIN_VERSION}" \
 && mkdir -p /data && chmod 777 /data
COPY --chmod=755 modules/ma-player/start.sh /usr/local/bin/ma-player-start
ENV HOME=/data XDG_RUNTIME_DIR=/run/user/1000 PULSE_SERVER=unix:/run/user/1000/pulse/native \
    PLAYER_NAME=ClubPi MUSIC_SINK=clubmusic PIPEWIRE_NODE=clubmusic PATH=/opt/venv/bin:$PATH
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/ma-player-start"]
