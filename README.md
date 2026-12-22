<img src="clubpi/static/icon.svg" alt="" width="96" align="right">

# ClubPi

**English** · [Italiano](README.it.md)

ClubPi keeps a Clubhouse account always connected on a headless computer (for
example a Raspberry Pi) and lets you play music and clips into a room from a
control panel on your phone.

- **Clubhouse web** runs in Chromium on a virtual screen. Its microphone is a virtual audio device.
- **Music** comes from several sources, one at a time:
  - **Plexamp** (your Plex library);
  - **Music Assistant** (YouTube Music, Spotify, Tidal, Plex, radio, plus Spotify Connect and AirPlay);
  - **a link player** (YouTube, SoundCloud, Bandcamp, Mixcloud, radio, audio files).
- **Clips** (applause, jingles, sound effects) start from pads in the panel.
- **The same music** can also play on Bluetooth speakers, DLNA receivers and the computer's own audio outputs.

```
 Plexamp ───────────┐
 Music Assistant ───┼─► "clubmusic" ─┬─► copy ─► "clubmix" ─► compressor ─► "clubmic" ─► Chromium (Clubhouse)
 link player ───────┘                ├─► Bluetooth speaker / sound card          ▲
                                     └─► DLNA receivers (MP3 over the network)   │
 clips ──────────────────────────────────────────────► "clubmix" ────────────────┘
 Web panel :8099 ── (tailscale serve / proxy) ── phone, Home Assistant, smartwatch
 Virtual screen ── noVNC :6080 ── remote screen in the browser
```

The panel is available in English and Italian (see [Language](#language)).

## How it is built

| Part | Where it runs | What it does |
|---|---|---|
| **Base audio** (`host/`) | on the computer, as user services | PipeWire, compressor/limiter (`clubpi-dsp`), virtual devices `clubmix`, `clubmic`, `clubout`, `clubmusic` (`clubpi-audio`) |
| **clubpi** (`modules/clubpi`) | container | Chromium with Clubhouse, the panel, noVNC, link player, music outputs |
| **plexamp** (`modules/plexamp`) | container, optional | headless Plexamp (needs a Plex account with Plex Pass) |
| **music-assistant** (`modules/music-assistant`) | container, optional | the Music Assistant server (official image). Not needed if you already run it, for example in Home Assistant |
| **ma-player** (`modules/ma-player`) | container, optional | the "ClubPi" player that Music Assistant uses to play into ClubPi (a Sendspin client, Music Assistant's native protocol) |

Base audio stays outside Docker because Bluetooth, audio outputs and the user
session work better that way. The containers use it through `/run/user/<uid>`.
Each module is a separate Docker Compose project: it starts, stops and updates on
its own. In Portainer it becomes a stack.

## Requirements

- Debian 12/13, Raspberry Pi OS (64-bit) or Ubuntu, without a desktop. On a Raspberry Pi you need a model with at least 4 GB of RAM.
- Docker with the compose plugin (`curl -fsSL https://get.docker.com | sh`) and your user in the `docker` group.
- Recommended: [Tailscale](https://tailscale.com), to open the panel from your phone without exposing it to the Internet.

## Installation

```bash
git clone https://github.com/clamzero/clubpi.git ~/clubpi
cd ~/clubpi
./clubpi.sh setup
```

`setup`:
1. installs and configures the base audio (asks for your sudo password for packages);
2. creates `.env` from `.env.example` with your user, time zone and clips folder (`~/clubpi-media/samples`);
3. builds the images and starts the modules listed in `CLUBPI_MODULES` (all of them by default);
4. prints the panel address with its token.

Then:
- `./clubpi.sh tailscale` publishes the panel (`:8443`), the remote screen (`:8444`) and Music Assistant (`:9450`) on your tailnet. A port already in use is left alone;
- `./clubpi.sh plexamp-claim` links Plexamp to your account (code from <https://plex.tv/claim>), once.

To choose the modules, edit `CLUBPI_MODULES` in `.env` and run `./clubpi.sh up`.
To avoid building the images on the Pi, use the ones published by GitHub Actions:
`CLUBPI_IMAGE_PREFIX=ghcr.io/clamzero/`.

`./clubpi.sh` messages and container logs follow `CLUBPI_LANG` in `.env` (`en` or
`it`); `setup` sets it from the system language. The comments in `.env.example`
are in both languages.

### With Portainer

1. On the computer, run `host/setup-audio.sh` once (base audio).
2. For each module: **Stacks → Add stack → Repository**, the repository URL, *Compose path* `modules/<module>/compose.yaml`.
3. In *Environment variables* set the variables from `.env.example` that you want to change. Usually `PUID`, `PGID` and `CLUBPI_CLIPS_DIR` are enough.

With *GitOps updates* Portainer updates the stack when you push a change.

### Commands

| Command | Effect |
|---|---|
| `./clubpi.sh status` | base audio, containers and panel address |
| `./clubpi.sh up [module…]` | starts or updates modules |
| `./clubpi.sh down [module…]` | stops modules (data stays in the volumes) |
| `./clubpi.sh build [module…]` | builds the images without restarting anything |
| `./clubpi.sh update` | `git pull`, base audio, `up` |
| `./clubpi.sh logs <module>` | module logs |

Data: volumes `clubpi_config` (token, settings, VNC password), `clubpi_chromium`
(Clubhouse login), `plexamp_app`, `plexamp_data`, `music_assistant_data`. Clips
stay in the computer folder `CLUBPI_CLIPS_DIR`. Removing a module does not delete
its data.

## First Clubhouse sign-in

1. Open the panel (the token is saved in the browser) and go to **Account**.
2. Pick the country, type the number and tap **Send the number and get the SMS**. Then type the code and tap **Confirm the code**. The login is kept in the `clubpi_chromium` volume.
3. If Clubhouse changes its page and the fields stop working, use **Show the Clubhouse screen**: it is the real Chromium window, to use as you would on a phone.
4. To join a room, search for it in **Account → Room** or paste its link, or use **Share → ClubPi** from Clubhouse (see below).

## Language

The panel starts in your phone's language (Italian if the phone is set to
Italian, English otherwise). To change it: **Account → Language**. The choice is
saved in the browser. Error messages from ClubPi are translated too; messages
that come from Clubhouse itself are shown as Clubhouse writes them.

On the computer, `CLUBPI_LANG` in `.env` (`en` or `it`) sets the language of
`./clubpi.sh` and of the container logs. Raw API messages (for Home Assistant and
other clients) and the comments in the code are in Italian.

## Music

In the **Live** tab, the **Music** card has one tab per source.
The green dot shows the one that is playing, and when a source starts the panel switches to its tab.

- **Plexamp**: pick tracks in the Plexamp app on your phone (player **ClubPi**). The panel shows the track, ⏮ ⏯ ⏭, 🌙 **Fade and pause**, shuffle, repeat and volume.
- **Music Assistant**:
  - use it from the Music Assistant app or web interface (`http://<computer>:8095`);
  - on first start, create the user and add the music services you want (YouTube Music, Spotify, Tidal, Plex, radio…);
  - choose the **ClubPi** player to play music into ClubPi;
  - in the ClubPi player settings you can enable **Spotify Connect** (ClubPi shows up in the Spotify app) and **AirPlay** (ClubPi shows up on iPhone and Mac);
  - phone app: the official *Music Assistant* app (Android in open testing on Google Play, iOS on the App Store). With the option that makes the volume keys control the selected player, your phone's keys control ClubPi;
  - the panel shows whether the player is playing and sets its volume.
- **Link**:
  - paste a link (YouTube, YouTube Music, SoundCloud, Bandcamp, Mixcloud, Vimeo, radio streams, audio files, playlists) or type what to search: the first YouTube result is played;
  - **＋ Queue** adds to the queue, and you can jump to a track in the queue or remove it;
  - on Android, from YouTube or another app, **Share → ClubPi** plays the link right away.

  It uses yt-dlp, which is updated by rebuilding the image (`./clubpi.sh build clubpi && ./clubpi.sh up clubpi`).

**One source at a time** (on by default): when a source starts, the others pause.
Music Assistant cannot be paused from ClubPi: if it is playing and another source
starts, its audio is muted until you stop it.

**🔊 Where it plays**: the music outputs, several at once if you like:
- **ClubPi (live)** is the room;
- then the computer's outputs (USB, jack, HDMI), connected Bluetooth speakers (**ᛒ Bluetooth speakers**) and **DLNA** receivers on the network (**🔎 Find devices**).

For DLNA, ClubPi serves a 320 kb/s MP3 stream on port `CLUBPI_STREAM_PORT` (only
to the selected receivers), which arrives a few seconds late.

## Live, clips and compressor

- **ON AIR**: one button opens (or closes) both ClubPi's audio and the account's microphone in Clubhouse. The line at the top says why you are not on air. **Separate controls** has the two controls one by one: **ClubPi audio** (the gate of the virtual microphone) and **The account's microphone in Clubhouse** (presses Mute/Unmute in the room).
- **Meters**: "Signal in the mix" (what is playing) and "Signal to the room" (after gate, compressor and level).
- **Compressor**: Off, Limiter only, Light, Radio, Strong. It acts on music and clips before the room.
- **Clips** (🎛 tab):
  - one tap starts a clip, a second tap stops it;
  - **⬆ Upload**;
  - in **✎ Edit**: order, name, volume, repeat, group with colour, and 🔉 to decide whether the clip lowers the music;
  - **Music under clips** lowers the live music while a clip plays.
- If Clubhouse shows a warning ("Unable to unmute"…) it appears at the top with **Dismiss**.
- **Automatic rejoin**: after a restart ClubPi rejoins the last room (if it left less than `CLUBPI_REJOIN_HOURS` hours ago) and reopens the microphone if it was open.

**Phone app (Android).** From the panel in Chrome: **Account → 📲 Install ClubPi on your phone**. Then **Share → ClubPi**:
- from Clubhouse, it makes the account join the room;
- from YouTube or other apps, it plays the link.

On iPhone the app can be installed from Safari but it cannot receive shares.

## API (Home Assistant, smartwatch)

Every call needs the header `x-token: <token>` or `?token=<token>`. API messages are in Italian.

| Call | Effect |
|---|---|
| `GET /api/status` | the whole state in one request |
| `POST /api/mic/toggle` · `POST /api/mic` `{"muted", "volume"}` | gate and level of the virtual microphone |
| `POST /api/room/mic` `{"muted": "toggle"}` | Mute/Unmute in Clubhouse (409 if you are not on stage) |
| `GET /api/room` · `POST /api/room/join` `{"url"}` · `POST /api/room/leave` | room |
| `GET/POST /api/plexamp` `{"action": "playPause"}` | Plexamp: playPause, play, pause, skipNext, skipPrevious, stop, volume, seek, shuffle, repeat, fade |
| `GET /api/link` · `POST /api/link` `{"q", "append"}` · `POST /api/link/control` `{"action"}` | link player: toggle, next, prev, stop, seek, volume, jump, remove, fade |
| `POST /api/music/settings` `{"exclusive": true}` | one source at a time |
| `GET/POST /api/outputs` · `GET/POST /api/bluetooth` | music outputs and Bluetooth speakers |
| `GET/POST /api/dsp` `{"preset"}` | compressor |
| `GET/POST /api/mixer` | mix volumes |
| `GET /api/clips` · `POST /api/samples/play` `{"file", "toggle"}` · `POST /api/samples/stop` | clips |
| `GET /healthz` | health check, no token (used by Docker) |

Home Assistant example:

```yaml
rest_command:
  clubpi_mic_toggle:
    url: "http://127.0.0.1:8099/api/mic/toggle"
    method: POST
    headers:
      x-token: !secret clubpi_token
```

### Home Assistant over MQTT

With an MQTT broker (for example the Mosquitto add-on), ClubPi shows up in Home Assistant by itself as a **ClubPi** device. Add to `~/.config/clubpi/clubpi.env` (volume `clubpi_config`) and restart the container:

```bash
CLUBPI_MQTT_HOST=192.168.1.10   # broker
CLUBPI_MQTT_USER=clubpi         # if the broker needs a login
CLUBPI_MQTT_PASSWORD=...
```

Entities: in a room, connected to the room, on stage, room name, now playing, clips playing (sensors); **On air** and **Lower music under clips** (switches); mix volume (number); **Play clip** (list of clips) and **Stop clips** (button). State is published on `clubpi/state` every 5 seconds, commands are received on `clubpi/cmd/<name>`. Optional settings: `CLUBPI_MQTT_PORT`, `CLUBPI_MQTT_TLS=1`, `CLUBPI_MQTT_PREFIX`, `CLUBPI_MQTT_DISCOVERY`.

## Maintenance

- `./clubpi.sh status` and `./clubpi.sh logs clubpi`. The clubpi container has a health check: Portainer and `docker ps` show it as `healthy` or `unhealthy`.
- Updates: with the images from GHCR (`CLUBPI_IMAGE_PREFIX` set), `./clubpi.sh update` downloads the new ones (or **Pull and redeploy** in Portainer).
- If "Signal in the mix" moves but "Signal to the room" stays at zero with the gate open, the compressor is stuck:
  ```bash
  systemctl --user restart clubpi-dsp clubpi-audio && docker restart clubpi plexamp clubpi-ma-player
  ```
- Uninstall: `./clubpi.sh down`, then `systemctl --user disable --now clubpi-dsp clubpi-audio`. The Docker volumes stay until you delete them (`docker volume rm …`).

## Limits and caveats

- ClubPi automates the web version of Clubhouse. Clubhouse can change it at any time, and automation may not be welcome under its rules. The remote screen always works; sign-in, Mute/Unmute and joining from links depend on the page.
- Streaming copyrighted music into public rooms may break the rules of Clubhouse and of the music services (Plex, Spotify, YouTube).
- Plexamp is a Plex program: it is not included, the container downloads it from plex.tv on first start.
- Music Assistant's YouTube Music integration is unofficial and may stop working when YouTube changes something. The same goes for the link player (yt-dlp): rebuilding the image updates it.
- Chromium uses about 0.5–1 GB of RAM, Music Assistant about 300 MB.

## Security

- The panel and noVNC listen only on `127.0.0.1`. To open them from your phone use `tailscale serve` (`./clubpi.sh tailscale`) or a proxy with HTTPS; do not publish them directly on the Internet.
- Whoever has the panel token controls the connected Clubhouse account: treat it like a password. The token and the noVNC password are generated on first start and live in the `clubpi_config` volume (`clubpi.env`, `vnc.pass`). To change the token, edit `CLUBPI_TOKEN` in that file and restart the container; if you leave it empty, a new one is created. The panel never starts without a token.
- `.env` only holds local settings and is excluded from git.

## License

[MIT](LICENSE). ClubPi is not affiliated with Clubhouse, Plex or Music Assistant.
Plexamp, Chromium, noVNC, Music Assistant and the other programs used by the
containers have their own licences and are not included in this repository: they
are downloaded when the images are built or on first start.
