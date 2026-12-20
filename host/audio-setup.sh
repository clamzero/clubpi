#!/usr/bin/env bash
# Crea i dispositivi audio virtuali di ClubPi (idempotente).
#   clubmix    -> sink dove suona tutto quello che va in diretta (musica e clip)
#   clubmic    -> sorgente (microfono virtuale) usata da Chromium
#   clubout    -> sink "muto" per l'audio della stanza (il Pi non ha altoparlanti)
#   clubmusic  -> sink comune della musica: Plexamp, Music Assistant, lettore da link.
#                 ClubPi lo copia verso le uscite scelte (diretta, scheda audio,
#                 cassa Bluetooth, ricevitore DLNA).
#
# Con il servizio clubpi-dsp attivo, clubmix e clubmic sono ingresso e uscita del
# compressore/limitatore (filter-chain): qui si aspetta solo che compaiano.
# Senza, clubmix è un null sink e clubmic il suo monitor rimappato.
set -euo pipefail

for _ in $(seq 1 30); do pactl info >/dev/null 2>&1 && break; sleep 1; done

has_sink()   { pactl list short sinks   | awk '{print $2}' | grep -qx "$1"; }
has_source() { pactl list short sources | awk '{print $2}' | grep -qx "$1"; }

if systemctl --user is-active -q clubpi-dsp.service; then
  for _ in $(seq 1 20); do has_sink clubmix && has_source clubmic && break; sleep 0.5; done
  has_sink clubmix && has_source clubmic && echo "ClubPi audio: clubmix -> compressore -> clubmic"
fi

null_sink() {  # nome descrizione
  has_sink "$1" || pactl load-module module-null-sink sink_name="$1" \
    rate=48000 channels=2 sink_properties=device.description="$2" >/dev/null
}
null_sink clubmix ClubMix
null_sink clubout ClubOut
null_sink clubmusic "ClubPi-Musica"
has_source clubmic || pactl load-module module-remap-source master=clubmix.monitor \
  source_name=clubmic source_properties=device.description=ClubMic >/dev/null

# Versioni precedenti: Plexamp suonava su "plexout". Se nessuno lo usa più, si toglie.
if has_sink plexout; then
  id=$(pactl list short sinks | awk '$2=="plexout"{print $1}')
  if ! pactl list short sink-inputs | awk -v s="$id" '$3==s' | grep -q .; then
    mod=$(pactl list short modules | awk '$2=="module-null-sink" && /sink_name=plexout/{print $1}')
    [ -n "$mod" ] && pactl unload-module "$mod" || true
  fi
fi

pactl set-default-sink clubout
pactl set-default-source clubmic
echo "ClubPi audio pronto"
