#!/usr/bin/env bash
# ClubPi: installation and management / installazione e gestione.
# ./clubpi.sh without arguments prints the commands (in English or Italian:
# CLUBPI_LANG in .env, otherwise the system language).
# ./clubpi.sh senza argomenti elenca i comandi (in inglese o in italiano:
# CLUBPI_LANG in .env, altrimenti la lingua del sistema).
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
ENV="$DIR/.env"
cd "$DIR"

# Lingua dei messaggi: CLUBPI_LANG (da .env), altrimenti la lingua del sistema.
is_it() { case "${CLUBPI_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}}" in it*) return 0;; *) return 1;; esac; }
t() { if is_it; then printf '%s' "$1"; else printf '%s' "$2"; fi; }   # t "italiano" "english"

say()  { printf '\033[1m==> %s\033[0m\n' "$*"; }
die()  { echo "$(t Errore Error): $*" >&2; exit 1; }

usage() {
  if is_it; then cat <<'EOF'
ClubPi: installazione e gestione.

  ./clubpi.sh setup            prima installazione: audio di base, .env, immagini, avvio
  ./clubpi.sh up [modulo...]   avvia (o aggiorna) i moduli scelti in .env
  ./clubpi.sh down [modulo...] ferma i moduli (i dati restano nei volumi)
  ./clubpi.sh build [modulo...] costruisce le immagini senza avviare nulla
  ./clubpi.sh update           git pull + audio di base + up
  ./clubpi.sh status           stato di audio, container e indirizzo del pannello
  ./clubpi.sh logs <modulo>    log del modulo
  ./clubpi.sh plexamp-claim    collega Plexamp all'account Plex (una volta)
  ./clubpi.sh tailscale        pubblica pannello, schermo e Music Assistant nella tailnet

Moduli: clubpi, plexamp, music-assistant, ma-player (vedi .env.example).
Lingua dei messaggi: CLUBPI_LANG=it oppure en in .env.
EOF
  else cat <<'EOF'
ClubPi: installation and management.

  ./clubpi.sh setup            first install: base audio, .env, images, start
  ./clubpi.sh up [module...]   start (or update) the modules chosen in .env
  ./clubpi.sh down [module...] stop the modules (data stays in the volumes)
  ./clubpi.sh build [module...] build the images without starting anything
  ./clubpi.sh update           git pull + base audio + up
  ./clubpi.sh status           audio, containers and panel address
  ./clubpi.sh logs <module>    module logs
  ./clubpi.sh plexamp-claim    link Plexamp to your Plex account (once)
  ./clubpi.sh tailscale        publish panel, screen and Music Assistant on your tailnet

Modules: clubpi, plexamp, music-assistant, ma-player (see .env.example).
Message language: CLUBPI_LANG=en or it in .env.
EOF
  fi
}

load_env() {
  [ -f "$ENV" ] || die "$(t "manca .env: lancia prima ./clubpi.sh setup" ".env is missing: run ./clubpi.sh setup first")"
  set -a; . "$ENV"; set +a
}
modules() {  # moduli richiesti sulla riga di comando, altrimenti quelli di .env
  if [ $# -gt 0 ]; then echo "$@"; else echo "${CLUBPI_MODULES:-clubpi}"; fi
}
compose() {  # modulo argomenti...
  local m=$1; shift
  [ -f "$DIR/modules/$m/compose.yaml" ] || die "$(t "modulo sconosciuto" "unknown module"): $m"
  docker compose --env-file "$ENV" -f "$DIR/modules/$m/compose.yaml" "$@"
}
has_build() { grep -q '^\s*build:' "$DIR/modules/$1/compose.yaml"; }

need_docker() {
  command -v docker >/dev/null || die "$(t "Docker non c'è. Installalo con" "Docker is not installed. Install it with"): curl -fsSL https://get.docker.com | sh"
  docker compose version >/dev/null 2>&1 || die "$(t "manca il plugin docker compose" "the docker compose plugin is missing")"
  docker info >/dev/null 2>&1 || die "$(t "non posso usare Docker: aggiungi l'utente al gruppo docker (sudo usermod -aG docker $USER) e rientra" \
                                         "cannot use Docker: add your user to the docker group (sudo usermod -aG docker $USER) and log in again")"
}

cmd_build() {
  load_env; need_docker
  for m in $(modules "$@"); do
    has_build "$m" || continue
    say "$(t Immagine Image) $m"
    compose "$m" build
  done
}

cmd_up() {
  load_env; need_docker
  for m in $(modules "$@"); do
    say "$(t Modulo Module) $m"
    if has_build "$m" && [ -z "${CLUBPI_IMAGE_PREFIX:-}" ]; then
      compose "$m" up -d --build
    else
      compose "$m" pull -q
      compose "$m" up -d
    fi
  done
  # Se l'audio di base è stato riavviato, i container che lo usano vanno riavviati.
  local mark="$HOME/.local/share/clubpi-host/.restarted"
  if [ -f "$mark" ]; then
    for c in clubpi plexamp clubpi-ma-player; do
      docker ps -q -f "name=^${c}$" | grep -q . && docker restart "$c" >/dev/null && echo "   $(t riavviato restarted) $c"
    done
    rm -f "$mark"
  fi
}

cmd_down() {
  load_env; need_docker
  for m in $(modules "$@"); do say "$(t Fermo Stopping) $m"; compose "$m" down; done
}

cmd_setup() {
  need_docker
  say "$(t "Audio di base" "Base audio")"
  bash "$DIR/host/setup-audio.sh"
  if [ ! -f "$ENV" ]; then
    say "$(t "Configurazione (.env)" "Configuration (.env)")"
    sed -e "s/^PUID=.*/PUID=$(id -u)/" -e "s/^PGID=.*/PGID=$(id -g)/" \
        -e "s#^CLUBPI_CLIPS_DIR=.*#CLUBPI_CLIPS_DIR=$HOME/clubpi-media/samples#" \
        -e "s/^CLUBPI_LANG=.*/CLUBPI_LANG=$(t it en)/" \
        "$DIR/.env.example" > "$ENV"
    if [ -f /etc/timezone ]; then sed -i "s#^TZ=.*#TZ=$(cat /etc/timezone)#" "$ENV"; fi
    echo "   $(t "creato .env: controlla CLUBPI_MODULES (moduli da avviare) e poi rilancia se lo cambi" \
               "created .env: check CLUBPI_MODULES (modules to start) and run again if you change it")"
  fi
  load_env
  mkdir -p "$CLUBPI_CLIPS_DIR"
  cmd_up
  cmd_status
  case " $CLUBPI_MODULES " in *" plexamp "*)
    docker run --rm -v plexamp_data:/d --entrypoint test "${CLUBPI_IMAGE_PREFIX:-}plexamp:${CLUBPI_TAG:-latest}" -d /d/Settings || \
      echo "$(t "Plexamp non è ancora collegato al tuo account" "Plexamp is not linked to your account yet"): ./clubpi.sh plexamp-claim";;
  esac
}

cmd_update() {
  if [ -d "$DIR/.git" ]; then say "$(t "Aggiorno i file" "Updating the files")"; git -C "$DIR" pull --ff-only; fi
  say "$(t "Audio di base" "Base audio")"
  bash "$DIR/host/setup-audio.sh"
  cmd_up
}

panel_url() {
  local tok name
  tok=$(docker exec clubpi sh -c '. ~/.config/clubpi/clubpi.env; echo "$CLUBPI_TOKEN"' 2>/dev/null || true)
  name=$(tailscale status --json 2>/dev/null | python3 -c 'import sys,json;print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)
  if [ -n "$name" ] && tailscale serve status 2>/dev/null | grep -q ":8443"; then
    echo "https://$name:8443/?token=$tok"
  else
    echo "http://127.0.0.1:${CLUBPI_PANEL_PORT:-8099}/?token=$tok  ($(t "solo da questo computer: vedi ./clubpi.sh tailscale" "this computer only: see ./clubpi.sh tailscale"))"
  fi
}

cmd_status() {
  load_env
  say "$(t "Audio di base" "Base audio")"
  for u in pipewire pipewire-pulse wireplumber clubpi-dsp clubpi-audio; do
    printf '   %-16s %s\n' "$u" "$(systemctl --user is-active "$u" 2>/dev/null || true)"
  done
  pactl list short sinks 2>/dev/null | awk '$2 ~ /^club/ {print "   sink " $2}'
  say "Container"
  docker ps -a --format '   {{.Names}}\t{{.Status}}' | grep -E "clubpi|plexamp|music-assistant" || echo "   $(t nessuno none)"
  if docker ps -q -f name=^clubpi$ | grep -q .; then
    say "$(t Pannello Panel)"
    echo "   $(panel_url)"
  fi
  if docker ps -q -f name=^music-assistant$ | grep -q .; then
    echo "   Music Assistant: ${CLUBPI_MA_PUBLIC_URL:-http://$(hostname -I | awk '{print $1}'):8095}"
  fi
}

cmd_logs() { load_env; [ $# -ge 1 ] || die "$(t "uso: ./clubpi.sh logs <modulo>" "usage: ./clubpi.sh logs <module>")"; compose "$1" logs -f --tail 100; }

cmd_plexamp_claim() {
  load_env; need_docker
  say "$(t "Collegamento di Plexamp all'account Plex" "Linking Plexamp to your Plex account")"
  echo "   $(t "Apri https://plex.tv/claim, copia il codice e incollalo qui sotto quando richiesto." \
              "Open https://plex.tv/claim, copy the code and paste it below when asked.")"
  docker stop plexamp >/dev/null 2>&1 || true
  docker run --rm -it --network host --user "${PUID:-1000}:${PGID:-1000}" \
    -e XDG_RUNTIME_DIR="/run/user/${PUID:-1000}" -e PLEXAMP_VERSION="${PLEXAMP_VERSION:-4.13.2}" \
    -v plexamp_app:/home/pi/plexamp -v plexamp_data:/home/pi/.local/share/Plexamp \
    --entrypoint bash "${CLUBPI_IMAGE_PREFIX:-}plexamp:${CLUBPI_TAG:-latest}" \
    -c '[ -f js/index.js ] || { wget -q -O /tmp/p.tbz2 "https://plexamp.plex.tv/headless/Plexamp-Linux-headless-v$PLEXAMP_VERSION.tar.bz2" && tar -xjf /tmp/p.tbz2 -C ~; }; node js/index.js' || true
  docker start plexamp >/dev/null
  echo "   $(t "Fatto: nell'app Plexamp scegli il lettore con il nome che hai dato." \
              "Done: in the Plexamp app, pick the player with the name you gave it.")"
}

cmd_tailscale() {
  load_env
  command -v tailscale >/dev/null || die "$(t "Tailscale non è installato" "Tailscale is not installed")"
  local cur; cur=$(sudo tailscale serve status 2>/dev/null || true)
  pub() {  # porta_https destinazione descrizione
    if echo "$cur" | grep -qE ":$1( |$)"; then
      echo "   :$1 $(t "è già usata, la lascio com'è" "is already in use, leaving it as it is") ($3)"
    else
      sudo tailscale serve --bg --https="$1" "$2" >/dev/null && echo "   https://<$(t nome name)>:$1 -> $3"
    fi
  }
  say "$(t "Tailscale serve (solo nella tua tailnet)" "Tailscale serve (only on your tailnet)")"
  pub 8443 "http://127.0.0.1:${CLUBPI_PANEL_PORT:-8099}" "$(t pannello panel)"
  pub 8444 "http://127.0.0.1:6080" "$(t "schermo (noVNC)" "screen (noVNC)")"
  case " $CLUBPI_MODULES " in *" music-assistant "*) pub 9450 "http://127.0.0.1:8095" "Music Assistant";; esac
}

# La lingua scelta in .env vale anche per l'elenco dei comandi.
if [ -f "$ENV" ] && [ -z "${CLUBPI_LANG:-}" ]; then
  CLUBPI_LANG=$(sed -n 's/^CLUBPI_LANG=["'\'']\{0,1\}\([a-z]*\).*/\1/p' "$ENV" | tail -1)
fi
export CLUBPI_LANG="${CLUBPI_LANG:-}"   # anche per host/setup-audio.sh

case "${1:-}" in
  setup)  shift; cmd_setup "$@";;
  up)     shift; cmd_up "$@";;
  down)   shift; cmd_down "$@";;
  build)  shift; cmd_build "$@";;
  update) shift; cmd_update "$@";;
  status) shift; cmd_status "$@";;
  logs)   shift; cmd_logs "$@";;
  plexamp-claim) shift; cmd_plexamp_claim "$@";;
  tailscale) shift; cmd_tailscale "$@";;
  *) usage; exit 1;;
esac
