#!/usr/bin/env bash
# ClubPi: installazione e gestione.
#
#   ./clubpi.sh setup            prima installazione: audio di base, .env, immagini, avvio
#   ./clubpi.sh up [modulo...]   avvia (o aggiorna) i moduli scelti in .env
#   ./clubpi.sh down [modulo...] ferma i moduli (i dati restano nei volumi)
#   ./clubpi.sh build [modulo...] costruisce le immagini senza avviare nulla
#   ./clubpi.sh update           git pull + audio di base + up
#   ./clubpi.sh status           stato di audio, container e indirizzo del pannello
#   ./clubpi.sh logs <modulo>    log del modulo
#   ./clubpi.sh plexamp-claim    collega Plexamp all'account Plex (una volta)
#   ./clubpi.sh tailscale        pubblica pannello, schermo e Music Assistant nella tailnet
#
# Moduli: clubpi, plexamp, music-assistant, ma-player (vedi .env.example).
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
ENV="$DIR/.env"
cd "$DIR"

say()  { printf '\033[1m==> %s\033[0m\n' "$*"; }
die()  { echo "Errore: $*" >&2; exit 1; }

load_env() {
  [ -f "$ENV" ] || die "manca .env: lancia prima ./clubpi.sh setup"
  set -a; . "$ENV"; set +a
}
modules() {  # moduli richiesti sulla riga di comando, altrimenti quelli di .env
  if [ $# -gt 0 ]; then echo "$@"; else echo "${CLUBPI_MODULES:-clubpi}"; fi
}
compose() {  # modulo argomenti...
  local m=$1; shift
  [ -f "$DIR/modules/$m/compose.yaml" ] || die "modulo sconosciuto: $m"
  docker compose --env-file "$ENV" -f "$DIR/modules/$m/compose.yaml" "$@"
}
has_build() { grep -q '^\s*build:' "$DIR/modules/$1/compose.yaml"; }

need_docker() {
  command -v docker >/dev/null || die "Docker non c'è. Installalo con: curl -fsSL https://get.docker.com | sh"
  docker compose version >/dev/null 2>&1 || die "manca il plugin docker compose"
  docker info >/dev/null 2>&1 || die "non posso usare Docker: aggiungi l'utente al gruppo docker (sudo usermod -aG docker $USER) e rientra"
}

cmd_build() {
  load_env; need_docker
  for m in $(modules "$@"); do
    has_build "$m" || continue
    say "Immagine $m"
    compose "$m" build
  done
}

cmd_up() {
  load_env; need_docker
  for m in $(modules "$@"); do
    say "Modulo $m"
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
      docker ps -q -f "name=^${c}$" | grep -q . && docker restart "$c" >/dev/null && echo "   riavviato $c"
    done
    rm -f "$mark"
  fi
}

cmd_down() {
  load_env; need_docker
  for m in $(modules "$@"); do say "Fermo $m"; compose "$m" down; done
}

cmd_setup() {
  need_docker
  say "Audio di base"
  bash "$DIR/host/setup-audio.sh"
  if [ ! -f "$ENV" ]; then
    say "Configurazione (.env)"
    sed -e "s/^PUID=.*/PUID=$(id -u)/" -e "s/^PGID=.*/PGID=$(id -g)/" \
        -e "s#^CLUBPI_CLIPS_DIR=.*#CLUBPI_CLIPS_DIR=$HOME/clubpi-media/samples#" \
        "$DIR/.env.example" > "$ENV"
    if [ -f /etc/timezone ]; then sed -i "s#^TZ=.*#TZ=$(cat /etc/timezone)#" "$ENV"; fi
    echo "   creato .env: controlla CLUBPI_MODULES (moduli da avviare) e poi rilancia se lo cambi"
  fi
  load_env
  mkdir -p "$CLUBPI_CLIPS_DIR"
  cmd_up
  cmd_status
  case " $CLUBPI_MODULES " in *" plexamp "*)
    docker run --rm -v plexamp_data:/d --entrypoint test "${CLUBPI_IMAGE_PREFIX:-}plexamp:${CLUBPI_TAG:-latest}" -d /d/Settings || \
      echo "Plexamp non è ancora collegato al tuo account: ./clubpi.sh plexamp-claim";;
  esac
}

cmd_update() {
  if [ -d "$DIR/.git" ]; then say "Aggiorno i file"; git -C "$DIR" pull --ff-only; fi
  say "Audio di base"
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
    echo "http://127.0.0.1:${CLUBPI_PANEL_PORT:-8099}/?token=$tok  (solo da questo computer: vedi ./clubpi.sh tailscale)"
  fi
}

cmd_status() {
  load_env
  say "Audio di base"
  for u in pipewire pipewire-pulse wireplumber clubpi-dsp clubpi-audio; do
    printf '   %-16s %s\n' "$u" "$(systemctl --user is-active "$u" 2>/dev/null || true)"
  done
  pactl list short sinks 2>/dev/null | awk '$2 ~ /^club/ {print "   sink " $2}'
  say "Container"
  docker ps -a --format '   {{.Names}}\t{{.Status}}' | grep -E "clubpi|plexamp|music-assistant" || echo "   nessuno"
  if docker ps -q -f name=^clubpi$ | grep -q .; then
    say "Pannello"
    echo "   $(panel_url)"
  fi
  if docker ps -q -f name=^music-assistant$ | grep -q .; then
    echo "   Music Assistant: ${CLUBPI_MA_PUBLIC_URL:-http://$(hostname -I | awk '{print $1}'):8095}"
  fi
}

cmd_logs() { load_env; [ $# -ge 1 ] || die "uso: ./clubpi.sh logs <modulo>"; compose "$1" logs -f --tail 100; }

cmd_plexamp_claim() {
  load_env; need_docker
  say "Collegamento di Plexamp all'account Plex"
  echo "   Apri https://plex.tv/claim, copia il codice e incollalo qui sotto quando richiesto."
  docker stop plexamp >/dev/null 2>&1 || true
  docker run --rm -it --network host --user "${PUID:-1000}:${PGID:-1000}" \
    -e XDG_RUNTIME_DIR="/run/user/${PUID:-1000}" -e PLEXAMP_VERSION="${PLEXAMP_VERSION:-4.13.2}" \
    -v plexamp_app:/home/pi/plexamp -v plexamp_data:/home/pi/.local/share/Plexamp \
    --entrypoint bash "${CLUBPI_IMAGE_PREFIX:-}plexamp:${CLUBPI_TAG:-latest}" \
    -c '[ -f js/index.js ] || { wget -q -O /tmp/p.tbz2 "https://plexamp.plex.tv/headless/Plexamp-Linux-headless-v$PLEXAMP_VERSION.tar.bz2" && tar -xjf /tmp/p.tbz2 -C ~; }; node js/index.js' || true
  docker start plexamp >/dev/null
  echo "   Fatto: nell'app Plexamp scegli il lettore con il nome che hai dato."
}

cmd_tailscale() {
  load_env
  command -v tailscale >/dev/null || die "Tailscale non è installato"
  local cur; cur=$(sudo tailscale serve status 2>/dev/null || true)
  pub() {  # porta_https destinazione descrizione
    if echo "$cur" | grep -qE ":$1( |$)"; then
      echo "   :$1 è già usata, la lascio com'è ($3)"
    else
      sudo tailscale serve --bg --https="$1" "$2" >/dev/null && echo "   https://<nome>:$1 -> $3"
    fi
  }
  say "Tailscale serve (solo nella tua tailnet)"
  pub 8443 "http://127.0.0.1:${CLUBPI_PANEL_PORT:-8099}" "pannello"
  pub 8444 "http://127.0.0.1:6080" "schermo (noVNC)"
  case " $CLUBPI_MODULES " in *" music-assistant "*) pub 9450 "http://127.0.0.1:8095" "Music Assistant";; esac
}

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
  *) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 1;;
esac
