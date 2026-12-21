# Headless Plexamp in a container. It plays on the shared "clubmusic" sink of the
# computer's PipeWire; from there ClubPi copies the audio to the chosen outputs.
# Plexamp is a Plex program: it is not included in the image, the container
# downloads it from plex.tv on first start (version PLEXAMP_VERSION).
# --
# Plexamp headless in un container. Suona sul sink comune "clubmusic" del PipeWire
# del computer; da lì ClubPi copia l'audio verso le uscite scelte.
# Plexamp è un programma di Plex: non è incluso nell'immagine, il container lo
# scarica da plex.tv al primo avvio (versione PLEXAMP_VERSION).
FROM debian:trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      nodejs pipewire-alsa pulseaudio-utils ca-certificates wget bzip2 procps tini \
 && rm -rf /var/lib/apt/lists/*
RUN groupadd -g 1000 pi && useradd -u 1000 -g 1000 -G audio -m -d /home/pi -s /bin/bash pi \
 && mkdir -p /home/pi/plexamp /home/pi/.local/share/Plexamp /run/user \
 && chown -R pi:pi /home/pi && chmod -R a+rwX /home/pi
COPY --chmod=755 modules/plexamp/start.sh /usr/local/bin/plexamp-start
USER pi
ENV HOME=/home/pi XDG_RUNTIME_DIR=/run/user/1000 PIPEWIRE_NODE=clubmusic PULSE_SINK=clubmusic \
    PLEXAMP_VERSION=4.13.2
WORKDIR /home/pi/plexamp
EXPOSE 32500
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/plexamp-start"]
