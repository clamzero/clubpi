"""ClubPi - controllo remoto di Clubhouse web su un Raspberry Pi headless.

Chromium (pilotato da Playwright) gira su un display virtuale Xvfb e usa come
microfono la sorgente virtuale PipeWire "clubmic", alimentata dal sink "clubmix"
in cui suonano la musica e le clip. La musica (Plexamp, Music Assistant, lettore
da link) suona sul sink comune "clubmusic" e ClubPi la copia verso le uscite scelte.
"""
import asyncio
import hmac
import json
import math
import os
import re
import shutil
import subprocess
import time
import urllib.request
import xml.etree.ElementTree as ET
from array import array
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from playwright.async_api import async_playwright

from . import ha_mqtt

# ---------------------------------------------------------------- config
HOME = Path.home()
CFG = {
    "token": os.environ.get("CLUBPI_TOKEN", ""),
    "start_url": os.environ.get("CLUBPI_START_URL", "https://www.clubhouse.com/signin"),
    "profile": Path(os.environ.get("CLUBPI_PROFILE", HOME / ".local/share/clubpi/chromium")),
    "samples_dir": Path(os.environ.get("CLUBPI_SAMPLES_DIR", HOME / "clubpi-media/samples")),
    "chromium": os.environ.get("CLUBPI_CHROMIUM", shutil.which("chromium") or "/usr/bin/chromium"),
    "viewport_w": int(os.environ.get("CLUBPI_VIEWPORT_W", "500")),
    "viewport_h": int(os.environ.get("CLUBPI_VIEWPORT_H", "900")),
    "eco": os.environ.get("CLUBPI_ECO", "1") != "0",
    "plexamp": os.environ.get("CLUBPI_PLEXAMP_URL", "http://127.0.0.1:32500"),
    "state_file": Path(os.environ.get("CLUBPI_STATE", HOME / ".config/clubpi/state.json")),
    # Dopo un riavvio rientra nell'ultima stanza (se lasciata da meno di N ore).
    "rejoin_hours": float(os.environ.get("CLUBPI_REJOIN_HOURS", "6")),
}
# Senza token chiunque raggiunga il pannello controllerebbe l'account: meglio non partire.
if CFG["token"].strip() in ("", "CHANGE_ME", "CAMBIAMI"):
    raise SystemExit("ClubPi: CLUBPI_TOKEN mancante o non impostato in clubpi.env, non parto / "
                     "CLUBPI_TOKEN is missing or not set in clubpi.env, refusing to start")
MIX_SINK, MIC_SOURCE, OUT_SINK = "clubmix", "clubmic", "clubout"
MUSIC_SINK = os.environ.get("CLUBPI_MUSIC_SINK", "clubmusic")
COPY_APPS = ("ClubPi-Musica", "ClubPi-Plexamp")   # copie della musica verso le uscite
MA = {
    "url": os.environ.get("CLUBPI_MA_URL", "http://127.0.0.1:8095").rstrip("/"),
    "public": os.environ.get("CLUBPI_MA_PUBLIC_URL", "").rstrip("/"),
    "player": os.environ.get("CLUBPI_MA_PLAYER", "ClubPi"),
}
MPV_SOCK = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "clubpi-mpv.sock"
AUDIO_EXT = {".mp3", ".flac", ".ogg", ".opus", ".wav", ".m4a", ".aac"}

# Disattiva i filtri per la voce (eco, rumore, guadagno automatico) che
# rovinano la musica, e chiede lo stereo.
GUM_PATCH = """
(() => {
  const md = navigator.mediaDevices;
  if (!md || !md.getUserMedia || md.__clubpi) return;
  const orig = md.getUserMedia.bind(md);
  md.getUserMedia = (c) => {
    if (c && c.audio) {
      const a = typeof c.audio === 'object' ? c.audio : {};
      c = Object.assign({}, c, { audio: Object.assign({}, a, {
        echoCancellation: false, noiseSuppression: false,
        autoGainControl: false, channelCount: 2 }) });
    }
    return orig(c).then(s => { (window.__clubpi_tracks ||= []).push(...s.getAudioTracks()); return s; });
  };
  md.__clubpi = true;
  // Tiene traccia delle connessioni WebRTC per la diagnostica (/api/debug/audio).
  const O = window.RTCPeerConnection;
  if (O && !O.__clubpi) {
    class P extends O { constructor(...a) { super(...a); (window.__clubpi_pcs ||= []).push(this); } }
    P.__clubpi = true;
    window.RTCPeerConnection = P;
  }
})();
"""

# Risparmio CPU: Clubhouse tiene animazioni CSS infinite che fanno ricalcolare stili e
# impaginazione a ogni fotogramma (circa 1 core del Pi sempre occupato). Le animazioni
# diventano un solo passaggio istantaneo e le transizioni durano 1 ms: gli eventi di fine
# animazione arrivano comunque, quindi finestre e menu continuano a funzionare.
ECO_CSS = ("*,*::before,*::after{animation-duration:1ms!important;animation-delay:0s!important;"
           "animation-iteration-count:1!important;transition-duration:1ms!important;"
           "transition-delay:0s!important;scroll-behavior:auto!important}")
ECO_JS = """
(() => {
  if (window.__clubpi_eco_off) return;
  const add = () => {
    if (document.getElementById('__clubpi_eco')) return;
    const st = document.createElement('style'); st.id = '__clubpi_eco';
    st.textContent = %s;
    (document.head || document.documentElement).appendChild(st);
  };
  if (document.documentElement) add(); else document.addEventListener('DOMContentLoaded', add);
  document.addEventListener('DOMContentLoaded', add);
})();
""" % json.dumps(ECO_CSS)

ANIM_JS = """
() => (document.getAnimations ? document.getAnimations() : []).filter(a => a.playState === 'running').slice(0, 30).map(a => {
  const t = a.effect && a.effect.target, e = t && (t.nodeType === 1 ? t : t.parentElement);
  return {name: a.animationName || a.transitionProperty || a.constructor.name,
          el: e ? (e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\\s+/).slice(0, 3).join('.') : '')) : null,
          iter: a.effect && a.effect.getTiming ? a.effect.getTiming().iterations : null};
})
"""

AUDIO_STATS_JS = """
async () => {
  const tracks = (window.__clubpi_tracks || []).map(t => ({
    label: t.label, state: t.readyState, enabled: t.enabled, muted: t.muted,
    settings: t.getSettings() }));
  const pcs = (window.__clubpi_pcs || []).filter(p => p.connectionState !== 'closed');
  const out = [];
  for (const pc of pcs) {
    const st = await pc.getStats();
    st.forEach(r => {
      if (r.type === 'outbound-rtp' && r.kind === 'audio')
        out.push({type: 'out', bytesSent: r.bytesSent, packetsSent: r.packetsSent});
      if (r.type === 'media-source' && r.kind === 'audio')
        out.push({type: 'src', audioLevel: r.audioLevel, energy: r.totalAudioEnergy});
    });
  }
  return {tracks, pcs: pcs.length, stats: out};
}
"""


# ---------------------------------------------------------------- helpers
def pactl(*args: str) -> str:
    r = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=5)
    if r.returncode != 0:
        raise HTTPException(500, f"pactl: {r.stderr.strip()}")
    return r.stdout.strip()


def safe_child(base: Path, rel: str) -> Path:
    p = (base / rel).resolve()
    if base.resolve() not in p.parents and p != base.resolve():
        raise HTTPException(400, "percorso non valido")
    if not p.exists():
        raise HTTPException(404, "file non trovato")
    return p


def list_audio(base: Path) -> list[str]:
    if not base.exists():
        return []
    out = [str(p.relative_to(base)) for p in base.rglob("*")
           if p.is_file() and p.suffix.lower() in AUDIO_EXT]
    return sorted(out, key=str.lower)


class Mpv:
    """Lettore da link: mpv in modalità idle (con yt-dlp), controllato via socket IPC JSON.
    Suona sul sink della musica, come Plexamp e Music Assistant."""

    def __init__(self):
        self.proc = None

    def start(self):
        MPV_SOCK.unlink(missing_ok=True)
        self.proc = subprocess.Popen([
            "mpv", "--idle=yes", "--no-video", "--no-terminal", "--ao=pulse",
            f"--input-ipc-server={MPV_SOCK}", f"--audio-device=pulse/{MUSIC_SINK}",
            "--audio-client-name=ClubPi Link",
            "--volume=80", "--keep-open=no", "--loop-playlist=no",
            "--ytdl=yes", "--ytdl-format=bestaudio/best",
            f"--script-opts=ytdl_hook-ytdl_path={shutil.which('yt-dlp') or 'yt-dlp'}",
            "--cache=yes", "--demuxer-max-bytes=32MiB",
        ])

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        if self.proc:
            self.proc.terminate()

    async def request(self, commands: list[list]) -> list:
        """Più comandi su una sola connessione; le risposte tornano nell'ordine dei comandi."""
        # Parte solo al primo uso.
        if not self.running:
            self.start()
        for _ in range(20):
            if MPV_SOCK.exists():
                break
            await asyncio.sleep(0.1)
        try:
            reader, writer = await asyncio.open_unix_connection(str(MPV_SOCK))
        except OSError:
            raise HTTPException(503, "mpv non disponibile")
        out, left = [None] * len(commands), len(commands)
        try:
            for i, c in enumerate(commands):
                writer.write((json.dumps({"command": list(c), "request_id": i}) + "\n").encode())
            await writer.drain()
            while left:
                line = await asyncio.wait_for(reader.readline(), 3)
                if not line:
                    break
                msg = json.loads(line)
                i = msg.get("request_id")
                if "event" in msg or not isinstance(i, int) or not 0 <= i < len(out):
                    continue
                out[i] = msg.get("data")
                left -= 1
        finally:
            # Chiusa sempre, anche se mpv non risponde in tempo: niente connessioni appese.
            writer.close()
        return out

    async def cmd(self, *command):
        return (await self.request([command]))[0]

    async def get_many(self, props) -> dict:
        if not self.running:
            return dict.fromkeys(props)
        try:
            vals = await self.request([("get_property", p) for p in props])
        except Exception:
            vals = [None] * len(props)
        return dict(zip(props, vals))

    async def get(self, prop):
        return (await self.get_many([prop]))[prop]


class Browser:
    def __init__(self):
        self.pw = self.ctx = self.page = None
        self.lock = asyncio.Lock()
        self._plock = asyncio.Lock()
        self.off = False          # spento dal pannello: il profilo (login compreso) resta su disco

    async def start(self):
        CFG["profile"].mkdir(parents=True, exist_ok=True)
        self.pw = await async_playwright().start()
        env = dict(os.environ, PULSE_SOURCE=MIC_SOURCE, PULSE_SINK=OUT_SINK)
        self.ctx = await self.pw.chromium.launch_persistent_context(
            str(CFG["profile"]),
            executable_path=CFG["chromium"],
            headless=False,
            env=env,
            # La pagina prende la misura della finestra (niente viewport fisso): se una
            # barra di Chromium restasse visibile, la pagina si adatta invece di uscire
            # dallo schermo (era il motivo dello schermo "tagliato" in basso).
            no_viewport=True,
            reduced_motion="reduce" if CFG["eco"] else "no-preference",
            # --kiosk da solo non basta più: la finestra va anche a schermo intero (sotto).
            args=["--use-fake-ui-for-media-stream",
                  "--autoplay-policy=no-user-gesture-required",
                  "--disable-dev-shm-usage", "--no-first-run",
                  "--kiosk", "--window-position=0,0",
                  f"--window-size={CFG['viewport_w']},{CFG['viewport_h']}"],
            ignore_default_args=["--mute-audio"],
        )
        await self.ctx.grant_permissions(["microphone"], origin="https://www.clubhouse.com")
        await self.ctx.add_init_script(GUM_PATCH)
        if CFG["eco"]:
            await self.ctx.add_init_script(ECO_JS)
        self.page = self.ctx.pages[0] if self.ctx.pages else await self.ctx.new_page()
        await self.fullscreen()
        if self.page.url in ("about:blank", ""):
            await self.page.goto(CFG["start_url"])

    async def fullscreen(self):
        """Finestra a schermo intero (niente schede e barra degli indirizzi): lo schermo
        virtuale mostra solo la pagina, intera."""
        try:
            cdp = await self.ctx.new_cdp_session(self.page)
            w = await cdp.send("Browser.getWindowForTarget")
            await cdp.send("Browser.setWindowBounds",
                           {"windowId": w["windowId"], "bounds": {"windowState": "fullscreen"}})
            await cdp.detach()
        except Exception as e:
            print(f"ClubPi: schermo intero non riuscito ({e})", flush=True)

    async def stop(self):
        if self.ctx:
            try:
                await self.ctx.close()
            except Exception:
                pass
        if self.pw:
            try:
                await self.pw.stop()
            except Exception:
                pass
        self.pw = self.ctx = self.page = None

    async def power(self, on: bool):
        """Spegne o riaccende Chromium. Il profilo resta su disco: riacceso, è già collegato."""
        async with self._plock:   # due richieste insieme non devono avviarlo due volte
            if on and self.ctx is None:
                await self.start()
                print("ClubPi: Chromium acceso", flush=True)
            elif not on and self.ctx is not None:
                await self.stop()
                print("ClubPi: Chromium spento", flush=True)
            self.off = not on
            save_state(browser_off=self.off)

    async def ensure_page(self):
        # Chromium spento: lo riaccende chi ne ha bisogno (entrare in una stanza, cercare,
        # lo schermo, l'accesso). Stato e controllo periodico invece non lo svegliano.
        if self.ctx is None:
            await self.power(True)
        if self.page is None or self.page.is_closed():
            self.page = self.ctx.pages[-1] if self.ctx.pages else await self.ctx.new_page()
            await self.fullscreen()
        return self.page


class Meter:
    """Livello di picco di una sorgente PipeWire, letto con parec a 8 kHz mono (costa pochissimo)."""

    def __init__(self, device: str):
        self.device, self.peak, self.task = device, 0.0, None

    def start(self):
        self.task = asyncio.create_task(self.run())

    async def run(self):
        while True:
            proc = None
            try:
                proc = await asyncio.create_subprocess_exec(
                    "parec", f"--device={self.device}", "--rate=8000", "--channels=1",
                    "--format=s16le", "--latency-msec=60",
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                while True:
                    data = await proc.stdout.readexactly(800)  # 50 ms
                    a = array("h")
                    a.frombytes(data)
                    p = max(max(a), -min(a)) / 32768
                    self.peak = max(p, self.peak * 0.7)
            except asyncio.CancelledError:
                if proc and proc.returncode is None:
                    proc.kill()
                raise
            except (asyncio.IncompleteReadError, OSError, ValueError):
                pass
            if proc and proc.returncode is None:
                proc.kill()
            self.peak = 0.0
            await asyncio.sleep(3)

    @property
    def pct(self) -> int:
        """0-100 su scala in dB (da -60 dBFS a 0)."""
        if self.peak <= 0.001:
            return 0
        return max(0, min(100, round((20 * math.log10(self.peak) + 60) / 60 * 100)))


mpv, browser = Mpv(), Browser()
meters = {"mix": Meter(f"{MIX_SINK}.monitor"), "out": Meter(MIC_SOURCE)}
STARTED = time.time()


# ---------------------------------------------------------------- stato persistente
# Letto molte volte al secondo: sta in memoria. Solo ClubPi lo scrive, quindi lo si
# legge dal disco una volta sola (all'avvio) e poi lo si tiene aggiornato da qui.
_state: dict = {"data": None}


def load_state() -> dict:
    if _state["data"] is None:
        try:
            _state["data"] = json.loads(CFG["state_file"].read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _state["data"] = {}
    return json.loads(json.dumps(_state["data"]))   # copia: chi la modifica non tocca la cache


def save_state(**kw) -> None:
    st = load_state()
    st.update(kw)
    _state["data"] = st
    try:
        CFG["state_file"].parent.mkdir(parents=True, exist_ok=True)
        tmp = CFG["state_file"].with_suffix(".tmp")
        tmp.write_text(json.dumps(st), encoding="utf-8")
        tmp.replace(CFG["state_file"])
    except OSError:
        pass


@asynccontextmanager
async def lifespan(_app):
    try:
        CFG["samples_dir"].mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"ClubPi: cartella {CFG['samples_dir']} non disponibile ({e})", flush=True)
    await asyncio.to_thread(restore_audio)
    if load_state().get("browser_off"):
        browser.off = True
        print("ClubPi: Chromium resta spento (spento dal pannello)", flush=True)
    else:
        await browser.start()
    for m in meters.values():
        m.start()
    watch = asyncio.create_task(room_watch())
    duck = asyncio.create_task(duck_loop())
    outs = asyncio.create_task(outputs_loop())
    streamer = asyncio.create_task(stream_server())
    sources = asyncio.create_task(sources_loop())
    mqtt = ha_mqtt.start(asyncio.get_running_loop(), MQTT_HOOKS)
    yield
    if mqtt:
        mqtt.stop()
    sources.cancel()
    watch.cancel()
    duck.cancel()
    outs.cancel()
    streamer.cancel()
    for m in meters.values():
        m.task.cancel()
    await browser.stop()
    mpv.stop()


app = FastAPI(lifespan=lifespan, title="ClubPi")


class InvalidateOnChange:
    """Dopo ogni comando (richiesta non GET alle API) lo stato in cache va riletto,
    così il pannello non mostra per un attimo lo stato di prima."""

    def __init__(self, asgi):
        self.asgi = asgi

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] != "GET" and scope["path"].startswith("/api/"):
            try:
                await self.asgi(scope, receive, send)
            finally:
                invalidate_snapshots()
        else:
            await self.asgi(scope, receive, send)


app.add_middleware(InvalidateOnChange)


def auth(request: Request):
    given = request.headers.get("x-token") or request.query_params.get("token") or ""
    if not hmac.compare_digest(given.encode(), CFG["token"].encode()):
        raise HTTPException(401, "token mancante o errato")


api = Depends(auth)


# ---------------------------------------------------------------- UI
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/healthz")
async def healthz():
    """Per il controllo di salute di Docker: risponde se il server è vivo. Senza token
    e senza dati (non dice niente dell'account)."""
    return {"ok": True}


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/share")
async def share_target():
    """Destinazione di "Condividi" (app installata): la pagina legge il link ed entra."""
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/sw.js")
async def service_worker():
    # Servito dalla radice perché il suo campo d'azione sia tutto il pannello.
    return FileResponse(STATIC / "sw.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-cache"})


MANIFEST_EN = {"description": "ClubPi control panel (Clubhouse, remotely)",
               "shortcuts": {"Clip": "Clips", "Account e stanza": "Account and room"}}


@app.get("/manifest.webmanifest")
async def manifest(request: Request):
    """In italiano se il browser preferisce l'italiano, altrimenti in inglese."""
    m = json.loads((STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))
    langs = request.headers.get("accept-language", "").lower()
    if not langs.lstrip().startswith("it"):
        m["lang"] = "en"
        m["description"] = MANIFEST_EN["description"]
        for s in m.get("shortcuts", []):
            s["name"] = MANIFEST_EN["shortcuts"].get(s["name"], s["name"])
    return JSONResponse(m, media_type="application/manifest+json")


# ---------------------------------------------------------------- stato
def mic_info() -> tuple[bool, int | None]:
    src = next((s for s in pactl_json("list", "sources") if s["name"] == MIC_SOURCE), None)
    if not src:
        return False, None
    return bool(src.get("mute")), vol_pct(src.get("volume", {}))


class Snapshot:
    """Risultato di una funzione lenta, condiviso per max_age secondi: con più pannelli
    aperti (e il controllo delle sorgenti) il lavoro si fa una volta sola. Richieste
    contemporanee aspettano la stessa lettura invece di farne una ciascuna."""

    def __init__(self, fn, max_age: float):
        self.fn, self.max_age = fn, max_age
        self.data, self.at, self.gen, self.task = None, 0.0, 0, None

    def invalidate(self):
        self.at = 0.0
        self.gen += 1

    async def _take(self):
        gen = self.gen
        data = await self.fn()
        # Se nel frattempo è arrivato un comando, questa lettura è già vecchia.
        self.data, self.at = data, (time.monotonic() if gen == self.gen else 0.0)
        return data

    async def get(self, max_age: float | None = None, fresh: bool = False):
        age = self.max_age if max_age is None else max_age
        if not fresh and self.data is not None and time.monotonic() - self.at < age:
            return self.data
        if fresh or self.task is None or self.task.done():
            self.task = asyncio.create_task(self._take())
        return await asyncio.shield(self.task)


async def _audio_snapshot() -> dict:
    """Microfono, flussi audio, Plexamp e lettore da link: quello che serve sia al
    pannello sia al controllo delle sorgenti."""
    (muted, vol), streams, px, lk = await asyncio.gather(
        asyncio.to_thread(mic_info), asyncio.to_thread(audio_streams), plexamp_poll(), link_status())
    return {"mic_muted": muted, "mic_volume": vol, "streams": streams, "px": px, "link": lk}


ROOM_OFF = {"in_room": False, "on_stage": False, "mic": None, "channel": None, "title": None,
            "url": None, "alert": None, "connected": False, "link": None}


async def _room_snapshot() -> dict:
    page = None if browser.ctx is None else await browser.ensure_page()
    return {"browser": page is not None, "page_url": page.url if page else None,
            "room": await room_state(page) if page else ROOM_OFF}


audio_snap = Snapshot(_audio_snapshot, 1.0)
room_snap = Snapshot(_room_snapshot, 1.0)


def invalidate_snapshots() -> None:
    audio_snap.invalidate()
    room_snap.invalidate()


@app.get("/api/status", dependencies=[api])
async def status(fresh: bool = False):
    """Tutto quello che serve al pannello in una sola richiesta."""
    a, r = await asyncio.gather(audio_snap.get(fresh=fresh), room_snap.get(fresh=fresh))
    streams, room = a["streams"], r["room"]
    return {
        "browser": r["browser"],
        "mic_muted": a["mic_muted"],
        "mic_volume": a["mic_volume"],
        "page_url": r["page_url"],
        "room_mic": room["mic"],
        "room": room,
        "plexamp": plexamp_summary(a["px"], streams),
        "link": a["link"],
        "ma": ma_summary(streams),
        "music_exclusive": load_state().get("music_exclusive", True),
        "streams": streams,
        "clips_playing": clips_playing(),
        "ducking": bool(_ducked),
        "dsp": {"available": _dsp["id"] is not None, "preset": load_state().get("dsp", "off")},
        "levels": {k: m.pct for k, m in meters.items()},
    }


@app.get("/api/levels", dependencies=[api])
async def levels(request: Request):
    """Server-sent events con i livelli (mix e uscita) ogni 150 ms, per i misuratori."""
    async def gen():
        while not await request.is_disconnected():
            yield f"data: {json.dumps({k: m.pct for k, m in meters.items()})}\n\n"
            await asyncio.sleep(0.15)
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------- microfono
@app.post("/api/mic", dependencies=[api])
async def mic(body: dict):
    """{"muted": true|false|"toggle", "volume": 0-150}"""
    if "muted" in body:
        m = body["muted"]
        await asyncio.to_thread(pactl, "set-source-mute", MIC_SOURCE,
                                "toggle" if m == "toggle" else ("1" if m else "0"))
    if "volume" in body:
        v = max(0, min(150, int(body["volume"])))
        await asyncio.to_thread(pactl, "set-source-volume", MIC_SOURCE, f"{v}%")
    await asyncio.to_thread(remember_audio)
    return await status(fresh=True)


# ---------------------------------------------------------------- muto di Clubhouse
# Il pulsante in fondo alla stanza dice "Mute" quando il microfono è aperto e
# "Unmute" quando è chiuso. Non c'è se non sei sul palco.
ROOM_JS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const txt = el => (el.innerText || el.getAttribute('aria-label') || '').trim();
  const btns = [...document.querySelectorAll('button,[role=button]')].filter(vis);
  const mic = btns.find(b => /^(Mute|Unmute)$/.test(txt(b)));
  const hand = btns.find(b => /raise hand|lower hand|hand/i.test(txt(b)));
  const u = new URL(location.href);
  const channel = u.searchParams.get('channel');
  // In stanza il titolo della pagina è "🔴 Nome della stanza".
  let title = null;
  if ((channel || mic) && /^\u{1F534}/u.test(document.title))
    title = document.title.replace(/^\u{1F534}\s*/u, '').trim().slice(0, 80) || null;
  // Altrimenti (stanza aperta dalla home) il primo testo del pannello della stanza.
  if ((channel || mic) && !title) {
    const p = [...document.querySelectorAll('[role=dialog] p, article p')].find(e => vis(e) && (e.innerText || '').trim());
    title = p ? p.innerText.trim().split('\n')[0].slice(0, 80) : null;
  }
  // Finestra di avviso aperta (es. "Unable to unmute ... Okay").
  const ok = btns.find(b => /^(okay|ok|got it)$/i.test(txt(b)));
  let alert = null;
  if (ok) { let box = ok; for (let i = 0; i < 4 && box.parentElement; i++) box = box.parentElement;
            alert = (box.innerText || '').replace(ok.innerText, '').replace(/\s+/g, ' ').trim().slice(0, 200) || null; }
  // Connessione audio: le RTCPeerConnection registrate da GUM_PATCH.
  const pcs = (window.__clubpi_pcs || []).filter(p => p.connectionState !== 'closed');
  const linked = pcs.some(p => p.connectionState === 'connected' ||
                               ['connected', 'completed'].includes(p.iceConnectionState));
  return { url: location.href, channel, mic: mic ? txt(mic) : null, hand: !!hand, title, alert,
           pcs: pcs.length, linked };
}
"""

# Chiude la finestra di avviso di Clubhouse (pulsante Okay) e ne restituisce il testo.
DISMISS_JS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const ok = [...document.querySelectorAll('button,[role=button]')].find(b => vis(b) && /^(okay|ok|got it)$/i.test((b.innerText || '').trim()));
  if (!ok) return null;
  let box = ok; for (let i = 0; i < 4 && box.parentElement; i++) box = box.parentElement;
  const t = (box.innerText || '').replace(ok.innerText, '').replace(/\s+/g, ' ').trim().slice(0, 200);
  ok.click();
  return t || 'avviso';
}
"""

# Clic "da DOM" sul pulsante con quel testo esatto: funziona anche se un livello
# trasparente della pagina coprirebbe il clic del mouse.
CLICK_LABEL_JS = r"""
(label) => {
  const vis = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const b = [...document.querySelectorAll('button')].filter(b => vis(b) && (b.innerText || '').trim() === label).pop();
  if (!b) return false;
  b.click();
  return true;
}
"""

# Pulsanti che portano dentro una stanza, nella pagina di un link condiviso.
JOIN_JS = """
(done) => {
  const vis = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const re = /^(join( room| the room| now)?|enter( room)?|listen( in| now)?|start listening|tune in|entra|partecipa|ascolta|accedi alla stanza)$/i;
  const el = [...document.querySelectorAll('button,a,[role=button]')]
    .find(b => vis(b) && !b.disabled && re.test((b.innerText || b.getAttribute('aria-label') || '').trim())
               && !done.includes((b.innerText || '').trim()));
  if (!el) return null;
  const t = (el.innerText || el.getAttribute('aria-label') || '').trim();
  el.click();
  return t;
}
"""


# Pagina di un link di invito: titolo "Join <stanza>" e pulsante "join room on app".
LANDING_JS = """
() => {
  const app = [...document.querySelectorAll('button,a')].some(b => /join room on app/i.test(b.innerText || ''));
  const m = document.title.match(/^Join (.+)$/);
  return (app || m) && m ? m[1].trim() : null;
}
"""

# Nella home: il riquadro (cliccabile) la cui prima riga è il nome della stanza.
TILE_JS = """
(name) => {
  const vis = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const first = el => (el.innerText || '').trim().split('\\n')[0].trim();
  const hits = [...document.querySelectorAll('a,[role=button],div')].filter(el =>
    vis(el) && first(el) === name && getComputedStyle(el).cursor === 'pointer');
  if (!hits.length) { window.scrollBy(0, 600); return false; }
  // Il più interno tra quelli cliccabili.
  const el = hits.find(h => !hits.some(o => o !== h && h.contains(o))) || hits[0];
  el.click();
  return true;
}
"""


# Connessione persa: la pagina mostra ancora la stanza, ma l'audio non arriva più a
# Clubhouse (connessione WebRTC caduta, oppure Clubhouse dice "should_leave").
_link = {"lost_since": None, "should_leave": False, "ping_at": 0.0, "rejoin_at": 0.0}
LINK_GRACE = 12   # secondi di tolleranza (all'ingresso la connessione impiega un attimo)


async def room_state(page) -> dict:
    try:
        s = await page.evaluate(ROOM_JS)
    except Exception:
        return {"in_room": False, "mic": None, "channel": None, "title": None, "url": None,
                "connected": False, "link": None}
    mic = {"Mute": "live", "Unmute": "muted"}.get(s["mic"])
    in_room = bool(s["channel"] or mic)
    # Sul palco l'audio passa da una connessione WebRTC: se non è collegata da più di
    # LINK_GRACE secondi, ClubPi in stanza non c'è davvero (anche se la pagina la mostra).
    bad = in_room and ((mic is not None and not s.get("linked")) or _link["should_leave"])
    if bad:
        _link["lost_since"] = _link["lost_since"] or time.time()
    else:
        _link["lost_since"] = None
    lost = bad and time.time() - _link["lost_since"] > LINK_GRACE
    return {"in_room": in_room, "on_stage": mic is not None, "mic": mic,
            "channel": s["channel"], "title": s["title"], "url": s["url"], "alert": s.get("alert"),
            "connected": in_room and not lost, "link": ("lost" if lost else "ok") if in_room else None}


async def room_mic_state(page):
    return (await room_state(page))["mic"]


async def press_mic(page, label: str) -> str | None:
    """Preme Mute/Unmute. Se Clubhouse risponde con un avviso (es. "Unable to
    unmute") lo chiude e riprova una volta; se fallisce ancora, errore con il testo."""
    cur = await room_mic_state(page)
    alert = None
    for attempt in range(2):
        await page.evaluate(DISMISS_JS)
        if not await page.evaluate(CLICK_LABEL_JS, label):
            raise HTTPException(409, "Non sei sul palco di una stanza")
        for _ in range(15):
            await asyncio.sleep(0.2)
            now = await room_mic_state(page)
            if now != cur:
                return now
        alert = await page.evaluate(DISMISS_JS)
        if not alert:
            break
        await asyncio.sleep(1.2)
    if alert:
        raise HTTPException(409, f"Clubhouse: {alert}")
    return await room_mic_state(page)


# Chiamate alle API web di Clubhouse fatte dalla pagina stessa (cookie dell'account e
# token CSRF come fa il sito): solo letture (ricerca, stanze attive, ping) e l'uscita.
CH_API_JS = r"""
async ([path, body]) => {
  const csrf = (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/) || [])[1] || '';
  try {
    const r = await fetch(path, { method: 'POST', credentials: 'include',
      headers: { 'content-type': 'application/json', 'accept': 'application/json', 'X-CSRFToken': decodeURIComponent(csrf) },
      body: JSON.stringify(body || {}) });
    const t = await r.text();
    let j = null; try { j = JSON.parse(t); } catch (e) {}
    return { status: r.status, json: j, text: j ? null : t.slice(0, 300) };
  } catch (e) { return { status: 0, json: null, text: String(e) }; }
}
"""

# Raccoglie le stanze da una risposta di Clubhouse, qualunque sia la forma:
# oggetti con un campo "channel" (codice della stanza) e un titolo o un numero di presenti.
ROOMS_PICK_JS = r"""
(data) => {
  const out = new Map();
  const nm = u => u && (u.name || u.username || u.first_name) || null;
  const walk = (o, depth) => {
    if (!o || typeof o !== 'object' || depth > 8) return;
    if (Array.isArray(o)) { o.forEach(x => walk(x, depth + 1)); return; }
    const ch = typeof o.channel === 'string' ? o.channel : null;
    if (ch && /^[A-Za-z0-9_-]{4,16}$/.test(ch) && (o.topic || o.title || o.name || 'num_all' in o || 'num_speakers' in o)) {
      const club = o.club || o.social_club || o.house || null;
      const users = (o.users || o.speakers || o.preview_users || []).map(nm).filter(Boolean);
      const prev = out.get(ch) || {};
      out.set(ch, {
        channel: ch,
        title: o.topic || o.title || prev.title || (club && club.name) || o.name || null,
        club: (club && club.name) || prev.club || null,
        listeners: o.num_all ?? o.num_listeners ?? o.num_total ?? prev.listeners ?? null,
        speakers: o.num_speakers ?? prev.speakers ?? null,
        users: users.length ? users.slice(0, 4) : (prev.users || []),
      });
    }
    // Le repliche (stanze finite, registrate) non sono stanze attive.
    for (const k in o) if (o[k] && typeof o[k] === 'object' && !/^replays?$/.test(k)) walk(o[k], depth + 1);
  };
  walk(data, 0);
  return [...out.values()];
}
"""


async def ch_api(page, path: str, body: dict | None = None) -> dict:
    return await page.evaluate(CH_API_JS, [path, body or {}])


LINK_RE = re.compile(r"https?://(?:www\.)?clubhouse\.com/[^\s<>\"']+", re.I)


def room_link(text: str) -> str:
    """Trova il link di Clubhouse dentro un testo (es. il messaggio di condivisione)."""
    m = LINK_RE.search(str(text or ""))
    if not m:
        raise HTTPException(400, "nessun link clubhouse.com nel testo")
    url = m.group(0).rstrip(".,;)")
    return re.sub(r"^https?://(?:www\.)?clubhouse\.com", "https://www.clubhouse.com", url, flags=re.I)


def invite_name(url: str) -> str | None:
    """Nome della stanza di un link di invito, dal <title> "Join …" della pagina
    (resa dal server), senza aprirla in Chromium."""
    if "/room/" not in url:
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=6) as r:
            html = r.read(200_000).decode("utf-8", "replace")
    except Exception:
        return None
    m = re.search(r"<title[^>]*>\s*Join (.+?)\s*</title>", html, re.S)
    import html as _h
    return _h.unescape(m.group(1)).strip() if m else None


async def join_room(url: str, restore_mic: str | None = None, timeout: float = 25,
                    force: bool = False) -> dict:
    page = await browser.ensure_page()
    before = await room_state(page)
    want = re.search(r"[?&]channel=([\w-]+)", url)
    if before["in_room"] and want and before["channel"] == want.group(1):
        if not force and before.get("link") != "lost":
            return {**before, "already": True}
        # Stessa stanza ma connessione persa: si riparte dalla home e si rientra.
        await page.goto("https://www.clubhouse.com/home", wait_until="domcontentloaded")
        await asyncio.sleep(2)
        _link.update(lost_since=None, should_leave=False)
        before = await room_state(page)
    name = await asyncio.to_thread(invite_name, url)
    if name and before["in_room"] and before["title"] == name:
        return {**before, "already": True}
    clicked: list[str] = []
    st = before
    if not name:
        await page.goto(url, wait_until="domcontentloaded")
    t0 = time.time()
    while not name and time.time() - t0 < timeout:
        await asyncio.sleep(0.6)
        st = await room_state(page)
        if st["in_room"] and (st["on_stage"] or time.time() - t0 > 4):
            break
        try:
            if time.time() - t0 > 2 and await page.evaluate(LANDING_JS):
                break   # link di invito: si passa dalla home (sotto)
            c = await page.evaluate(JOIN_JS, clicked)
        except Exception:
            c = None
        if c:
            clicked.append(c)
    if not st["in_room"] or name:
        # I link di invito (/room/…) sul web offrono solo "join room on app".
        # La stessa stanza però è nella home: la cerco per nome e la apro da lì.
        name = name or await page.evaluate(LANDING_JS)
        if name:
            clicked.append(f"home: {name}")
            await page.goto("https://www.clubhouse.com/home", wait_until="domcontentloaded")
            t1 = time.time()
            while time.time() - t1 < 15:
                await asyncio.sleep(0.8)
                st = await room_state(page)
                if st["in_room"]:
                    break
                try:
                    await page.evaluate(TILE_JS, name)
                except Exception:
                    pass
            if st["in_room"]:
                await asyncio.sleep(2)
                st = await room_state(page)
            else:
                st["error"] = f'stanza "{name}" non trovata nella home'
    if st["in_room"]:
        # Il microfono di Clubhouse impiega un attimo a comparire.
        for i in range(10):
            if (st["on_stage"] or i >= 4) and st["title"]:
                break
            await asyncio.sleep(0.5)
            st = await room_state(page)
        if restore_mic == "live" and st["mic"] == "muted":
            try:
                await press_mic(page, "Unmute")
                st = await room_state(page)
            except Exception:
                pass
        save_state(room=st["url"], room_at=time.time(), room_mic=st["mic"])
    st["clicked"] = clicked
    return st


_leaving = [0.0]   # durante l'uscita il controllo periodico non deve risalvare la stanza


async def room_watch():
    """Ogni 10 s ricorda la stanza in cui è ClubPi (o la dimentica se ne è uscito),
    così dopo un riavvio rientra da solo. Al primo giro prova il rientro."""
    st0 = load_state()
    if st0.get("room") and not browser.off and time.time() - st0.get("room_at", 0) < CFG["rejoin_hours"] * 3600:
        await asyncio.sleep(4)
        try:
            async with browser.lock:
                r = await join_room(st0["room"], restore_mic=st0.get("room_mic"))
            print(f"ClubPi: rientro in stanza {'riuscito' if r['in_room'] else 'non riuscito'}", flush=True)
        except Exception as e:
            print(f"ClubPi: rientro in stanza fallito ({e})", flush=True)
    out_since = None
    while True:
        await asyncio.sleep(10)
        try:
            await asyncio.to_thread(dsp_ensure)
        except Exception:
            pass
        if browser.ctx is None:   # Chromium spento dal pannello
            out_since = None
            continue
        try:
            st = await room_state(await browser.ensure_page())
        except Exception:
            continue
        page = await browser.ensure_page()
        # Ogni 30 s chiede a Clubhouse se l'account è ancora nella stanza.
        if st["in_room"] and st["channel"] and time.time() - _link["ping_at"] > 30:
            _link["ping_at"] = time.time()
            try:
                r = await ch_api(page, "/web_api/active_ping", {"channel": st["channel"]})
                j = r.get("json") or {}
                _link["should_leave"] = bool(j.get("should_leave"))
                if r.get("status") != 200 or j.get("should_leave"):
                    print(f"ClubPi: active_ping {r.get('status')} {str(j or r.get('text'))[:200]}", flush=True)
            except Exception:
                pass
        if (st["in_room"] and st.get("link") == "lost" and time.time() > _leaving[0]
                and time.time() - _link["rejoin_at"] > 120):   # al massimo un tentativo ogni 2 minuti
            _link["rejoin_at"] = time.time()
            # Connessione persa: rientra da solo nella stessa stanza.
            print(f"ClubPi: connessione con la stanza persa, rientro ({st['url']})", flush=True)
            try:
                async with browser.lock:
                    r = await join_room(st["url"], restore_mic=load_state().get("room_mic") or st["mic"], force=True)
                print(f"ClubPi: rientro {'riuscito' if r.get('connected') or r['in_room'] else 'non riuscito'}", flush=True)
            except Exception as e:
                print(f"ClubPi: rientro fallito ({e})", flush=True)
            continue
        if st["in_room"] and time.time() > _leaving[0]:
            out_since = None
            save_state(room=st["url"], room_at=time.time(), room_mic=st["mic"])
        else:
            out_since = out_since or time.time()
            if time.time() - out_since > 30 and load_state().get("room"):
                save_state(room=None)


@app.get("/api/room", dependencies=[api])
async def room_get():
    return await room_state(await browser.ensure_page())


@app.post("/api/room/join", dependencies=[api])
async def room_join(body: dict):
    """{"url": "link della stanza, anche dentro un testo"} oppure {"channel": "codice"}
    (dalla ricerca) -> apre la stanza ed entra."""
    ch = str(body.get("channel") or "")
    if ch:
        if not re.fullmatch(r"[A-Za-z0-9_-]{4,16}", ch):
            raise HTTPException(400, "codice stanza non valido")
        url = f"https://www.clubhouse.com/home?channel={ch}&view=public"
    else:
        url = room_link(body.get("url", ""))
    async with browser.lock:
        return await join_room(url)


@app.get("/api/rooms", dependencies=[api])
async def rooms(q: str = "", raw: int = 0):
    """Stanze attive: senza q quelle della home (get_feed_v3), con q la ricerca di Clubhouse."""
    page = await browser.ensure_page()
    q = q.strip()[:80]
    r = await (ch_api(page, "/web_api/search", {"query": q, "limit_to_object_types": []}) if q
               else ch_api(page, "/web_api/get_feed_v3", {}))
    if r.get("status") in (401, 403):
        raise HTTPException(409, "Clubhouse non risponde: l'account non è collegato (vedi Accesso)")
    if r.get("status") != 200:
        raise HTTPException(502, f"Clubhouse ha risposto {r.get('status')}: {r.get('text') or ''}")
    found = await page.evaluate(ROOMS_PICK_JS, r.get("json"))
    cur = (await room_state(page)).get("channel")
    for x in found:
        x["current"] = x["channel"] == cur
    out = {"query": q, "rooms": found}
    if raw:
        out["raw"] = json.dumps(r.get("json"), ensure_ascii=False)[:20000]
    return out


# Clubhouse web non ha una voce "Leave" (il menu ⋮ ha solo "update room title"):
# se un giorno comparisse la usiamo, altrimenti ricarichiamo la home, che chiude
# la connessione audio e fa uscire l'account dalla stanza.
LEAVE_JS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  // Solo veri pulsanti con testo esatto: un titolo di stanza come "Leave it" non va cliccato.
  const re = /^(leave|leave quietly|leave room|esci|esci dalla stanza)$/i;
  const t = b => (b.innerText || b.getAttribute('aria-label') || '').trim();
  const el = [...document.querySelectorAll('button,[role=button],[role=menuitem]')]
    .find(b => vis(b) && re.test(t(b)));
  if (!el) return false;
  el.click();
  return true;
}
"""


@app.post("/api/browser/power", dependencies=[api])
async def browser_power(body: dict):
    """{"on": bool, "force": bool}. Spento, Chromium non usa CPU né memoria; il login resta.
    Con ClubPi in una stanza lo spegnimento chiede force (prima esce dalla stanza)."""
    on = bool(body.get("on"))
    if not on and browser.ctx is not None:
        st = await room_state(await browser.ensure_page())
        if st["in_room"]:
            if not body.get("force"):
                raise HTTPException(409, "ClubPi è in una stanza: spegnendo Chromium esce dalla stanza")
            try:
                await room_leave()
            except Exception:
                pass
        save_state(room=None)
    async with browser.lock:
        await browser.power(on)
    return {"on": browser.ctx is not None}


@app.post("/api/room/leave", dependencies=[api])
async def room_leave():
    """Esce dalla stanza: preme "Leave" se c'è, altrimenti ricarica la home."""
    async with browser.lock:
        page = await browser.ensure_page()
        _leaving[0] = time.time() + 20
        cur = await room_state(page)
        if cur["channel"]:
            # Uscita "ufficiale": l'account sparisce subito dalla stanza.
            try:
                await ch_api(page, "/web_api/leave_channel", {"channel": cur["channel"]})
            except Exception:
                pass
        ok = await page.evaluate(LEAVE_JS)
        await asyncio.sleep(1.5 if ok else 0)
        st = await room_state(page)
        if st["in_room"]:
            await page.goto("https://www.clubhouse.com/home")
            await asyncio.sleep(2)
            st = await room_state(page)
        save_state(room=None)
        st["via_button"] = bool(ok)
        return st


@app.post("/api/room/mic", dependencies=[api])
async def room_mic(body: dict):
    """{"muted": true|false|"toggle"} -> preme Mute/Unmute nella stanza."""
    want = body.get("muted", "toggle")
    async with browser.lock:
        page = await browser.ensure_page()
        cur = await room_mic_state(page)
        if cur is None:
            raise HTTPException(409, "Non sei sul palco di una stanza")
        if want == "toggle" or (want is True and cur == "live") or (want is False and cur == "muted"):
            await press_mic(page, "Unmute" if cur == "muted" else "Mute")
        return {"room_mic": await room_mic_state(page)}


@app.post("/api/room/dismiss", dependencies=[api])
async def room_dismiss():
    """Chiude la finestra di avviso di Clubhouse (pulsante Okay), se c'è."""
    async with browser.lock:
        page = await browser.ensure_page()
        return {"closed": await page.evaluate(DISMISS_JS)}


@app.post("/api/onair", dependencies=[api])
async def onair(body: dict):
    """{"on": true|false|"toggle"}: un solo comando per andare in onda.
    Acceso = audio di ClubPi che passa + microfono aperto in Clubhouse; spento = il contrario
    (prima chiude il microfono in Clubhouse, poi silenzia l'audio)."""
    async with browser.lock:
        page = await browser.ensure_page()
        st = await room_state(page)
        muted = (await asyncio.to_thread(mic_info))[0]
        want = body.get("on", "toggle")
        if want == "toggle":
            want = not (not muted and st["mic"] == "live")
        warn = None
        if want:
            await asyncio.to_thread(pactl, "set-source-mute", MIC_SOURCE, "0")
            if st["mic"] == "muted":
                try:
                    await press_mic(page, "Unmute")
                except HTTPException as e:
                    warn = e.detail
            elif st["mic"] is None:
                warn = "Non sei sul palco: l'audio passa, ma la stanza non lo sente"
        else:
            if st["mic"] == "live":
                try:
                    await press_mic(page, "Mute")
                except HTTPException as e:
                    warn = e.detail
            await asyncio.to_thread(pactl, "set-source-mute", MIC_SOURCE, "1")
        await asyncio.to_thread(remember_audio)
    out = await status(fresh=True)
    out["warning"] = warn
    return out


@app.post("/api/mic/toggle", dependencies=[api])
async def mic_toggle():
    await asyncio.to_thread(pactl, "set-source-mute", MIC_SOURCE, "toggle")
    await asyncio.to_thread(remember_audio)
    return {"mic_muted": (await asyncio.to_thread(pactl, "get-source-mute", MIC_SOURCE)).endswith("yes")}


# ---------------------------------------------------------------- lettore da link
# Un link (YouTube, YouTube Music, SoundCloud, Bandcamp, Mixcloud, radio, file
# audio, playlist...) o un testo da cercare su YouTube: mpv lo suona con yt-dlp.
URL_RE = re.compile(r"https?://\S+", re.I)


async def link_status() -> dict:
    if not mpv.running:
        return {"state": "off"}
    props = await mpv.get_many(("idle-active", "pause", "media-title", "time-pos", "duration",
                                "volume", "playlist-pos", "playlist-count"))
    idle = props["idle-active"] is not False
    pl = []
    if not idle and (props["playlist-count"] or 0) > 1:
        for i, it in enumerate(await mpv.get("playlist") or []):
            pl.append({"i": i, "title": it.get("title") or it.get("filename", "").rsplit("/", 1)[-1],
                       "current": bool(it.get("current"))})
    sec = lambda v: round(v * 1000) if isinstance(v, (int, float)) else None
    return {
        "state": "stopped" if idle else "paused" if props["pause"] else "playing",
        "title": None if idle else props["media-title"],
        "time": sec(props["time-pos"]), "duration": sec(props["duration"]),
        "volume": round(props["volume"]) if isinstance(props["volume"], (int, float)) else None,
        "pos": props["playlist-pos"], "count": props["playlist-count"], "playlist": pl[:50],
    }


@app.get("/api/link", dependencies=[api])
async def link_get():
    return await link_status()


@app.post("/api/link", dependencies=[api])
async def link_play(body: dict):
    """{"q": "link o testo da cercare", "append": bool}"""
    text = str(body.get("q") or "").strip()
    if not text:
        raise HTTPException(400, "scrivi un link o cosa cercare")
    m = URL_RE.search(text)
    target = m.group(0).rstrip(".,;)") if m else "ytdl://ytsearch1:" + text
    append = bool(body.get("append")) and (await link_status()).get("state") not in ("off", "stopped")
    if not append:
        await exclusive_start("link")
    await mpv.cmd("loadfile", target, "append-play" if append else "replace")
    await mpv.cmd("set_property", "pause", False)
    if append:
        return {"queued": True, **(await link_status())}
    # yt-dlp impiega qualche secondo: si aspetta che parta davvero (o che fallisca).
    t0 = time.time()
    while time.time() - t0 < 30:
        await asyncio.sleep(0.5)
        st = await link_status()
        if st.get("time") is not None and st["state"] == "playing":
            return st
        if st["state"] == "stopped" and time.time() - t0 > 3:
            raise HTTPException(422, "non riesco a riprodurre questo link (non supportato, privato o bloccato)")
    return await link_status()


@app.post("/api/link/control", dependencies=[api])
async def link_control(body: dict):
    """{"action": "toggle|next|prev|stop|seek|volume|jump|remove|fade", "value": n}"""
    a, v = body.get("action"), body.get("value")
    if not mpv.running:
        raise HTTPException(409, "il lettore da link è fermo")
    if a == "toggle":
        if await mpv.get("pause"):
            await exclusive_start("link")
        await mpv.cmd("cycle", "pause")
    elif a == "next":
        await mpv.cmd("playlist-next", "force")
    elif a == "prev":
        await mpv.cmd("playlist-prev", "force")
    elif a == "stop":
        await mpv.cmd("stop")
    elif a == "seek":
        await mpv.cmd("seek", float(v or 0), "relative")
    elif a == "volume":
        await mpv.cmd("set_property", "volume", max(0, min(130, float(v))))
    elif a == "jump":
        await mpv.cmd("playlist-play-index", int(v))
        await mpv.cmd("set_property", "pause", False)
    elif a == "remove":
        await mpv.cmd("playlist-remove", int(v))
    elif a == "fade":
        start = await mpv.get("volume") or 80
        for i in range(1, 13):
            await mpv.cmd("set_property", "volume", start * (1 - i / 12))
            await asyncio.sleep(0.25)
        await mpv.cmd("set_property", "pause", True)
        await asyncio.sleep(0.4)
        await mpv.cmd("set_property", "volume", start)
    else:
        raise HTTPException(400, "azione sconosciuta")
    await asyncio.sleep(0.2)
    return await link_status()


# ---------------------------------------------------------------- Music Assistant
# Il lettore "ClubPi" (modulo ma-player, Sendspin) suona sul sink della musica.
# ClubPi sa se sta suonando dal suo flusso audio; la musica si sceglie dall'app o
# dall'interfaccia di Music Assistant.
_ma_info: dict = {"at": 0.0, "ok": None, "version": None}


def ma_probe() -> None:
    if time.time() - _ma_info["at"] < 30:
        return
    _ma_info["at"] = time.time()
    try:
        with urllib.request.urlopen(MA["url"] + "/info", timeout=1.5) as r:
            info = json.loads(r.read() or b"{}")
        _ma_info.update(ok=True, version=info.get("server_version"))
    except Exception:
        _ma_info.update(ok=False, version=None)


MA_STATE = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "clubpi-ma-player"


def ma_player_state() -> str | None:
    """Stato scritto dal lettore ClubPi (modulo ma-player): playing, stopped o None se non c'è."""
    try:
        return MA_STATE.read_text().strip() or None
    except OSError:
        return None


def ma_summary(streams: dict) -> dict:
    st = next((s for s in streams["list"] if s["kind"] == "ma"), None)
    ps = ma_player_state()
    playing = ps == "playing" if ps else bool(st and not st["corked"])
    return {
        "server": _ma_info["ok"], "version": _ma_info["version"],
        "url": MA["public"] or None, "player": MA["player"],
        "state": "playing" if playing else "idle" if (st or ps) else "off",
        "stream_id": st["id"] if st else None,
        "volume": st["volume"] if st else None,
    }


# ---------------------------------------------------------------- una sorgente alla volta
# Quando parte una sorgente (Plexamp, Music Assistant, lettore da link) le altre
# vanno in pausa, così non si sovrappongono. Music Assistant non si può mettere in
# pausa da qui: se suona e parte un'altra sorgente, il suo flusso viene silenziato
# finché non si ferma.
_playing: dict = {}
_ma_muted: set = set()


async def exclusive_start(who: str) -> None:
    if not load_state().get("music_exclusive", True):
        return
    if who != "plexamp" and _playing.get("plexamp"):
        try:
            await asyncio.to_thread(_px_http, "/player/playback/pause")
        except Exception:
            pass
    if who != "link" and _playing.get("link"):
        try:
            await mpv.cmd("set_property", "pause", True)
        except Exception:
            pass
    if who != "ma" and _playing.get("ma"):
        streams = await asyncio.to_thread(audio_streams)
        for s in streams["list"]:
            if s["kind"] == "ma" and not s["muted"]:
                await asyncio.to_thread(pactl, "set-sink-input-mute", str(s["id"]), "1")
                _ma_muted.add(s["id"])
    for k in _playing:
        if k != who:
            _playing[k] = False


async def sources_loop():
    while True:
        await asyncio.sleep(1.5)
        try:
            await asyncio.to_thread(ma_probe)
            snap = await audio_snap.get(max_age=1.4)   # la stessa lettura del pannello
            px, streams, lk = snap["px"], snap["streams"], snap["link"]
            ma_ids = {s["id"]: s for s in streams["list"] if s["kind"] == "ma"}
            # un flusso di Music Assistant silenziato da noi: torna normale quando si ferma
            for sid in list(_ma_muted):
                s = ma_ids.get(sid)
                if s is None or s["corked"] or ma_player_state() == "stopped":
                    if s is not None:
                        await asyncio.to_thread(pactl, "set-sink-input-mute", str(sid), "0")
                    _ma_muted.discard(sid)
            now = {
                "plexamp": bool(px and px.get("state") == "playing"),
                "link": lk.get("state") == "playing",
                "ma": (ma_player_state() == "playing" if ma_player_state() else
                       any(not s["corked"] for s in ma_ids.values()))
                      and not any(sid in _ma_muted for sid in ma_ids),
            }
            started = [k for k, on in now.items() if on and not _playing.get(k)]
            _playing.update(now)
            for k in started:
                await exclusive_start(k)
            if started:
                invalidate_snapshots()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"ClubPi: sorgenti musica ({e})", flush=True)
            await asyncio.sleep(3)


@app.post("/api/music/settings", dependencies=[api])
async def music_settings(body: dict):
    """{"exclusive": bool}"""
    if "exclusive" in body:
        save_state(music_exclusive=bool(body["exclusive"]))
    return {"exclusive": load_state().get("music_exclusive", True)}


# ---------------------------------------------------------------- mixer
def pactl_json(*args):
    r = subprocess.run(["pactl", "-f", "json", *args], capture_output=True, text=True, timeout=5)
    if r.returncode != 0:
        raise HTTPException(500, f"pactl: {r.stderr.strip()}")
    return json.loads(r.stdout or "[]")


def vol_pct(volume: dict):
    vals = [int(str(c.get("value_percent", "0")).rstrip("%")) for c in volume.values()]
    return round(sum(vals) / len(vals)) if vals else None


def stream_kind(props: dict) -> str:
    app_name = props.get("application.name", "")
    binary = props.get("application.process.binary", "")
    if "chrom" in (app_name + binary).lower():
        return "room"      # l'audio della stanza (va su clubout, non nel mix)
    if app_name in COPY_APPS:
        return "copy"      # copia della musica verso un'uscita (loopback da clubmusic)
    if app_name == "ClubPi Link":
        return "link"
    low = (app_name + " " + binary).lower()
    if "squeezelite" in low or "sendspin" in low or "python" in low:
        return "ma"        # lettore "ClubPi" di Music Assistant (Sendspin, via pipewire-alsa)
    if app_name.startswith("PipeWire ALSA") or binary == "node":
        return "plexamp"   # Plexamp (Node.js) suona via ALSA (pipewire-alsa)
    if app_name == "ClubPi Clip":
        return "clip"
    if "shairport" in (app_name + binary).lower():
        return "airplay"
    return "other"


def audio_streams() -> dict:
    """Flussi in riproduzione (con il sink su cui suonano) e volume generale del mix."""
    sinks = {s["index"]: s for s in pactl_json("list", "sinks")}
    streams = []
    for si in pactl_json("list", "sink-inputs"):
        props = si.get("properties", {})
        kind = stream_kind(props)
        name = {"room": "Stanza (Chromium)", "plexamp": "Plexamp", "airplay": "AirPlay",
                "copy": "Musica", "ma": "Music Assistant",
                "link": "Link: " + props.get("media.name", ""),
                "clip": "Clip: " + props.get("media.name", "").rsplit(".", 1)[0]}.get(
            kind, props.get("application.name") or props.get("media.name") or "?")
        streams.append({
            "id": si["index"], "kind": kind, "name": name,
            "media": props.get("media.name", ""),
            "sink": sinks.get(si.get("sink"), {}).get("name", ""),
            "volume": vol_pct(si.get("volume", {})),
            "muted": si.get("mute", False),
            "corked": si.get("corked", False),
            "copy": kind == "copy",
        })
    mix = next((s for s in sinks.values() if s["name"] == MIX_SINK), None)
    return {"master": vol_pct(mix["volume"]) if mix else None,
            "master_muted": bool(mix and mix.get("mute")), "list": streams}


@app.get("/api/mixer", dependencies=[api])
async def mixer():
    s = await asyncio.to_thread(audio_streams)
    return {"master": s["master"], "streams": s["list"]}


@app.post("/api/mixer", dependencies=[api])
async def mixer_set(body: dict):
    """{"master": 0-150} | {"id": n, "volume": 0-150} | {"id": n, "to_mix": true} | {"id": n, "muted": bool}"""
    if "master" in body:
        await asyncio.to_thread(pactl, "set-sink-volume", MIX_SINK,
                                f"{max(0, min(150, int(body['master'])))}%")
        await asyncio.to_thread(remember_audio)
    if "id" in body:
        sid = str(int(body["id"]))
        if "volume" in body:
            await asyncio.to_thread(pactl, "set-sink-input-volume", sid,
                                    f"{max(0, min(150, int(body['volume'])))}%")
        if "muted" in body:
            await asyncio.to_thread(pactl, "set-sink-input-mute", sid, "1" if body["muted"] else "0")
        if body.get("to_mix"):
            st = next((x for x in (await mixer())["streams"] if str(x["id"]) == sid), None)
            if st and st["kind"] == "room":
                raise HTTPException(400, "L'audio della stanza non va nel mix: creerebbe un'eco")
            await asyncio.to_thread(pactl, "move-sink-input", sid, MIX_SINK)
    return await mixer()


# ---------------------------------------------------------------- stato audio ricordato
def remember_audio() -> None:
    """Salva cancello, livello d'uscita e volume del mix: vengono rimessi all'avvio
    (servono quando i dispositivi audio vengono ricreati, es. dopo un riavvio)."""
    try:
        muted, vol = mic_info()
        master = audio_streams()["master"]
        save_state(gate_muted=muted, gate_volume=vol, master=master)
    except Exception:
        pass


def restore_audio() -> None:
    st = load_state()
    try:
        if st.get("gate_volume") is not None:
            pactl("set-source-volume", MIC_SOURCE, f"{int(st['gate_volume'])}%")
        if st.get("gate_muted") is not None:
            pactl("set-source-mute", MIC_SOURCE, "1" if st["gate_muted"] else "0")
        if st.get("master") is not None:
            pactl("set-sink-volume", MIX_SINK, f"{int(st['master'])}%")
        # Flussi rimasti abbassati da un ducking interrotto (es. riavvio durante una clip).
        for sid, vol in (st.get("ducked") or {}).items():
            subprocess.run(["pactl", "set-sink-input-volume", str(sid), f"{vol}%"],
                           capture_output=True, timeout=5)
        if st.get("ducked"):
            save_state(ducked=None)
    except Exception as e:
        print(f"ClubPi: ripristino audio non riuscito ({e})", flush=True)
    dsp_ensure(force=True)


# ---------------------------------------------------------------- compressore/limitatore
# Il servizio clubpi-dsp (PipeWire filter-chain, pipewire/clubpi-dsp.conf) mette
# SC4 + Fast Lookahead Limiter tra "clubmix" e "clubmic". I profili si applicano
# al volo con pw-cli; il profilo scelto sta in state.json e viene rimesso se il
# filtro riparte.
DSP_PRESETS = {
    "off":    {"label": "Spento", "desc": "audio così com'è",
               "p": {"comp:Threshold level (dB)": 0, "comp:Ratio (1:n)": 1, "comp:Makeup gain (dB)": 0,
                     "lim:Limit (dB)": 0, "lim:Input gain (dB)": 0}},
    "limit":  {"label": "Solo limitatore", "desc": "niente picchi oltre -1 dB",
               "p": {"comp:Threshold level (dB)": 0, "comp:Ratio (1:n)": 1, "comp:Makeup gain (dB)": 0,
                     "lim:Limit (dB)": -1, "lim:Input gain (dB)": 0}},
    "light":  {"label": "Leggero", "desc": "livella un po', suono naturale",
               "p": {"comp:Threshold level (dB)": -18, "comp:Ratio (1:n)": 2, "comp:Attack time (ms)": 20,
                     "comp:Release time (ms)": 300, "comp:Makeup gain (dB)": 4,
                     "lim:Limit (dB)": -1, "lim:Input gain (dB)": 0}},
    "radio":  {"label": "Radio", "desc": "volume costante, più presenza",
               "p": {"comp:Threshold level (dB)": -24, "comp:Ratio (1:n)": 4, "comp:Attack time (ms)": 10,
                     "comp:Release time (ms)": 200, "comp:Makeup gain (dB)": 8,
                     "lim:Limit (dB)": -1, "lim:Input gain (dB)": 0}},
    "strong": {"label": "Forte", "desc": "tutto allo stesso livello",
               "p": {"comp:Threshold level (dB)": -28, "comp:Ratio (1:n)": 8, "comp:Attack time (ms)": 5,
                     "comp:Release time (ms)": 150, "comp:Makeup gain (dB)": 12,
                     "lim:Limit (dB)": -1.5, "lim:Input gain (dB)": 0}},
}
_dsp = {"id": None, "applied": None}


def dsp_node() -> int | None:
    """Id del nodo d'ingresso del filtro: il sink "clubmix" creato da filter-chain
    (quello della vecchia catena, senza compressore, è un null sink)."""
    r = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=10)
    for o in json.loads(r.stdout or "[]"):
        if not o.get("type", "").endswith("Node"):
            continue
        props = o.get("info", {}).get("props", {})
        if props.get("node.name") == MIX_SINK and props.get("media.class") == "Audio/Sink" \
                and props.get("factory.name") != "support.null-audio-sink":
            return o["id"]
    return None


def dsp_ensure(force: bool = False) -> None:
    nid = dsp_node()
    if nid != _dsp["id"] or force:
        _dsp["id"] = nid
        _dsp["applied"] = None
    want = load_state().get("dsp", "off")
    if nid is not None and _dsp["applied"] != want:
        dsp_apply(want)


def dsp_apply(name: str) -> None:
    preset = DSP_PRESETS[name]["p"]
    params = " ".join(f'"{k}" {v}' for k, v in preset.items())
    r = subprocess.run(["pw-cli", "set-param", str(_dsp["id"]), "Props", f"{{ params = [ {params} ] }}"],
                       capture_output=True, text=True, timeout=10)
    if r.returncode != 0:
        raise HTTPException(500, f"pw-cli: {r.stderr.strip() or r.stdout.strip()}")
    _dsp["applied"] = name


@app.get("/api/dsp", dependencies=[api])
async def dsp_get():
    await asyncio.to_thread(dsp_ensure)
    return {"available": _dsp["id"] is not None, "preset": load_state().get("dsp", "off"),
            "presets": [{"id": k, "label": v["label"], "desc": v["desc"]} for k, v in DSP_PRESETS.items()]}


@app.post("/api/dsp", dependencies=[api])
async def dsp_set(body: dict):
    """{"preset": "off|limit|light|radio|strong"}"""
    name = body.get("preset")
    if name not in DSP_PRESETS:
        raise HTTPException(400, "profilo sconosciuto")
    await asyncio.to_thread(dsp_ensure)
    if _dsp["id"] is None:
        raise HTTPException(409, "compressore non attivo (servizio clubpi-dsp)")
    await asyncio.to_thread(dsp_apply, name)
    save_state(dsp=name)
    return await dsp_get()


# ---------------------------------------------------------------- musica sotto le clip
# Quando suona una clip (con "abbassa la musica" attivo), i flussi del mix che non
# sono clip (Plexamp, AirPlay, mpv) scendono al livello scelto; tornano su quando
# l'ultima clip finisce. Agisce sul volume del flusso, non su quello di Plexamp.
_ducked: dict[int, int] = {}


def _ramp(targets: dict[int, tuple[int, int]], steps: int, pause: float) -> None:
    for i in range(1, steps + 1):
        for sid, (a, b) in targets.items():
            v = round(a + (b - a) * i / steps)
            subprocess.run(["pactl", "set-sink-input-volume", str(sid), f"{v}%"],
                           capture_output=True, timeout=5)
        time.sleep(pause)


def duck_down(level: int) -> None:
    for st in audio_streams()["list"]:
        if st["sink"] == MIX_SINK and st["kind"] not in ("clip", "room") and st["volume"] is not None:
            _ducked[st["id"]] = st["volume"]
    if _ducked:
        save_state(ducked=_ducked)
        _ramp({sid: (v, v * level // 100) for sid, v in _ducked.items()}, 4, 0.06)


def duck_up() -> None:
    alive = {st["id"]: st["volume"] for st in audio_streams()["list"]}
    targets = {sid: (alive[sid], v) for sid, v in _ducked.items() if sid in alive}
    _ducked.clear()
    _ramp(targets, 8, 0.08)
    save_state(ducked=None)


async def duck_loop():
    while True:
        await asyncio.sleep(0.15)
        try:
            m = load_meta(copy=False)
            active = m["duck"] and any(m["clips"].get(f, {}).get("duck", True) for f in clips_playing())
            if active and not _ducked:
                await asyncio.to_thread(duck_down, int(m["duck_level"]))
            elif not active and _ducked:
                await asyncio.to_thread(duck_up)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"ClubPi: ducking ({e})", flush=True)
            await asyncio.sleep(2)


# ---------------------------------------------------------------- Plexamp
# Plexamp headless (container plexamp) espone su 127.0.0.1:32500 la stessa
# API dei player Plex: stato con /player/timeline/poll, comandi con /player/playback/*.
_px_id = [1000]


def _px_http(path: str, timeout: float = 1.5) -> bytes:
    _px_id[0] += 1
    sep = "&" if "?" in path else "?"
    url = f"{CFG['plexamp']}{path}{sep}commandID={_px_id[0]}&type=music"
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


async def plexamp_poll() -> dict | None:
    try:
        xml = await asyncio.to_thread(_px_http, "/player/timeline/poll?wait=0&includeMetadata=1")
    except Exception:
        return None
    root = ET.fromstring(xml)
    tl = next((t for t in root.iter("Timeline") if t.get("type") == "music"), None)
    if tl is None:
        return {"state": "stopped"}
    tr = tl.find("Track")
    num = lambda v: int(v) if v and v.lstrip("-").isdigit() else None
    return {
        "state": tl.get("state", "stopped"),
        "time": num(tl.get("time")), "duration": num(tl.get("duration")),
        "volume": num(tl.get("volume")), "shuffle": tl.get("shuffle") == "1",
        "repeat": num(tl.get("repeat")) or 0,
        "title": tr.get("title") if tr is not None else None,
        "artist": (tr.get("originalTitle") or tr.get("grandparentTitle")) if tr is not None else None,
        "album": tr.get("parentTitle") if tr is not None else None,
    }


def plexamp_summary(px: dict | None, streams: dict) -> dict:
    """Stato di Plexamp e del suo collegamento a ClubPi (il flusso suona nel mix?)."""
    st = next((s for s in streams["list"] if s["kind"] == "plexamp" and not s["copy"]), None)
    to_club = any(s["copy"] and s["sink"] == MIX_SINK for s in streams["list"])
    if px is None:
        link = "noapi"
    elif st is None:
        link = "ready"     # in pausa/fermo: nessun flusso audio aperto
    elif st["sink"] != PX_SINK:
        link = "outside"   # Plexamp non suona su clubmusic (spostato a mano o versione vecchia)
    else:
        link = "mix" if to_club else "away"
    return {"link": link, "stream_id": st["id"] if st else None, "ctl": "docker", **(px or {})}


@app.get("/api/plexamp", dependencies=[api])
async def plexamp_get():
    px, streams = await asyncio.gather(plexamp_poll(), asyncio.to_thread(audio_streams))
    return plexamp_summary(px, streams)


@app.post("/api/plexamp", dependencies=[api])
async def plexamp_cmd(body: dict):
    """{"action": "playPause|play|pause|skipNext|skipPrevious|stop|volume|seek|shuffle|repeat|fade|route|restart", "value": n}"""
    a, v = body.get("action"), body.get("value")
    simple = {"playPause", "play", "pause", "skipNext", "skipPrevious", "stop"}
    try:
        if a in simple:
            await asyncio.to_thread(_px_http, f"/player/playback/{a}")
        elif a == "volume":
            await asyncio.to_thread(_px_http, f"/player/playback/setParameters?volume={max(0, min(100, int(v)))}")
        elif a == "seek":
            await asyncio.to_thread(_px_http, f"/player/playback/seekTo?offset={max(0, int(v))}")
        elif a == "shuffle":
            await asyncio.to_thread(_px_http, f"/player/playback/setParameters?shuffle={1 if v else 0}")
        elif a == "repeat":
            await asyncio.to_thread(_px_http, f"/player/playback/setParameters?repeat={int(v) % 3}")
        elif a == "fade":
            # Sfuma in ~3 s, mette in pausa e rimette il volume di prima.
            px = await plexamp_poll() or {}
            start = px.get("volume") or 50
            for i in range(1, 13):
                await asyncio.to_thread(_px_http, f"/player/playback/setParameters?volume={round(start * (1 - i / 12))}")
                await asyncio.sleep(0.25)
            # Dopo la pausa Plexamp suona ancora per quasi un secondo (buffer): se il
            # volume torna subito su si sente un colpo a volume pieno. Si tiene il suo
            # flusso muto nel mix, si aspetta che sia davvero fermo e solo dopo si
            # rimette il volume.
            streams = await asyncio.to_thread(audio_streams)
            sid = next((st["id"] for st in streams["list"] if st["kind"] == "plexamp"), None)
            mute = lambda on: subprocess.run(["pactl", "set-sink-input-mute", str(sid), "1" if on else "0"],
                                             capture_output=True, timeout=5)
            if sid is not None:
                await asyncio.to_thread(mute, True)
            try:
                await asyncio.to_thread(_px_http, "/player/playback/pause")
                for _ in range(10):
                    await asyncio.sleep(0.2)
                    if (await plexamp_poll() or {}).get("state") != "playing":
                        break
                await asyncio.sleep(1.5)
                await asyncio.to_thread(_px_http, f"/player/playback/setParameters?volume={start}")
                await asyncio.sleep(0.3)
            finally:
                if sid is not None:
                    await asyncio.to_thread(mute, False)
        elif a == "route":
            # Riporta Plexamp sul sink della musica (da lì va alle uscite scelte).
            streams = await asyncio.to_thread(audio_streams)
            for st in streams["list"]:
                if st["kind"] == "plexamp" and not st["copy"]:
                    await asyncio.to_thread(pactl, "move-sink-input", str(st["id"]), PX_SINK)
        elif a == "restart":
            raise HTTPException(409, "Plexamp è un container: riavvialo da Portainer (container plexamp)")
        else:
            raise HTTPException(400, "azione sconosciuta")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(503, f"Plexamp non risponde ({e})")
    await asyncio.sleep(0.3)
    return await plexamp_get()


# ---------------------------------------------------------------- uscite della musica
# Plexamp, Music Assistant e il lettore da link suonano sul sink virtuale
# "clubmusic". Da lì l'audio viene copiato (module-loopback) verso le uscite
# scelte: il mix di ClubPi, una scheda audio (jack, USB, HDMI), una cassa
# Bluetooth. Per i ricevitori DLNA ffmpeg codifica la musica in MP3 e la serve via
# HTTP sulla rete locale; il ricevitore riceve il comando di riprodurla (UPnP
# AVTransport). Stessa musica ovunque.
PX_SINK = MUSIC_SINK   # prima di dicembre 2026 si chiamava "plexout"
STREAM_PORT = int(os.environ.get("CLUBPI_STREAM_PORT", "8098"))
_dlna: dict = {"devices": {}, "scan_at": 0.0, "status": {}}


def _modules() -> list[tuple[str, str, str]]:
    out = []
    for line in pactl("list", "short", "modules").splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            out.append((parts[0], parts[1], parts[2]))
    return out


def copies() -> dict[str, str]:
    """Copie della musica attive: sink di destinazione -> id del modulo.
    Una copia il cui flusso non arriva più al suo sink (il sink è stato ricreato,
    per esempio riavviando il compressore) viene tolta, così outputs_apply la rifà."""
    sinks = {sk["index"]: sk["name"] for sk in pactl_json("list", "sinks")}
    landed = {str(si.get("owner_module")): sinks.get(si.get("sink"))
              for si in pactl_json("list", "sink-inputs")
              if si.get("properties", {}).get("application.name") in COPY_APPS}
    out = {}
    for mid, name, args in _modules():
        if name == "module-loopback" and "source=plexout.monitor" in args and PX_SINK != "plexout":
            pactl("unload-module", mid)   # copia della versione precedente
            continue
        if name == "module-loopback" and f"source={PX_SINK}.monitor" in args:
            m = re.search(r"\bsink=(\S+)", args)
            if not m:
                continue
            if landed.get(mid) != m.group(1):
                print(f"ClubPi: copia della musica verso {m.group(1)} scollegata, la rifaccio", flush=True)
                pactl("unload-module", mid)
                continue
            out[m.group(1)] = mid
    return out


def sink_outputs() -> list[dict]:
    lst = [{"id": "clubpi", "name": "ClubPi (diretta)", "kind": "clubpi", "sink": MIX_SINK}]
    for sk in pactl_json("list", "sinks"):
        n = sk["name"]
        if n in (MIX_SINK, PX_SINK, "clubout", "plexout") or n.startswith("club"):
            continue
        kind = "bluetooth" if n.startswith("bluez_output") else "device"
        lst.append({"id": "sink:" + n, "name": sk.get("description") or n, "kind": kind, "sink": n})
    return lst


def ensure_px_sink() -> None:
    if not any(sk["name"] == PX_SINK for sk in pactl_json("list", "sinks")):
        pactl("load-module", "module-null-sink", f"sink_name={PX_SINK}", "rate=48000", "channels=2",
              "sink_properties=device.description=ClubPi-Musica")


def selected_outputs() -> list[str]:
    return load_state().get("px_outputs", ["clubpi"])


def outputs_apply() -> None:
    """Allinea le copie della musica alle uscite scelte (idempotente, ogni 10 s)."""
    ensure_px_sink()
    want = set(selected_outputs())
    sinks = {o["id"]: o for o in sink_outputs()}
    have = copies()
    targets = {sinks[i]["sink"]: sinks[i]["kind"] for i in want if i in sinks}
    for sink, mid in have.items():
        if sink not in targets:
            pactl("unload-module", mid)
    for sink, kind in targets.items():
        if sink not in have:
            lat = 60 if kind == "clubpi" else 250
            pactl("load-module", "module-loopback", f"source={PX_SINK}.monitor", f"sink={sink}",
                  f"latency_msec={lat}", "source_dont_move=true", "sink_dont_move=true",
                  "sink_input_properties=application.name=ClubPi-Musica media.name=Musica")
    # Le sorgenti di musica dove devono stare
    for st in audio_streams()["list"]:
        if st["kind"] in ("plexamp", "ma", "link") and st["sink"] != PX_SINK:
            pactl("move-sink-input", str(st["id"]), PX_SINK)


# ---- DLNA
def ssdp_scan(wait: float = 3.0) -> dict:
    """Ricevitori DLNA (MediaRenderer con AVTransport) sulla rete locale."""
    import socket
    msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\n"
           "ST: urn:schemas-upnp-org:service:AVTransport:1\r\n\r\n").encode()
    sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sk.settimeout(wait)
    found, locs = {}, set()
    try:
        sk.sendto(msg, ("239.255.255.250", 1900))
        sk.sendto(msg, ("239.255.255.250", 1900))
        end = time.time() + wait
        while time.time() < end:
            try:
                data, _ = sk.recvfrom(65535)
            except socket.timeout:
                break
            m = re.search(rb"(?im)^location:\s*(\S+)", data)
            if m:
                locs.add(m.group(1).decode())
    finally:
        sk.close()
    for loc in locs:
        try:
            dev = dlna_describe(loc)
            if dev:
                found[dev["udn"]] = dev
        except Exception:
            pass
    return found


def dlna_describe(loc: str) -> dict | None:
    from urllib.parse import urljoin, urlparse
    with urllib.request.urlopen(loc, timeout=3) as r:
        root = ET.fromstring(r.read())
    ns = {"d": "urn:schemas-upnp-org:device-1-0"}
    dev = root.find("d:device", ns)
    if dev is None:
        return None
    base = (root.findtext("d:URLBase", default="", namespaces=ns) or loc)
    ctl = None
    for sv in root.iter("{urn:schemas-upnp-org:device-1-0}service"):
        if "AVTransport" in (sv.findtext("d:serviceType", default="", namespaces=ns)):
            ctl = urljoin(base, sv.findtext("d:controlURL", default="", namespaces=ns))
    if not ctl:
        return None
    return {"udn": dev.findtext("d:UDN", default=loc, namespaces=ns).replace("uuid:", ""),
            "name": dev.findtext("d:friendlyName", default="DLNA", namespaces=ns),
            "model": " ".join(filter(None, [dev.findtext("d:manufacturer", default="", namespaces=ns),
                                            dev.findtext("d:modelName", default="", namespaces=ns)])),
            "ip": urlparse(loc).hostname, "control": ctl, "location": loc}


def dlna_soap(dev: dict, action: str, args: str = "") -> str:
    body = ('<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{action} xmlns:u="urn:schemas-upnp-org:service:AVTransport:1"><InstanceID>0</InstanceID>{args}'
            f'</u:{action}></s:Body></s:Envelope>').encode()
    req = urllib.request.Request(dev["control"], data=body, method="POST", headers={
        "Content-Type": 'text/xml; charset="utf-8"',
        "SOAPACTION": f'"urn:schemas-upnp-org:service:AVTransport:1#{action}"'})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.read().decode("utf-8", "replace")


def my_ip_for(ip: str) -> str:
    import socket
    sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sk.connect((ip, 9))
        return sk.getsockname()[0]
    finally:
        sk.close()


def stream_url(dev: dict) -> str:
    return f"http://{my_ip_for(dev['ip'])}:{STREAM_PORT}/plexamp.mp3"


def dlna_start(dev: dict) -> None:
    from xml.sax.saxutils import escape
    url = stream_url(dev)
    proto = "http-get:*:audio/mpeg:DLNA.ORG_PN=MP3;DLNA.ORG_OP=00;DLNA.ORG_CI=0;DLNA.ORG_FLAGS=01700000000000000000000000000000"
    didl = ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/"><item id="clubpi" parentID="0" restricted="1">'
            '<dc:title>Plexamp (ClubPi)</dc:title><upnp:class>object.item.audioItem.musicTrack</upnp:class>'
            f'<res protocolInfo="{proto}">{escape(url)}</res></item></DIDL-Lite>')
    dlna_soap(dev, "SetAVTransportURI",
              f"<CurrentURI>{escape(url)}</CurrentURI><CurrentURIMetaData>{escape(didl)}</CurrentURIMetaData>")
    time.sleep(0.5)
    dlna_soap(dev, "Play", "<Speed>1</Speed>")


def dlna_state(dev: dict) -> tuple[str, str]:
    t = dlna_soap(dev, "GetTransportInfo")
    m = dlna_soap(dev, "GetMediaInfo")
    st = re.search(r"<CurrentTransportState>(.*?)<", t)
    uri = re.search(r"<CurrentURI>(.*?)<", m)
    return (st.group(1) if st else "?"), (uri.group(1) if uri else "")


def dlna_check() -> None:
    """Per ogni ricevitore DLNA scelto: se non suona il nostro flusso lo rilancia;
    se suona altro (qualcuno l'ha usato per altro) lo toglie dalle uscite."""
    sel = [o[5:] for o in selected_outputs() if o.startswith("dlna:")]
    if time.time() - _dlna["scan_at"] > (30 if any(u not in _dlna["devices"] for u in sel) else 300):
        _dlna["devices"].update(ssdp_scan())
        _dlna["scan_at"] = time.time()
    for udn in sel:
        dev = _dlna["devices"].get(udn)
        if not dev:
            _dlna["status"][udn] = "non trovato (spento?)"
            continue
        try:
            state, uri = dlna_state(dev)
            if uri and "/plexamp.mp3" not in uri and state == "PLAYING":
                save_state(px_outputs=[o for o in selected_outputs() if o != "dlna:" + udn])
                _dlna["status"][udn] = "usato per altro: tolto"
                continue
            if state != "PLAYING":
                # Se si ferma di continuo (stop dal telecomando, formato non accettato)
                # non insiste: dopo 3 tentativi in 5 minuti lo toglie dalle uscite.
                tries = [t for t in _dlna.setdefault("tries", {}).get(udn, []) if time.time() - t < 300]
                if len(tries) >= 3:
                    save_state(px_outputs=[o for o in selected_outputs() if o != "dlna:" + udn])
                    _dlna["status"][udn] = "si ferma da solo: tolto"
                    continue
                _dlna["tries"][udn] = tries + [time.time()]
                dlna_start(dev)
                _dlna["status"][udn] = "avviato"
            else:
                _dlna["status"][udn] = "in riproduzione"
        except Exception as e:
            _dlna["status"][udn] = f"non risponde ({type(e).__name__})"


def dlna_stop(udn: str) -> None:
    dev = _dlna["devices"].get(udn)
    if dev:
        try:
            state, uri = dlna_state(dev)
            if "/plexamp.mp3" in uri:
                dlna_soap(dev, "Stop")
        except Exception:
            pass
    _dlna["status"].pop(udn, None)


async def outputs_loop():
    """Tiene allineate le uscite della musica (cassa che si ricollega, DLNA da rilanciare)."""
    while True:
        try:
            await asyncio.to_thread(outputs_apply)
            if any(o.startswith("dlna:") for o in selected_outputs()):
                await asyncio.to_thread(dlna_check)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"ClubPi: uscite della musica ({e})", flush=True)
        await asyncio.sleep(10)


async def stream_server():
    """Server HTTP minimo sulla rete locale: serve la musica in MP3 solo ai ricevitori DLNA scelti."""
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        proc = None
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
            line = head.split(b"\r\n", 1)[0].decode("latin-1")
            ip = writer.get_extra_info("peername")[0]
            allowed = {(_dlna["devices"].get(o[5:]) or {}).get("ip") for o in selected_outputs() if o.startswith("dlna:")}
            if ip not in allowed and ip != "127.0.0.1":
                writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            if not line.split(" ")[1:2] or not line.split(" ")[1].startswith("/plexamp.mp3"):
                writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: audio/mpeg\r\nConnection: close\r\n"
                         b"Cache-Control: no-cache\r\nAccept-Ranges: none\r\n"
                         b"transferMode.dlna.org: Streaming\r\n"
                         b"contentFeatures.dlna.org: DLNA.ORG_PN=MP3;DLNA.ORG_OP=00;DLNA.ORG_CI=0;"
                         b"DLNA.ORG_FLAGS=01700000000000000000000000000000\r\n\r\n")
            await writer.drain()
            if line.startswith("HEAD"):
                return
            print(f"ClubPi: flusso DLNA verso {ip}", flush=True)
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "pulse", "-fragment_size", "4096",
                "-i", f"{PX_SINK}.monitor", "-ac", "2", "-ar", "44100", "-c:a", "libmp3lame", "-b:a", "320k",
                "-f", "mp3", "-", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            while True:
                chunk = await proc.stdout.read(8192)
                if not chunk:
                    break
                writer.write(chunk)
                await writer.drain()
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionError):
            pass
        except Exception as e:
            print(f"ClubPi: flusso DLNA ({e})", flush=True)
        finally:
            if proc and proc.returncode is None:
                proc.kill()
                await proc.wait()
            try:
                writer.close()
            except Exception:
                pass

    server = await asyncio.start_server(handle, "0.0.0.0", STREAM_PORT)
    async with server:
        await server.serve_forever()


# ---- Bluetooth (casse): bluetoothctl con agente "senza PIN"
def btctl(*args: str, timeout: float = 25) -> str:
    r = subprocess.run(["bluetoothctl", "--timeout", str(int(timeout) - 2), *args] if args and args[0] == "scan"
                       else ["bluetoothctl", *args], capture_output=True, text=True, timeout=timeout)
    return r.stdout + r.stderr


def bt_devices() -> list[dict]:
    out = []
    paired = {l.split()[1] for l in btctl("devices", "Paired").splitlines() if l.startswith("Device ")}
    conn = {l.split()[1] for l in btctl("devices", "Connected").splitlines() if l.startswith("Device ")}
    for l in btctl("devices").splitlines():
        p = l.split(" ", 2)
        if len(p) == 3 and p[0] == "Device":
            mac, name = p[1], p[2]
            if re.fullmatch(r"[0-9A-F]{2}([-:][0-9A-F]{2}){5}", name.replace("-", ":")):
                continue   # dispositivi senza nome: quasi mai casse
            icon = re.search(r"Icon: (\S+)", btctl("info", mac))
            if icon and not icon.group(1).startswith("audio"):
                continue   # mouse, tastiere, telefoni: qui servono solo casse e cuffie
            out.append({"mac": mac, "name": name, "paired": mac in paired, "connected": mac in conn})
    return sorted(out, key=lambda d: (not d["connected"], not d["paired"], d["name"].lower()))


@app.get("/api/outputs", dependencies=[api])
async def outputs_get(scan: int = 0):
    if scan:
        devs = await asyncio.to_thread(ssdp_scan)
        _dlna["devices"].update(devs)
        _dlna["scan_at"] = time.time()
    sel = selected_outputs()
    sinks = await asyncio.to_thread(sink_outputs)
    active = await asyncio.to_thread(copies)
    lst = [{"id": o["id"], "name": o["name"], "kind": o["kind"], "on": o["id"] in sel,
            "status": ("attiva" if o["sink"] in active else "in attivazione") if o["id"] in sel else ""}
           for o in sinks]
    for o in sel:   # scelte ma assenti (cassa spenta, scheda staccata)
        if o.startswith("sink:") and not any(x["id"] == o for x in lst):
            name = o[5:].replace("bluez_output.", "Bluetooth ").split(".")[0]
            lst.append({"id": o, "name": name, "kind": "bluetooth" if "bluez" in o else "device",
                        "on": True, "status": "non collegata"})
    udns = list(_dlna["devices"]) + [o[5:] for o in sel if o.startswith("dlna:") and o[5:] not in _dlna["devices"]]
    for udn in udns:
        d = _dlna["devices"].get(udn, {"name": "Ricevitore DLNA", "model": ""})
        lst.append({"id": "dlna:" + udn, "name": d["name"], "kind": "dlna", "model": d.get("model", ""),
                    "on": "dlna:" + udn in sel, "status": _dlna["status"].get(udn, "") if "dlna:" + udn in sel else ""})
    return {"list": lst, "selected": sel}


@app.post("/api/outputs", dependencies=[api])
async def outputs_set(body: dict):
    """{"id": "clubpi" | "sink:<nome>" | "dlna:<udn>", "on": bool}"""
    oid, on = str(body.get("id", "")), bool(body.get("on"))
    if not (oid == "clubpi" or oid.startswith("sink:") or oid.startswith("dlna:")):
        raise HTTPException(400, "uscita sconosciuta")
    sel = [o for o in selected_outputs() if o != oid] + ([oid] if on else [])
    save_state(px_outputs=sel)
    await asyncio.to_thread(outputs_apply)
    if oid.startswith("dlna:"):
        if on:
            _dlna["status"][oid[5:]] = "avvio…"
            await asyncio.to_thread(dlna_check)
        else:
            await asyncio.to_thread(dlna_stop, oid[5:])
    return await outputs_get()


@app.get("/api/bluetooth", dependencies=[api])
async def bt_get(scan: int = 0):
    if scan:
        await asyncio.to_thread(btctl, "scan", "on", timeout=12)
    return {"devices": await asyncio.to_thread(bt_devices)}


@app.post("/api/bluetooth", dependencies=[api])
async def bt_set(body: dict):
    """{"mac": "AA:BB:..", "action": "connect|disconnect|forget"}. "connect" abbina,
    rende fidata e collega la cassa (che deve essere in modalità abbinamento la prima volta)."""
    mac, act = str(body.get("mac", "")).upper(), body.get("action")
    if not re.fullmatch(r"[0-9A-F]{2}(:[0-9A-F]{2}){5}", mac):
        raise HTTPException(400, "indirizzo non valido")
    log = ""
    if act == "connect":
        devs = {d["mac"]: d for d in await asyncio.to_thread(bt_devices)}
        if not devs.get(mac, {}).get("paired"):
            log += await asyncio.to_thread(btctl, "--agent=NoInputNoOutput", "pair", mac)
        log += await asyncio.to_thread(btctl, "trust", mac)
        log += await asyncio.to_thread(btctl, "connect", mac)
        ok = "Connection successful" in log or "already connected" in log.lower()
        if ok:
            # la cassa compare come uscita dopo qualche secondo: la si sceglie subito
            for _ in range(10):
                await asyncio.sleep(1)
                sk = next((o for o in await asyncio.to_thread(sink_outputs)
                           if o["kind"] == "bluetooth" and mac.replace(":", "_") in o["sink"]), None)
                if sk:
                    await outputs_set({"id": sk["id"], "on": True})
                    break
        elif "Failed" in log or "not available" in log:
            raise HTTPException(409, "Non collegata: metti la cassa in modalità abbinamento e riprova. "
                                     + log.strip().splitlines()[-1][:120])
    elif act == "disconnect":
        log = await asyncio.to_thread(btctl, "disconnect", mac)
    elif act == "forget":
        log = await asyncio.to_thread(btctl, "remove", mac)
    else:
        raise HTTPException(400, "azione sconosciuta")
    return {"devices": await asyncio.to_thread(bt_devices)}


# ---------------------------------------------------------------- campionamenti
# L'ordine dei pulsanti sta in un file nascosto nella cartella dei campionamenti;
# i file non ancora ordinati finiscono in fondo, in ordine alfabetico.
SAMPLE_MAX_BYTES = 30 * 1024 * 1024
ORDER_FILE = ".clubpi-order.json"
# {"clips": {file: {"vol", "loop", "duck", "group"}}, "solo", "master", "duck", "duck_level",
#  "groups": [{"id", "name", "color"}]}
META_FILE = ".clubpi-clips.json"
# Tavolozza dei gruppi, nell'ordine dei colori dello spettro (rosso, arancio, ambra, giallo,
# lime, verde, verde acqua, ciano, blu, indaco, viola, rosa): una riga di toni chiari, una di
# vivi, una di scuri, poi i neutri dal bianco al nero. Il pannello la mostra in 6 colonne.
_HUES = 12
PALETTE_LIGHT = ["#fca5a5", "#fdba74", "#fcd34d", "#fde047", "#bef264", "#86efac",
                 "#5eead4", "#67e8f9", "#93c5fd", "#a5b4fc", "#c4b5fd", "#f9a8d4"]
PALETTE_VIVID = ["#ef4444", "#f97316", "#f59e0b", "#eab308", "#84cc16", "#22c55e",
                 "#14b8a6", "#06b6d4", "#3b82f6", "#6366f1", "#8b5cf6", "#ec4899"]
PALETTE_DARK = ["#b91c1c", "#c2410c", "#b45309", "#a16207", "#4d7c0f", "#15803d",
                "#0f766e", "#0e7490", "#1d4ed8", "#4338ca", "#6d28d9", "#be185d"]
PALETTE_NEUTRAL = ["#ffffff", "#d1d5db", "#9ca3af", "#6b7280", "#374151", "#000000"]
GROUP_COLORS = PALETTE_LIGHT + PALETTE_VIVID + PALETTE_DARK + PALETTE_NEUTRAL
# Colori delle versioni precedenti: i gruppi che li hanno li tengono finché non li cambi.
LEGACY_COLORS = ["#f2c94c", "#e5534b", "#3fb950", "#58a6ff", "#bc8cff", "#f0883e", "#39c5cf", "#db61a2",
                 "#ffe066", "#ff922b", "#ff6b6b", "#c92a2a", "#f783ac", "#ae3ec9", "#7048e8", "#4263eb",
                 "#1c7ed6", "#0b7285", "#12b886", "#2b8a3e", "#94d82d", "#a9773b", "#5c3d2e",
                 "#ffffff", "#ced4da", "#868e96", "#495057", "#000000"]
sample_procs: dict[str, list[subprocess.Popen]] = {}


_meta_cache: dict = {"mtime": None, "data": {}}


def load_meta(copy: bool = True) -> dict:
    # Letto spesso (ducking ogni 150 ms): rilegge il file solo se è cambiato. Con
    # copy=False restituisce la cache stessa (solo per chi legge e non modifica).
    path = CFG["samples_dir"] / META_FILE
    try:
        mt = path.stat().st_mtime_ns
        if mt != _meta_cache["mtime"]:
            _meta_cache.update(mtime=mt, data=json.loads(path.read_text(encoding="utf-8")))
        m = json.loads(json.dumps(_meta_cache["data"])) if copy else _meta_cache["data"]
    except (OSError, ValueError):
        m = {}
    m.setdefault("clips", {})
    m.setdefault("solo", False)
    m.setdefault("master", 100)
    m.setdefault("duck", True)
    m.setdefault("duck_level", 30)
    m.setdefault("groups", [])
    m.setdefault("favs", [])
    m.setdefault("fav_color", "#f59e0b")
    return m


def save_meta(m: dict) -> None:
    path = CFG["samples_dir"] / META_FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def clips_payload() -> dict:
    m = load_meta()
    files = samples_ordered()
    gids = {g["id"] for g in m["groups"]}
    meta = {}
    for f in files:
        c = {"vol": 100, "loop": False, "duck": True, "group": None, **m["clips"].get(f, {})}
        c.pop("color", None)
        if c["group"] not in gids:
            c["group"] = None
        meta[f] = c
    return {"files": files, "solo": m["solo"], "master": m["master"],
            "duck": m["duck"], "duck_level": m["duck_level"],
            "groups": m["groups"], "colors": GROUP_COLORS, "color_cols": 6,
            "favs": [f for f in m["favs"] if f in set(files)], "fav_color": m["fav_color"],
            "meta": meta, "playing": clips_playing()}


def clips_playing() -> list[str]:
    for f in list(sample_procs):
        sample_procs[f] = [p for p in sample_procs[f] if p.poll() is None]
        if not sample_procs[f]:
            del sample_procs[f]
    return list(sample_procs)


def stop_clips(only: str | None = None) -> None:
    for f, procs in list(sample_procs.items()):
        if only is None or f == only:
            for p in procs:
                if p.poll() is None:
                    p.terminate()
            sample_procs.pop(f, None)


def _order_path() -> Path:
    return CFG["samples_dir"] / ORDER_FILE


def samples_ordered() -> list[str]:
    files = list_audio(CFG["samples_dir"])
    try:
        saved = json.loads(_order_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = []
    present = set(files)
    head = [f for f in saved if f in present]
    return head + [f for f in files if f not in set(head)]


def save_order(files: list[str]) -> None:
    tmp = _order_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(files, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_order_path())


def clean_sample_name(name: str) -> str:
    """Nome di file sicuro: niente percorsi, solo caratteri comuni, estensione audio."""
    name = Path(str(name).replace("\\", "/")).name.strip()
    stem, ext = os.path.splitext(name)
    ext = ext.lower()
    if ext not in AUDIO_EXT:
        raise HTTPException(400, f"formato non supportato ({ext or 'senza estensione'}): "
                                 + ", ".join(sorted(AUDIO_EXT)))
    stem = re.sub(r"[^\w\s.()+-]", "", stem, flags=re.UNICODE).strip(" .")[:80]
    if not stem:
        raise HTTPException(400, "nome non valido")
    return stem + ext


def free_name(name: str) -> str:
    stem, ext = os.path.splitext(name)
    cand, i = name, 2
    while (CFG["samples_dir"] / cand).exists():
        cand, i = f"{stem} ({i}){ext}", i + 1
    return cand


def same_clip(name: str, size: int) -> str | None:
    """Una clip già presente con lo stesso titolo (anche come "titolo (2)") e la stessa dimensione."""
    stem, ext = os.path.splitext(name)
    pat = re.compile(re.escape(stem.lower()) + r"( \(\d+\))?" + re.escape(ext.lower()))
    for f in CFG["samples_dir"].iterdir():
        if f.is_file() and pat.fullmatch(f.name.lower()):
            try:
                if f.stat().st_size == size:
                    return f.name
            except OSError:
                pass
    return None


@app.get("/api/samples/file", dependencies=[api])
async def sample_file(file: str):
    """Il file di una clip, per il preascolto sul dispositivo che ha aperto il pannello."""
    p = safe_child(CFG["samples_dir"], file)
    if not p.is_file():
        raise HTTPException(404, "clip non trovata")
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


_listeners = [0]


@app.get("/api/listen", dependencies=[api])
async def listen():
    """Ascolto di prova: lo stesso audio che va nella stanza (sorgente "clubmic", dopo il
    compressore) in MP3, da suonare nel pannello. Ritardo tipico 1-3 secondi."""
    if _listeners[0] >= 4:
        raise HTTPException(429, "troppi ascolti aperti")
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-fflags", "nobuffer",
        "-f", "pulse", "-fragment_size", "2048", "-i", MIC_SOURCE,
        "-ac", "2", "-ar", "44100", "-c:a", "libmp3lame", "-b:a", "160k",
        "-flush_packets", "1", "-f", "mp3", "-",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    _listeners[0] += 1

    async def gen():
        try:
            while True:
                chunk = await proc.stdout.read(4096)
                if not chunk:
                    break
                yield chunk
        finally:
            _listeners[0] -= 1
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

    return StreamingResponse(gen(), media_type="audio/mpeg",
                             headers={"Cache-Control": "no-cache, no-store", "X-Accel-Buffering": "no"})


@app.get("/api/samples", dependencies=[api])
async def samples():
    return samples_ordered()


@app.post("/api/samples/upload", dependencies=[api])
async def sample_upload(request: Request, name: str):
    """Corpo della richiesta = il file audio; ?name=nome.mp3
    Rifiuta (409) un file con lo stesso titolo e la stessa dimensione di una clip già presente."""
    clean = clean_sample_name(name)
    try:
        declared = int(request.headers.get("content-length", ""))
    except ValueError:
        declared = None
    if declared and (dup := same_clip(clean, declared)):
        raise HTTPException(409, f"già presente come \"{os.path.splitext(dup)[0]}\"")
    target = CFG["samples_dir"] / free_name(clean)
    tmp = target.with_name(f".{target.name}.part")  # estensione non audio: non compare tra i pulsanti
    size = 0
    try:
        with open(tmp, "wb") as fh:
            async for chunk in request.stream():
                size += len(chunk)
                if size > SAMPLE_MAX_BYTES:
                    raise HTTPException(413, "file troppo grande (massimo 30 MB)")
                await asyncio.to_thread(fh.write, chunk)
        if size == 0:
            raise HTTPException(400, "file vuoto")
        if dup := same_clip(clean, size):
            raise HTTPException(409, f"già presente come \"{os.path.splitext(dup)[0]}\"")
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return {"file": target.name, "bytes": size, "samples": samples_ordered()}


@app.post("/api/samples/order", dependencies=[api])
async def sample_order(body: dict):
    """{"files": ["a.wav", "b.mp3", ...]} nell'ordine voluto."""
    present = set(list_audio(CFG["samples_dir"]))
    files = [f for f in body.get("files", []) if isinstance(f, str) and f in present]
    save_order(files)
    return samples_ordered()


@app.post("/api/samples/rename", dependencies=[api])
async def sample_rename(body: dict):
    """{"file": "vecchio.wav", "name": "Applauso"} (l'estensione resta quella del file)."""
    src = safe_child(CFG["samples_dir"], body.get("file", ""))
    new = clean_sample_name(str(body.get("name", "")).strip() + src.suffix)
    if new != src.name:
        new = free_name(new)
        order = samples_ordered()
        rel = str(src.relative_to(CFG["samples_dir"]))
        src.rename(src.with_name(new))
        new_rel = str(src.with_name(new).relative_to(CFG["samples_dir"]))
        save_order([new_rel if f == rel else f for f in order])
        m = load_meta()
        if rel in m["clips"]:
            m["clips"][new_rel] = m["clips"].pop(rel)
        m["favs"] = [new_rel if f == rel else f for f in m["favs"]]
        save_meta(m)
    return samples_ordered()


@app.post("/api/samples/delete", dependencies=[api])
async def sample_delete(body: dict):
    """{"file": "nome.wav"} -> cancella il file."""
    p = safe_child(CFG["samples_dir"], body.get("file", ""))
    if not p.is_file():
        raise HTTPException(400, "non è un file")
    rel = str(p.relative_to(CFG["samples_dir"]))
    order = [f for f in samples_ordered() if f != rel]
    stop_clips(rel)
    p.unlink()
    save_order(order)
    m = load_meta()
    m["clips"].pop(rel, None)
    m["favs"] = [f for f in m["favs"] if f != rel]
    save_meta(m)
    return samples_ordered()


@app.get("/api/clips", dependencies=[api])
async def clips():
    """Clip in ordine, con volume/ripetizione di ognuna, impostazioni e clip in riproduzione."""
    return clips_payload()


@app.post("/api/clips/meta", dependencies=[api])
async def clip_meta(body: dict):
    """{"file": "x.mp3", "vol": 0-150, "loop": bool, "duck": bool, "group": id, "fav": bool}"""
    rel = str(safe_child(CFG["samples_dir"], body.get("file", "")).relative_to(CFG["samples_dir"]))
    m = load_meta()
    c = m["clips"].setdefault(rel, {})
    if "vol" in body:
        c["vol"] = max(0, min(150, int(body["vol"])))
    if "loop" in body:
        c["loop"] = bool(body["loop"])
    if "duck" in body:
        c["duck"] = bool(body["duck"])
    if "group" in body:
        g = body["group"]
        c["group"] = g if g in {x["id"] for x in m["groups"]} else None
    c.pop("color", None)   # il colore per singola clip non esiste più: conta quello del gruppo
    if "fav" in body:
        # Preferiti: una lista ordinata a parte (le clip restano anche nel loro gruppo).
        favs = [f for f in m["favs"] if f != rel]
        if body["fav"]:
            favs.append(rel)
        m["favs"] = favs
    save_meta(m)
    return clips_payload()


@app.post("/api/clips/favs", dependencies=[api])
async def clip_favs(body: dict):
    """{"files": [...]} nuovo ordine dei preferiti."""
    m = load_meta()
    files = set(samples_ordered())
    m["favs"] = [f for f in dict.fromkeys(body.get("files", [])) if f in files]
    save_meta(m)
    return clips_payload()


@app.post("/api/clips/groups", dependencies=[api])
async def clip_groups(body: dict):
    """{"groups": [{"id": "g1", "name": "Jingle", "color": "#f2c94c"}, ...]} nell'ordine voluto.
    Un id nuovo crea il gruppo, uno assente lo cancella (le sue clip restano senza gruppo)."""
    out = []
    for g in body.get("groups", [])[:200]:   # nessun limite pratico
        gid = re.sub(r"[^a-z0-9]", "", str(g.get("id", "")).lower())[:12]
        name = re.sub(r"\s+", " ", str(g.get("name", ""))).strip()[:24]
        color = (g.get("color") if g.get("color") in GROUP_COLORS + LEGACY_COLORS
                 else PALETTE_VIVID[len(out) % len(PALETTE_VIVID)])
        if gid and name and gid not in {x["id"] for x in out}:
            out.append({"id": gid, "name": name, "color": color})
    m = load_meta()
    m["groups"] = out
    ids = {g["id"] for g in out}
    for c in m["clips"].values():
        if c.get("group") not in ids:
            c.pop("group", None)
    save_meta(m)
    return clips_payload()


@app.post("/api/clips/settings", dependencies=[api])
async def clip_settings(body: dict):
    """{"solo": bool, "master": 0-150, "duck": bool, "duck_level": 0-100, "fav_color": "#rrggbb"}:
    una clip alla volta / volume di tutte le clip / musica abbassata durante le clip e a quale
    livello / colore della sezione Preferiti."""
    m = load_meta()
    if body.get("fav_color") in GROUP_COLORS:
        m["fav_color"] = body["fav_color"]
    if "solo" in body:
        m["solo"] = bool(body["solo"])
    if "master" in body:
        m["master"] = max(0, min(150, int(body["master"])))
    if "duck" in body:
        m["duck"] = bool(body["duck"])
    if "duck_level" in body:
        m["duck_level"] = max(0, min(100, int(body["duck_level"])))
    save_meta(m)
    return clips_payload()


@app.post("/api/samples/play", dependencies=[api])
async def sample_play(body: dict):
    """{"file": "nome.wav", "volume": 0-150 (facoltativo), "toggle": bool}
    Volume = volume della clip x volume generale delle clip. Con toggle, se la clip
    sta già suonando la ferma. Con "una alla volta" ferma le altre."""
    p = safe_child(CFG["samples_dir"], body.get("file", ""))
    rel = str(p.relative_to(CFG["samples_dir"]))
    if body.get("toggle") and rel in clips_playing():
        stop_clips(rel)
        return {"ok": True, "stopped": rel, "playing": clips_playing()}
    m = load_meta()
    c = m["clips"].get(rel, {})
    if "volume" in body:
        vol = max(0, min(150, int(body["volume"])))
    else:
        vol = round(c.get("vol", 100) * m["master"] / 100)
    if m["solo"]:
        stop_clips()
    args = ["mpv", "--no-video", "--no-terminal", "--ao=pulse", f"--audio-device=pulse/{MIX_SINK}",
            "--audio-client-name=ClubPi Clip", "--volume-max=150", f"--volume={min(150, vol)}"]
    if c.get("loop"):
        args.append("--loop-file=inf")
    sample_procs.setdefault(rel, []).append(subprocess.Popen(args + [str(p)]))
    return {"ok": True, "playing": clips_playing()}


@app.post("/api/samples/stop", dependencies=[api])
async def sample_stop(body: dict | None = None):
    """Ferma tutte le clip, o solo {"file": "x.mp3"}."""
    stop_clips((body or {}).get("file"))
    return {"ok": True, "playing": clips_playing()}


# ---------------------------------------------------------------- schermo remoto
@app.get("/api/screen", dependencies=[api])
async def screen():
    async with browser.lock:
        page = await browser.ensure_page()
        img = await page.screenshot(type="jpeg", quality=70)
    return Response(img, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.post("/api/screen/click", dependencies=[api])
async def screen_click(body: dict):
    """{"x": 0..1, "y": 0..1} coordinate relative all'immagine."""
    async with browser.lock:
        page = await browser.ensure_page()
        # Coordinate CSS della pagina (con lo zoom di Chromium non coincidono col viewport).
        w, h = await page.evaluate("[innerWidth, innerHeight]")
        await page.mouse.click(float(body["x"]) * w, float(body["y"]) * h)
    return {"ok": True}


@app.post("/api/screen/scroll", dependencies=[api])
async def screen_scroll(body: dict):
    async with browser.lock:
        page = await browser.ensure_page()
        await page.mouse.wheel(0, float(body.get("dy", 400)))
    return {"ok": True}


FOCUS_JS = """
() => {
  const a = document.activeElement;
  const editable = el => el && (el.isContentEditable ||
    (el.tagName === 'INPUT' && !['button','submit','checkbox','radio','hidden'].includes(el.type)) ||
    el.tagName === 'TEXTAREA');
  if (editable(a)) return 'already';
  // Una lista aperta (es. scelta del paese) riceve la ricerca per lettere: non toglierle il fuoco.
  if (a && a !== document.body && a.closest('[role=listbox],[role=combobox],[aria-expanded=true]')) return 'list';
  const vis = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const el = [...document.querySelectorAll('input,textarea,[contenteditable=true]')]
    .find(e => editable(e) && !e.disabled && !e.readOnly && vis(e));
  if (el) { el.focus(); return 'focused'; }
  return 'none';
}
"""


@app.post("/api/screen/type", dependencies=[api])
async def screen_type(body: dict):
    async with browser.lock:
        page = await browser.ensure_page()
        if body.get("text"):
            # Se il tocco non ha centrato un campo, il testo andrebbe perso: metti il
            # cursore nel primo campo visibile.
            try:
                await page.evaluate(FOCUS_JS)
            except Exception:
                pass
            await page.keyboard.type(body["text"], delay=30)
        if body.get("key"):
            await page.keyboard.press(body["key"])
    return {"ok": True}


@app.post("/api/screen/goto", dependencies=[api])
async def screen_goto(body: dict):
    url = body.get("url", "")
    if not url.startswith("https://www.clubhouse.com/") and not url.startswith("https://clubhouse.com/"):
        raise HTTPException(400, "solo link clubhouse.com")
    async with browser.lock:
        page = await browser.ensure_page()
        await page.goto(url)
    return {"ok": True}


@app.post("/api/screen/reload", dependencies=[api])
async def screen_reload():
    async with browser.lock:
        page = await browser.ensure_page()
        await page.reload()
    return {"ok": True}


# ---------------------------------------------------------------- login nativo
# Campi del login ricreati nel pannello. Dipendono dalla pagina di Clubhouse
# (intl-tel-input + input.ch-phone-num): se cambia, resta lo schermo remoto.
PHONE_SEL = "input.ch-phone-num, input[type=tel]"
STATE_JS = """
(phoneSel) => {
  const vis = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const tel = [...document.querySelectorAll(phoneSel)].find(vis);
  const flag = document.querySelector('.selected-flag');
  const inputs = [...document.querySelectorAll('input')].filter(e =>
    vis(e) && !e.disabled && !['hidden','checkbox','radio','button','submit'].includes(e.type));
  return { phone: !!tel, country: flag ? flag.getAttribute('title') : null,
           inputs: inputs.length, url: location.href };
}
"""


async def login_state(page):
    s = await page.evaluate(STATE_JS, PHONE_SEL)
    if s["phone"]:
        step = "phone"
    elif "/signin" in s["url"] and s["inputs"]:
        step = "code"
    elif "/signin" not in s["url"]:
        step = "done"
    else:
        step = "unknown"
    return {"step": step, "country": s["country"], "url": s["url"]}


@app.get("/api/login/state", dependencies=[api])
async def login_get_state():
    if browser.ctx is None:
        return {"step": "off"}
    async with browser.lock:
        return await login_state(await browser.ensure_page())


@app.get("/api/login/countries", dependencies=[api])
async def login_countries():
    async with browser.lock:
        page = await browser.ensure_page()
        return await page.evaluate("""() => [...document.querySelectorAll('li.country:not(.preferred)')]
          .map(li => ({cc: li.dataset.countryCode, dial: li.dataset.dialCode,
                       name: (li.querySelector('.country-name') || li).textContent.trim()}))""")


@app.post("/api/login/phone", dependencies=[api])
async def login_phone(body: dict):
    """{"country": "it", "number": "3331234567", "submit": true}"""
    cc = str(body.get("country", "")).lower()
    number = "".join(ch for ch in str(body.get("number", "")) if ch.isdigit())
    if cc and not (len(cc) == 2 and cc.isalpha()):
        raise HTTPException(400, "paese non valido")
    if not number and body.get("submit", True):
        raise HTTPException(400, "numero mancante")
    async with browser.lock:
        page = await browser.ensure_page()
        if not page.url.startswith("https://www.clubhouse.com/signin"):
            await page.goto(CFG["start_url"])
        tel = page.locator(PHONE_SEL).first
        await tel.wait_for(state="visible", timeout=10000)
        if cc:
            flag = page.locator(".selected-flag").first
            current = await page.evaluate(
                "() => ((document.querySelector('.selected-flag .iti-flag')||{}).className||'').split(/\\s+/)")
            if cc not in current:
                await flag.click()
                item = page.locator(f'li.country[data-country-code="{cc}"]').last
                await item.scroll_into_view_if_needed(timeout=5000)
                await item.click(timeout=5000)
        if number:
            await tel.click()
            await tel.press("Control+a")
            await tel.press("Backspace")
            await tel.press_sequentially(number, delay=40)
        if body.get("submit", True):
            btn = page.locator("button:has-text('Next')").first
            if await btn.count() and await btn.is_enabled():
                await btn.click()
            else:
                await tel.press("Enter")
            await asyncio.sleep(2.5)
        return await login_state(page)


@app.post("/api/login/code", dependencies=[api])
async def login_code(body: dict):
    """{"code": "123456"}"""
    code = "".join(ch for ch in str(body.get("code", "")) if ch.isalnum())
    if not code:
        raise HTTPException(400, "codice mancante")
    async with browser.lock:
        page = await browser.ensure_page()
        field = page.locator("input:visible").first
        await field.wait_for(state="visible", timeout=10000)
        await field.click()
        await page.keyboard.type(code, delay=80)
        await asyncio.sleep(2)
        if (await login_state(page))["step"] == "code":
            await page.keyboard.press("Enter")
            await asyncio.sleep(2.5)
        return await login_state(page)


async def debug_page_or_409():
    """La diagnostica guarda Chromium com'è: se è spento non lo riaccende."""
    if browser.ctx is None:
        raise HTTPException(409, "Chromium è spento")
    return await browser.ensure_page()


@app.get("/api/debug/audio", dependencies=[api])
async def debug_audio():
    """Cosa sta inviando Chromium: tracce del microfono (filtri attivi) e statistiche WebRTC."""
    page = await debug_page_or_409()
    async with browser.lock:
        a = await page.evaluate(AUDIO_STATS_JS)
    await asyncio.sleep(1)
    async with browser.lock:
        b = await page.evaluate(AUDIO_STATS_JS)
    return {"before": a, "after_1s": b}


@app.get("/api/debug/cpu", dependencies=[api])
async def debug_cpu(sec: float = 5):
    """Dove passa il tempo la pagina di Clubhouse: profilo JavaScript di qualche secondo
    (funzioni con più tempo proprio) e metriche di Chromium (script, layout, stili, frame).
    Il profilo osserva e basta: non prende il turno sul browser per tutta la durata."""
    page = await debug_page_or_409()
    cdp = await browser.ctx.new_cdp_session(page)
    try:
        await cdp.send("Performance.enable")
        m0 = {m["name"]: m["value"] for m in (await cdp.send("Performance.getMetrics"))["metrics"]}
        await cdp.send("Profiler.enable")
        await cdp.send("Profiler.setSamplingInterval", {"interval": 1000})
        await cdp.send("Profiler.start")
        await asyncio.sleep(max(1.0, min(sec, 20)))
        prof = (await cdp.send("Profiler.stop"))["profile"]
        m1 = {m["name"]: m["value"] for m in (await cdp.send("Performance.getMetrics"))["metrics"]}
    finally:
        await cdp.detach()
    nodes = {n["id"]: n for n in prof["nodes"]}
    dt = {}
    for nid, d in zip(prof.get("samples", []), prof.get("timeDeltas", [])):
        dt[nid] = dt.get(nid, 0) + d
    agg = {}
    for nid, us in dt.items():
        cf = nodes[nid]["callFrame"]
        k = f'{cf["functionName"] or "(anonima)"} {cf["url"].split("/")[-1][:40]}:{cf["lineNumber"]}'
        agg[k] = agg.get(k, 0) + us
    total = sum(agg.values()) or 1
    anims = []
    for fr in page.frames:
        try:
            for a in await fr.evaluate(ANIM_JS):
                anims.append({**a, "frame": fr.url[:80]})
        except Exception:
            pass
    keys = ["TaskDuration", "ScriptDuration", "LayoutDuration", "RecalcStyleDuration",
            "LayoutCount", "RecalcStyleCount", "Frames", "JSHeapUsedSize", "Nodes", "JSEventListeners"]
    return {"secondi": sec,
            "delta": {k: round(m1.get(k, 0) - m0.get(k, 0), 3) for k in keys},
            "ora": {k: m1.get(k) for k in ("JSHeapUsedSize", "Nodes", "JSEventListeners", "Documents", "Frames")},
            "animazioni": anims[:40], "eco": CFG["eco"],
            "top": [(k, round(v / total * 100, 1)) for k, v in sorted(agg.items(), key=lambda x: -x[1])[:8]]}


@app.get("/api/debug/page", dependencies=[api])
async def debug_page(x: float | None = None, y: float | None = None, q: str | None = None):
    """Pulsanti e link visibili nella pagina (o gli elementi nel punto x,y, o quelli
    che corrispondono al selettore q): serve ad adattare ClubPi se Clubhouse cambia."""
    page = await debug_page_or_409()
    async with browser.lock:
        return await _debug_page(page, x, y, q)


async def _debug_page(page, x, y, q):
    if q:
        return await page.evaluate("""(q) => ({w: innerWidth, h: innerHeight, dpr: devicePixelRatio,
          items: [...document.querySelectorAll(q)].slice(0, 60).map(e => { const r = e.getBoundingClientRect();
            const p = e.parentElement;
            return {tag: e.tagName.toLowerCase(), x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height),
              aria: e.getAttribute('aria-label'), parent: p && p.tagName.toLowerCase(), pcls: p && String(p.className).slice(0, 60),
              pcursor: p && getComputedStyle(p).cursor, text: (e.innerText || '').trim().slice(0, 30)}; }) })""", q)
    if x is not None and y is not None:
        return await page.evaluate("""([x, y]) => document.elementsFromPoint(x, y).slice(0, 8).map(e => ({
          tag: e.tagName.toLowerCase(), cls: String(e.className && e.className.baseVal !== undefined ? e.className.baseVal : e.className).slice(0, 80),
          role: e.getAttribute('role'), aria: e.getAttribute('aria-label'), text: (e.innerText || '').trim().slice(0, 40),
          cursor: getComputedStyle(e).cursor }))""", [x, y])
    return await page.evaluate("""() => {
      const vis = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
      return { url: location.href, title: document.title,
        items: [...document.querySelectorAll('button,a,[role=button],[role=menuitem],h1,h2,h3')].filter(vis)
          .slice(0, 120).map(e => ({tag: e.tagName.toLowerCase(), text: (e.innerText || '').trim().slice(0, 60),
            aria: e.getAttribute('aria-label'), href: e.getAttribute('href'),
            y: Math.round(e.getBoundingClientRect().top)})) };
    }""")


# Schermo remoto dentro il pannello: noVNC servito dalla stessa origine del pannello
# (niente porta in più) e un ponte WebSocket -> VNC (x11vnc su 127.0.0.1:5900),
# protetto dallo stesso token.
NOVNC_DIR = Path(os.environ.get("CLUBPI_NOVNC_DIR", "/usr/share/novnc"))
if NOVNC_DIR.is_dir():
    app.mount("/novnc", StaticFiles(directory=NOVNC_DIR, html=True), name="novnc")


@app.websocket("/vncws")
async def vnc_ws(ws: WebSocket):
    if not hmac.compare_digest(
            (ws.query_params.get("token") or "").encode(), CFG["token"].encode()):
        await ws.close(code=4401)
        return
    asked = ws.scope.get("subprotocols") or []
    await ws.accept(subprotocol="binary" if "binary" in asked else None)
    try:
        reader, writer = await asyncio.open_connection(
            "127.0.0.1", int(os.environ.get("CLUBPI_VNC_RFB_PORT", "5900")))
    except OSError:
        await ws.close(code=1011)
        return

    async def to_vnc():
        try:
            while True:
                msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                data = msg.get("bytes") or (msg.get("text") or "").encode()
                if data:
                    writer.write(data)
                    await writer.drain()
        finally:
            writer.close()

    async def to_browser():
        while True:
            data = await reader.read(65536)
            if not data:
                break
            await ws.send_bytes(data)

    tasks = [asyncio.create_task(to_vnc()), asyncio.create_task(to_browser())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        try:
            await ws.close()
        except Exception:
            pass


@app.get("/api/vnc", dependencies=[api])
async def vnc_info():
    """Password di noVNC (porta 8444 via tailscale serve), per il link del pannello."""
    p = Path(os.environ.get("CLUBPI_VNC_PASSFILE", HOME / ".config/clubpi/vnc.pass"))
    return {"port": int(os.environ.get("CLUBPI_VNC_PORT", "8444")),
            "password": p.read_text().strip() if p.exists() else "",
            "width": CFG["viewport_w"], "height": CFG["viewport_h"],
            "embedded": NOVNC_DIR.is_dir()}


# ---------------------------------------------------------------- Home Assistant (MQTT)
async def mqtt_state() -> dict:
    a, r = await asyncio.gather(audio_snap.get(max_age=4), room_snap.get(max_age=4))
    room, streams = r["room"], a["streams"]
    px, lk, ma = plexamp_summary(a["px"], streams), a["link"] or {}, ma_summary(streams)
    if px.get("state") == "playing":
        music = " – ".join(x for x in (px.get("artist"), px.get("title")) if x) or "Plexamp"
    elif lk.get("state") == "playing":
        music = lk.get("title") or "Link"
    elif ma["state"] == "playing":
        music = "Music Assistant"
    else:
        music = ""
    return {"in_room": room["in_room"], "connected": room["connected"], "on_stage": room["on_stage"],
            "room": room["title"] or "", "onair": not a["mic_muted"] and room["mic"] == "live",
            "master": streams["master"], "music": music[:250], "clips": len(clips_playing()),
            "duck": bool(load_meta(copy=False).get("duck", True))}


def mqtt_clips() -> list[str]:
    """Nomi delle clip per il selettore di Home Assistant (senza estensione)."""
    return list(dict.fromkeys(os.path.splitext(f)[0] for f in samples_ordered()))


async def mqtt_command(name: str, payload: str) -> None:
    on = payload.upper() in ("ON", "1", "TRUE")
    if name == "onair":
        await onair({"on": on})
    elif name == "duck":
        await clip_settings({"duck": on})
    elif name == "master":
        await mixer_set({"master": int(float(payload))})
    elif name == "stop_clips":
        stop_clips()
    elif name == "clip":
        f = next((f for f in samples_ordered() if os.path.splitext(f)[0] == payload), None)
        if f is None:
            raise HTTPException(404, f"clip {payload!r} non trovata")
        await sample_play({"file": f})
    else:
        return
    invalidate_snapshots()


MQTT_HOOKS = {"state": mqtt_state, "clips": mqtt_clips, "command": mqtt_command}


@app.exception_handler(Exception)
async def generic_error(_req, exc):
    return JSONResponse({"detail": str(exc)}, status_code=500)
