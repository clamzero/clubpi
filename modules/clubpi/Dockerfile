# ClubPi in a container: Chromium (Clubhouse web) on a virtual screen, noVNC and the panel.
# Audio stays on the computer: the container uses the user's PipeWire through /run/user/<uid>.
# --
# ClubPi in un container: Chromium (Clubhouse web) su schermo virtuale, noVNC e pannello.
# L'audio resta sul computer: il container usa il PipeWire dell'utente tramite /run/user/<uid>.
FROM debian:trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      chromium xvfb x11vnc novnc websockify x11-utils \
      pulseaudio-utils pipewire-bin ffmpeg mpv nodejs bluez \
      python3-venv fonts-noto-color-emoji fonts-dejavu-core ca-certificates procps tini \
 && rm -rf /var/lib/apt/lists/*
# Utente 1000 di default; con PUID/PGID diversi il container gira con un altro
# utente, quindi la home resta scrivibile da tutti (è un container a uso singolo).
RUN groupadd -g 1000 pi && useradd -u 1000 -g 1000 -G audio -m -d /home/pi -s /bin/bash pi \
 && mkdir -p /home/pi/.config/clubpi /home/pi/.local/share/clubpi /home/pi/clubpi-media/samples \
             /run/user /tmp/.X11-unix \
 && chmod 1777 /tmp/.X11-unix && chown -R pi:pi /home/pi && chmod -R a+rwX /home/pi
COPY requirements.txt /opt/clubpi/requirements.txt
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir -r /opt/clubpi/requirements.txt
# yt-dlp (lettore da link) usa Node.js per YouTube.
RUN printf -- '--js-runtimes node\n' > /etc/yt-dlp.conf
COPY clubpi /opt/clubpi/clubpi
COPY modules/clubpi/clubpi.env.example /opt/clubpi/clubpi.env.example
COPY --chmod=755 modules/clubpi/start.sh /usr/local/bin/clubpi-start
USER pi
ENV HOME=/home/pi XDG_RUNTIME_DIR=/run/user/1000 PULSE_SERVER=unix:/run/user/1000/pulse/native \
    DISPLAY=:99 PATH=/opt/venv/bin:$PATH
WORKDIR /opt/clubpi
EXPOSE 8099 6080 8098
# Health check: the panel answers /healthz (no token). Portainer shows "healthy"/"unhealthy".
# Controllo di salute: il pannello risponde a /healthz (senza token). Portainer mostra lo stato.
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
  CMD python3 -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('CLUBPI_PANEL_PORT', '8099'), timeout=4)"
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/clubpi-start"]
