"""Home Assistant via MQTT (facoltativo).

Attivo solo con CLUBPI_MQTT_HOST in clubpi.env. ClubPi si presenta a Home Assistant
con la discovery MQTT (un dispositivo "ClubPi" con i suoi sensori e comandi), pubblica
lo stato ogni pochi secondi e riceve i comandi su <prefisso>/cmd/<nome>.
--
Home Assistant over MQTT (optional). Enabled only when CLUBPI_MQTT_HOST is set in
clubpi.env: ClubPi announces itself with MQTT discovery, publishes its state every
few seconds and takes commands on <prefix>/cmd/<name>.
"""
import asyncio
import json
import os

IT = os.environ.get("CLUBPI_LANG", "en").lower().startswith("it")


def t(it: str, en: str) -> str:
    return it if IT else en


def config() -> dict | None:
    host = os.environ.get("CLUBPI_MQTT_HOST", "").strip()
    if not host:
        return None
    node = "".join(c for c in os.environ.get("CLUBPI_MQTT_ID", "clubpi").lower() if c.isalnum() or c in "_-")
    return {
        "host": host,
        "port": int(os.environ.get("CLUBPI_MQTT_PORT", "1883")),
        "user": os.environ.get("CLUBPI_MQTT_USER", "") or None,
        "password": os.environ.get("CLUBPI_MQTT_PASSWORD", "") or None,
        "tls": os.environ.get("CLUBPI_MQTT_TLS", "0") == "1",
        "prefix": os.environ.get("CLUBPI_MQTT_PREFIX", "clubpi").strip("/") or "clubpi",
        "discovery": os.environ.get("CLUBPI_MQTT_DISCOVERY", "homeassistant").strip("/") or "homeassistant",
        "node": node or "clubpi",
        "interval": max(2.0, float(os.environ.get("CLUBPI_MQTT_INTERVAL", "5"))),
    }


class Bridge:
    """hooks: state() -> dict (async), clips() -> list[str], command(name, payload) (async)."""

    def __init__(self, loop, hooks: dict, cfg: dict):
        self.loop, self.hooks, self.cfg = loop, hooks, cfg
        p = cfg["prefix"]
        self.t_state, self.t_avail, self.t_cmd = f"{p}/state", f"{p}/status", f"{p}/cmd"
        self.client, self.task = None, None
        self.wake = asyncio.Event()
        self.last_state = None
        self.last_clips = None
        self.connected = False

    # ---------------------------------------------------------------- discovery
    def _device(self) -> dict:
        return {"identifiers": [f"clubpi_{self.cfg['node']}"], "name": "ClubPi",
                "manufacturer": "ClubPi", "model": "Clubhouse on Raspberry Pi"}

    def _entities(self, clips: list[str]) -> dict:
        val = lambda k: "{{ value_json.%s }}" % k
        onoff = lambda k: "{{ 'ON' if value_json.%s else 'OFF' }}" % k
        e = {
            ("binary_sensor", "in_room"): {"name": t("In stanza", "In a room"), "value_template": onoff("in_room"),
                                           "icon": "mdi:account-voice"},
            ("binary_sensor", "connected"): {"name": t("Collegato alla stanza", "Connected to the room"),
                                             "value_template": onoff("connected"), "device_class": "connectivity"},
            ("binary_sensor", "on_stage"): {"name": t("Sul palco", "On stage"), "value_template": onoff("on_stage"),
                                            "icon": "mdi:microphone-variant"},
            ("sensor", "room"): {"name": t("Stanza", "Room"), "value_template": val("room"), "icon": "mdi:forum"},
            ("sensor", "music"): {"name": t("In riproduzione", "Now playing"), "value_template": val("music"),
                                  "icon": "mdi:music"},
            ("sensor", "clips_playing"): {"name": t("Clip in riproduzione", "Clips playing"),
                                          "value_template": val("clips"), "icon": "mdi:play-box-multiple"},
            ("switch", "onair"): {"name": t("In onda", "On air"), "value_template": onoff("onair"),
                                  "command_topic": f"{self.t_cmd}/onair", "icon": "mdi:broadcast"},
            ("switch", "duck"): {"name": t("Abbassa la musica sotto le clip", "Lower music under clips"),
                                 "value_template": onoff("duck"), "command_topic": f"{self.t_cmd}/duck",
                                 "icon": "mdi:volume-low"},
            ("number", "master"): {"name": t("Volume del mix", "Mix volume"), "value_template": val("master"),
                                   "command_topic": f"{self.t_cmd}/master", "min": 0, "max": 150, "step": 1,
                                   "unit_of_measurement": "%", "icon": "mdi:volume-high"},
            ("button", "stop_clips"): {"name": t("Ferma le clip", "Stop clips"),
                                       "command_topic": f"{self.t_cmd}/stop_clips", "icon": "mdi:stop"},
        }
        if clips:
            # Senza stato: HA mostra l'ultima clip scelta (modalità ottimistica).
            e[("select", "clip")] = {"name": t("Suona clip", "Play clip"), "options": clips[:200],
                                     "command_topic": f"{self.t_cmd}/clip", "icon": "mdi:play-circle"}
        return e

    def _publish_discovery(self, clips: list[str]) -> None:
        d, node = self.cfg["discovery"], self.cfg["node"]
        for (comp, obj), conf in self._entities(clips).items():
            conf = {**conf, "unique_id": f"clubpi_{node}_{obj}", "default_entity_id": f"{comp}.clubpi_{obj}",
                    "availability_topic": self.t_avail, "device": self._device()}
            if comp != "button" and "value_template" in conf:
                conf["state_topic"] = self.t_state
            self.client.publish(f"{d}/{comp}/{node}/{obj}/config", json.dumps(conf), qos=1, retain=True)
        if not clips:   # nessuna clip: toglie il selettore
            self.client.publish(f"{d}/select/{node}/clip/config", "", qos=1, retain=True)
        self.last_clips = clips

    # ---------------------------------------------------------------- paho (thread suo)
    def _on_connect(self, client, _userdata, _flags, reason, _props=None):
        if getattr(reason, "is_failure", False):
            print(f"ClubPi MQTT: {t('connessione rifiutata', 'connection refused')} ({reason})", flush=True)
            return
        self.connected = True
        client.subscribe(f"{self.t_cmd}/#", qos=1)
        client.publish(self.t_avail, "online", qos=1, retain=True)
        # discovery e stato vanno ripubblicati a ogni (ri)connessione
        self.last_clips = self.last_state = None
        self.loop.call_soon_threadsafe(self.wake.set)
        print(f"ClubPi MQTT: {t('collegato a', 'connected to')} {self.cfg['host']}:{self.cfg['port']}", flush=True)

    def _on_disconnect(self, *_args):
        if self.connected:
            print(f"ClubPi MQTT: {t('scollegato, riprovo', 'disconnected, retrying')}", flush=True)
        self.connected = False

    def _on_message(self, _client, _userdata, msg):
        name = msg.topic[len(self.t_cmd) + 1:]
        payload = msg.payload.decode("utf-8", "replace").strip()
        asyncio.run_coroutine_threadsafe(self._command(name, payload), self.loop)

    async def _command(self, name: str, payload: str) -> None:
        try:
            await self.hooks["command"](name, payload)
        except Exception as e:
            print(f"ClubPi MQTT: {t('comando', 'command')} {name} ({e})", flush=True)
        self.last_state = None
        self.wake.set()

    # ---------------------------------------------------------------- ciclo di pubblicazione
    async def _run(self) -> None:
        while True:
            try:
                await asyncio.wait_for(self.wake.wait(), self.cfg["interval"])
            except asyncio.TimeoutError:
                pass
            self.wake.clear()
            if not self.connected:
                continue
            try:
                clips = self.hooks["clips"]()
                if clips != self.last_clips:
                    self._publish_discovery(clips)
                state = json.dumps(await self.hooks["state"](), ensure_ascii=False, sort_keys=True)
                if state != self.last_state:
                    self.client.publish(self.t_state, state, qos=0, retain=True)
                    self.last_state = state
            except asyncio.CancelledError:
                raise
            except Exception as e:
                print(f"ClubPi MQTT: {t('stato', 'state')} ({e})", flush=True)
                await asyncio.sleep(5)

    def start(self) -> None:
        import paho.mqtt.client as mqtt   # solo se l'integrazione è attiva
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"clubpi-{self.cfg['node']}")
        if self.cfg["user"]:
            c.username_pw_set(self.cfg["user"], self.cfg["password"])
        if self.cfg["tls"]:
            c.tls_set()
        c.will_set(self.t_avail, "offline", qos=1, retain=True)
        c.on_connect, c.on_disconnect, c.on_message = self._on_connect, self._on_disconnect, self._on_message
        c.reconnect_delay_set(min_delay=2, max_delay=60)
        self.client = c
        c.connect_async(self.cfg["host"], self.cfg["port"], keepalive=60)
        c.loop_start()
        self.task = asyncio.create_task(self._run())

    def stop(self) -> None:
        if self.task:
            self.task.cancel()
        if self.client:
            try:
                self.client.publish(self.t_avail, "offline", qos=1, retain=True).wait_for_publish(2)
            except Exception:
                pass
            self.client.disconnect()
            self.client.loop_stop()


def start(loop, hooks: dict) -> Bridge | None:
    cfg = config()
    if cfg is None:
        return None
    try:
        b = Bridge(loop, hooks, cfg)
        b.start()
        print(f"ClubPi MQTT: {t('attivo', 'enabled')} ({cfg['host']}:{cfg['port']}, "
              f"{t('prefisso', 'prefix')} {cfg['prefix']})", flush=True)
        return b
    except Exception as e:
        print(f"ClubPi MQTT: {t('non avviato', 'not started')} ({e})", flush=True)
        return None
