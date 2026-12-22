<img src="clubpi/static/icon.svg" alt="" width="96" align="right">

# ClubPi

[English](README.md) · **Italiano**

ClubPi tiene un account Clubhouse sempre collegato su un computer senza schermo
(per esempio un Raspberry Pi) e ti permette di trasmettere in stanza musica e clip
da un pannello sul telefono.

- **Clubhouse web** gira in Chromium su uno schermo virtuale. Usa come microfono un dispositivo audio virtuale.
- **La musica** arriva da più sorgenti, una alla volta:
  - **Plexamp** (la tua libreria Plex);
  - **Music Assistant** (YouTube Music, Spotify, Tidal, Plex, radio, e anche Spotify Connect e AirPlay);
  - **un lettore da link** (YouTube, SoundCloud, Bandcamp, Mixcloud, radio, file audio).
- **Le clip** (applausi, jingle, effetti) partono da pad nel pannello.
- **La stessa musica** può suonare insieme anche su casse Bluetooth, ricevitori DLNA e sulle uscite audio del computer.

```
 Plexamp ───────────┐
 Music Assistant ───┼─► "clubmusic" ─┬─► copia ─► "clubmix" ─► compressore ─► "clubmic" ─► Chromium (Clubhouse)
 lettore da link ───┘                ├─► cassa Bluetooth / scheda audio          ▲
                                     └─► ricevitori DLNA (MP3 sulla rete)        │
 clip ───────────────────────────────────────────────► "clubmix" ────────────────┘
 Pannello web :8099 ── (tailscale serve / proxy) ── telefono, Home Assistant, smartwatch
 Schermo virtuale ── noVNC :6080 ── schermo remoto nel browser
```

## Come è fatto

| Parte | Dove gira | Cosa fa |
|---|---|---|
| **Audio di base** (`host/`) | sul computer, servizi dell'utente | PipeWire, compressore/limitatore (`clubpi-dsp`), dispositivi virtuali `clubmix`, `clubmic`, `clubout`, `clubmusic` (`clubpi-audio`) |
| **clubpi** (`modules/clubpi`) | container | Chromium con Clubhouse, pannello, noVNC, lettore da link, uscite della musica |
| **plexamp** (`modules/plexamp`) | container, facoltativo | Plexamp headless (serve un account Plex con Plex Pass) |
| **music-assistant** (`modules/music-assistant`) | container, facoltativo | il server Music Assistant (immagine ufficiale). Non serve se lo hai già, per esempio in Home Assistant |
| **ma-player** (`modules/ma-player`) | container, facoltativo | il lettore "ClubPi" che Music Assistant usa per suonare in ClubPi (client Sendspin, il protocollo nativo di Music Assistant) |

L'audio di base resta fuori da Docker perché Bluetooth, uscite audio e sessione
utente funzionano meglio così. I container lo usano tramite `/run/user/<uid>`.
Ogni modulo è un progetto Docker Compose a sé: si avvia, si ferma e si aggiorna
da solo. In Portainer diventa uno stack.

## Requisiti

- Debian 12/13, Raspberry Pi OS (64 bit) o Ubuntu, senza interfaccia grafica. Su Raspberry Pi serve un modello con almeno 4 GB di RAM.
- Docker con il plugin compose (`curl -fsSL https://get.docker.com | sh`) e l'utente nel gruppo `docker`.
- Consigliato: [Tailscale](https://tailscale.com), per aprire il pannello dal telefono senza esporlo su Internet.

## Installazione

```bash
git clone https://github.com/clamzero/clubpi.git ~/clubpi
cd ~/clubpi
./clubpi.sh setup
```

`setup`:
1. installa e configura l'audio di base (chiede la password di sudo per i pacchetti);
2. crea `.env` da `.env.example` con il tuo utente, il fuso orario e la cartella delle clip (`~/clubpi-media/samples`);
3. costruisce le immagini e avvia i moduli scritti in `CLUBPI_MODULES` (di default tutti);
4. stampa l'indirizzo del pannello con il token.

Poi:
- `./clubpi.sh tailscale` pubblica nella tua tailnet il pannello (`:8443`), lo schermo remoto (`:8444`) e Music Assistant (`:9450`). Una porta già usata viene lasciata com'è;
- `./clubpi.sh plexamp-claim` collega Plexamp al tuo account (codice da <https://plex.tv/claim>), una volta sola.

Per scegliere i moduli modifica `CLUBPI_MODULES` in `.env` e lancia `./clubpi.sh up`.
Per non costruire le immagini sul Pi usa quelle pubblicate da GitHub Actions:
`CLUBPI_IMAGE_PREFIX=ghcr.io/clamzero/`.

### Con Portainer

1. Sul computer lancia una volta `host/setup-audio.sh` (audio di base).
2. Per ogni modulo: **Stacks → Add stack → Repository**, URL del repository, *Compose path* `modules/<modulo>/compose.yaml`.
3. In *Environment variables* metti le variabili di `.env.example` che vuoi cambiare. Di solito bastano `PUID`, `PGID` e `CLUBPI_CLIPS_DIR`.

Con *GitOps updates* Portainer aggiorna lo stack quando pubblichi una modifica.

### Comandi

| Comando | Effetto |
|---|---|
| `./clubpi.sh status` | audio di base, container e indirizzo del pannello |
| `./clubpi.sh up [modulo…]` | avvia o aggiorna i moduli |
| `./clubpi.sh down [modulo…]` | ferma i moduli (i dati restano nei volumi) |
| `./clubpi.sh build [modulo…]` | costruisce le immagini senza riavviare nulla |
| `./clubpi.sh update` | `git pull`, audio di base, `up` |
| `./clubpi.sh logs <modulo>` | log del modulo |

Dati: volumi `clubpi_config` (token, impostazioni, password VNC), `clubpi_chromium`
(login a Clubhouse), `plexamp_app`, `plexamp_data`, `music_assistant_data`. Le clip
restano nella cartella del computer `CLUBPI_CLIPS_DIR`. Togliere un modulo non
cancella i suoi dati.

## Primo accesso a Clubhouse

1. Apri il pannello (il token viene salvato nel browser) e vai in **Account**.
2. Scegli il paese, scrivi il numero e premi **Invia il numero e ricevi l'SMS**. Poi scrivi il codice e premi **Conferma il codice**. Il login resta nel volume `clubpi_chromium`.
3. Se Clubhouse cambia pagina e i campi non funzionano, usa **Mostra lo schermo di Clubhouse**: è la vera finestra di Chromium, da usare come sul telefono.
4. Per entrare in una stanza cercala in **Account → Stanza** o incolla il link, oppure da Clubhouse usa **Condividi → ClubPi** (vedi sotto).

Il pannello è in italiano e in inglese: parte nella lingua del telefono e si cambia in **Account → Lingua**.
Sul computer, `CLUBPI_LANG` in `.env` (`it` oppure `en`) sceglie la lingua di `./clubpi.sh` e dei log dei
container; `setup` la imposta dalla lingua del sistema.

## Musica

Nella scheda **Diretta**, il riquadro **Musica** ha una linguetta per sorgente.
Il pallino verde indica quella che suona, e quando ne parte una il pannello mostra la sua linguetta.

- **Plexamp**: scegli i brani dall'app Plexamp sul telefono (lettore **ClubPi**). Nel pannello trovi brano, ⏮ ⏯ ⏭, 🌙 **Sfuma e pausa**, casuale, ripetizione e volume.
- **Music Assistant**:
  - si usa dall'app o dall'interfaccia di Music Assistant (`http://<computer>:8095`);
  - al primo avvio crei l'utente e aggiungi i servizi musicali che vuoi (YouTube Music, Spotify, Tidal, Plex, radio…);
  - scegli il lettore **ClubPi** per far suonare la musica in ClubPi;
  - nelle impostazioni del lettore ClubPi puoi attivare **Spotify Connect** (ClubPi compare nell'app Spotify) e **AirPlay** (ClubPi compare su iPhone e Mac);
  - app per telefono: l'app ufficiale *Music Assistant* (Android in test pubblico su Google Play, iOS sull'App Store). Con l'opzione che fa usare i tasti del volume per il lettore scelto, i tasti del telefono regolano ClubPi;
  - il pannello mostra se il lettore suona e ne regola il volume.
- **Link**:
  - incolla un link (YouTube, YouTube Music, SoundCloud, Bandcamp, Mixcloud, Vimeo, radio in streaming, file audio, playlist) o scrivi cosa cercare: viene suonato il primo risultato di YouTube;
  - **＋ In coda** aggiunge alla coda, e la coda si può riordinare saltando a un brano o togliendolo;
  - da Android, in YouTube o in un'altra app, **Condividi → ClubPi** suona subito il link.

  Usa yt-dlp, che si aggiorna ricostruendo l'immagine (`./clubpi.sh build clubpi && ./clubpi.sh up clubpi`).

**Una sorgente alla volta** (attivo di default): quando parte una sorgente le altre
vanno in pausa. Music Assistant non si può mettere in pausa da ClubPi: se suona
e parte un'altra sorgente, il suo audio viene silenziato finché non lo fermi.

**🔊 Dove suona**: le uscite della musica, anche più di una insieme:
- **ClubPi (diretta)** è la stanza;
- poi le uscite del computer (USB, jack, HDMI), le casse Bluetooth collegate (**ᛒ Casse Bluetooth**) e i ricevitori **DLNA** della rete (**🔎 Cerca dispositivi**).

Per il DLNA ClubPi serve un flusso MP3 a 320 kb/s sulla porta `CLUBPI_STREAM_PORT`
(solo ai ricevitori scelti), che arriva con qualche secondo di ritardo.

## Diretta, clip e compressore

- **IN ONDA**: un solo pulsante apre (o chiude) insieme l'audio di ClubPi e il microfono dell'account in Clubhouse. La riga in alto dice perché non sei in onda. In **Controlli separati** ci sono i due comandi uno per uno: **Audio di ClubPi** (il cancello del microfono virtuale) e **Microfono dell'account in Clubhouse** (preme Mute/Unmute nella stanza).
- **Misuratori**: "Segnale nel mix" (quello che suona) e "Segnale verso la stanza" (dopo cancello, compressore e livello).
- **Compressore**: Spento, Solo limitatore, Leggero, Radio, Forte. Agisce su musica e clip prima della stanza.
- **Clip** (scheda 🎛):
  - un tocco fa partire la clip, un secondo tocco la ferma;
  - **⬆ Carica**;
  - in **✎ Modifica**: ordine, nome, volume, ripetizione, gruppo con colore, e 🔉 per decidere se la clip abbassa la musica;
  - **Musica sotto le clip** abbassa la musica in diretta mentre suona una clip.
- Se Clubhouse mostra un avviso ("Unable to unmute"…) compare in cima con **Chiudi l'avviso**.
- **Rientro automatico**: dopo un riavvio ClubPi rientra nell'ultima stanza (se lasciata da meno di `CLUBPI_REJOIN_HOURS` ore) e riapre il microfono se era aperto.

**App sul telefono (Android).** Dal pannello in Chrome: **Account → 📲 Installa ClubPi sul telefono**. Poi **Condividi → ClubPi**:
- da Clubhouse fa entrare l'account nella stanza;
- da YouTube o da altre app suona il link.

Su iPhone l'app si installa da Safari ma non riceve le condivisioni.

## API (Home Assistant, smartwatch)

Tutte le chiamate vogliono l'header `x-token: <token>` oppure `?token=<token>`.

| Chiamata | Effetto |
|---|---|
| `GET /api/status` | tutto lo stato in una richiesta |
| `POST /api/mic/toggle` · `POST /api/mic` `{"muted", "volume"}` | cancello e livello del microfono virtuale |
| `POST /api/room/mic` `{"muted": "toggle"}` | Mute/Unmute in Clubhouse (409 se non sei sul palco) |
| `GET /api/room` · `POST /api/room/join` `{"url"}` · `POST /api/room/leave` | stanza |
| `GET/POST /api/plexamp` `{"action": "playPause"}` | Plexamp: playPause, play, pause, skipNext, skipPrevious, stop, volume, seek, shuffle, repeat, fade |
| `GET /api/link` · `POST /api/link` `{"q", "append"}` · `POST /api/link/control` `{"action"}` | lettore da link: toggle, next, prev, stop, seek, volume, jump, remove, fade |
| `POST /api/music/settings` `{"exclusive": true}` | una sorgente alla volta |
| `GET/POST /api/outputs` · `GET/POST /api/bluetooth` | uscite della musica e casse Bluetooth |
| `GET/POST /api/dsp` `{"preset"}` | compressore |
| `GET/POST /api/mixer` | volumi del mix |
| `GET /api/clips` · `POST /api/samples/play` `{"file", "toggle"}` · `POST /api/samples/stop` | clip |
| `GET /healthz` | controllo di salute, senza token (lo usa Docker) |

Esempio per Home Assistant:

```yaml
rest_command:
  clubpi_mic_toggle:
    url: "http://127.0.0.1:8099/api/mic/toggle"
    method: POST
    headers:
      x-token: !secret clubpi_token
```

### Home Assistant via MQTT

Con un broker MQTT (per esempio l'add-on Mosquitto), ClubPi compare da solo in Home Assistant come dispositivo **ClubPi**. Aggiungi in `~/.config/clubpi/clubpi.env` (volume `clubpi_config`) e riavvia il container:

```bash
CLUBPI_MQTT_HOST=192.168.1.10   # broker
CLUBPI_MQTT_USER=clubpi         # se il broker chiede l'accesso
CLUBPI_MQTT_PASSWORD=...
```

Entità: in stanza, collegato alla stanza, sul palco, nome della stanza, in riproduzione, clip in riproduzione (sensori); **In onda** e **Abbassa la musica sotto le clip** (interruttori); volume del mix (numero); **Suona clip** (elenco delle clip) e **Ferma le clip** (pulsante). Lo stato è pubblicato su `clubpi/state` ogni 5 secondi, i comandi arrivano su `clubpi/cmd/<nome>`. Impostazioni facoltative: `CLUBPI_MQTT_PORT`, `CLUBPI_MQTT_TLS=1`, `CLUBPI_MQTT_PREFIX`, `CLUBPI_MQTT_DISCOVERY`.

## Manutenzione

- `./clubpi.sh status` e `./clubpi.sh logs clubpi`. Il container clubpi ha un controllo di salute: Portainer e `docker ps` lo mostrano `healthy` o `unhealthy`.
- Aggiornamenti: con le immagini di GHCR (`CLUBPI_IMAGE_PREFIX` impostato), `./clubpi.sh update` scarica le nuove (oppure **Pull and redeploy** in Portainer).
- Se "Segnale nel mix" si muove ma "Segnale verso la stanza" resta a zero con il cancello aperto, il compressore si è bloccato:
  ```bash
  systemctl --user restart clubpi-dsp clubpi-audio && docker restart clubpi plexamp clubpi-ma-player
  ```
- Disinstallare: `./clubpi.sh down`, poi `systemctl --user disable --now clubpi-dsp clubpi-audio`. I volumi Docker restano finché non li cancelli (`docker volume rm …`).

## Limiti e avvertenze

- ClubPi automatizza la versione web di Clubhouse. Clubhouse può cambiarla in qualsiasi momento, e l'automazione può non essere gradita dalle sue regole. Lo schermo remoto funziona comunque; login, Mute/Unmute e ingresso dai link dipendono dalla pagina.
- Trasmettere musica protetta da diritto d'autore in stanze pubbliche può violare le regole di Clubhouse e dei servizi musicali (Plex, Spotify, YouTube).
- Plexamp è un programma di Plex: non è incluso, il container lo scarica da plex.tv al primo avvio.
- Il collegamento di Music Assistant a YouTube Music non è ufficiale e può smettere di funzionare quando YouTube cambia qualcosa. Lo stesso vale per il lettore da link (yt-dlp): ricostruire l'immagine lo aggiorna.
- Chromium occupa circa 0,5–1 GB di RAM, Music Assistant circa 300 MB.

## Sicurezza

- Il pannello e noVNC ascoltano solo su `127.0.0.1`. Per aprirli dal telefono usa `tailscale serve` (`./clubpi.sh tailscale`) o un proxy con HTTPS; non pubblicarli direttamente su Internet.
- Chi ha il token del pannello controlla l'account Clubhouse collegato: trattalo come una password. Il token e la password di noVNC vengono generati al primo avvio e stanno nel volume `clubpi_config` (`clubpi.env`, `vnc.pass`). Per cambiare il token modifica `CLUBPI_TOKEN` in quel file e riavvia il container; se lo lasci vuoto ne viene creato uno nuovo. Il pannello non parte mai senza token.
- `.env` contiene solo impostazioni locali ed è escluso da git.

## Licenza

[MIT](LICENSE). ClubPi non è affiliato a Clubhouse, Plex o Music Assistant. Plexamp,
Chromium, noVNC, Music Assistant e gli altri programmi usati dai container hanno le
loro licenze e non sono inclusi in questo repository: vengono scaricati quando si
costruiscono le immagini o al primo avvio.
