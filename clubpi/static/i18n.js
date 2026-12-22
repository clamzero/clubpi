// Lingua del pannello. I testi nel codice sono in italiano; qui c'è la traduzione inglese.
// T('testo') restituisce il testo nella lingua scelta; T('… {0} …', x) sostituisce i segnaposto.
// I messaggi del server (errori, nomi delle uscite…) passano da T() quando arrivano al pannello:
// quelli con parti variabili sono in I18N_PATTERNS.
// Per aggiungere una lingua: un altro dizionario come I18N_EN e una voce in I18N_LANGS.

const I18N_LANGS = {it: 'Italiano', en: 'English'};
const LANG = (() => {
  const saved = localStorage.getItem('clubpi_lang');
  if (saved && saved in I18N_LANGS) return saved;
  return (navigator.language || 'en').toLowerCase().startsWith('it') ? 'it' : 'en';
})();
document.documentElement.lang = LANG;

const I18N_EN = {
  // ---------------------------------------------------------------- generali
  'Annulla': 'Cancel', 'Salva': 'Save', 'Sì': 'Yes', 'Entra': 'Join', 'Avanti': 'Next',
  'Cancella': 'Delete', 'Invia': 'Send', 'Colore': 'Colour',
  'Errore: {0}': 'Error: {0}',
  'Token di ClubPi': 'ClubPi token',
  'Lo stampa ./clubpi.sh status sul computer di ClubPi.': './clubpi.sh status prints it on the ClubPi computer.',
  '⚠ ClubPi è FUORI ONDA: in stanza non si sente. Tocca il pulsante in Diretta.':
    '⚠ ClubPi is OFF AIR: the room can\'t hear it. Tap the button in Live.',
  '🎚 Diretta': '🎚 Live', '🎛 Clip': '🎛 Clips', '👤 Account': '👤 Account',
  'Lingua': 'Language', 'Schede': 'Tabs',
  '⚠ Connessione persa': '⚠ Connection lost', 'ClubPi rientra nella stanza…': 'ClubPi is rejoining the room…',
  '🎙 IN ONDA': '🎙 ON AIR', 'La stanza ti sente · tocca per chiudere': 'The room hears you · tap to close',
  'Entra in una stanza da Account': 'Join a room from Account',
  "L'audio di ClubPi passa · tocca per silenziarlo": 'ClubPi audio is passing · tap to mute it',
  'In ascolto': 'Listening', "Non sei sul palco · tocca per silenziare l'audio": 'You are not on stage · tap to mute the audio',
  '◐ A metà': '◐ Half open', "L'audio di ClubPi è silenziato": 'ClubPi audio is muted',
  'Il microfono in Clubhouse è chiuso': 'The Clubhouse microphone is closed',
  'tocca per andare in onda': 'tap to go on air', '🔕 FUORI ONDA': '🔕 OFF AIR', 'Tocca per andare in onda': 'Tap to go on air',
  'Una sorgente alla volta': 'One source at a time',
  'Quando ne parte una, le altre vanno in pausa': 'When one starts, the others pause',
  'Una clip alla volta': 'One clip at a time', 'Una clip che parte ferma le altre': 'A clip that starts stops the others',
  '🔉 Musica sotto le clip': '🔉 Music under clips', 'La musica si abbassa mentre suona una clip': 'Music is lowered while a clip plays',
  'Brano precedente': 'Previous track', 'Brano successivo': 'Next track', 'Riproduci o pausa': 'Play or pause',
  'Ferma': 'Stop', 'Casuale': 'Shuffle', 'Ripeti': 'Repeat', 'Cancella un carattere': 'Delete a character',

  // ---------------------------------------------------------------- Diretta
  'Clubhouse dice:': 'Clubhouse says:', "Chiudi l'avviso": 'Dismiss',
  'Controlli separati': 'Separate controls',
  'Audio di ClubPi (musica e clip) verso Clubhouse': 'ClubPi audio (music and clips) to Clubhouse',
  "Microfono dell'account in Clubhouse": "The account's microphone in Clubhouse",
  'Non sei sul palco': 'You are not on stage',
  'Segnale nel mix': 'Signal in the mix', 'Segnale verso la stanza': 'Signal to the room',
  'Livello in uscita': 'Output level', 'silenzio': 'silence',
  "🎧 Ascolta qui l'uscita": '🎧 Listen to the output here',
  '🎧 In ascolto · tocca per smettere': '🎧 Listening · tap to stop',
  'Senti quello che arriva alla stanza, con 1-3 secondi di ritardo. Se sei anche tu nella stanza usa le cuffie.':
    'You hear what reaches the room, 1-3 seconds late. If you are in the room too, use headphones.',
  'Ascolto non riuscito: {0}': 'Could not listen: {0}', 'Ascolto interrotto': 'Listening stopped',
  'Stanza': 'Room', 'In stanza': 'In a room', ' · connessione persa': ' · connection lost',
  ' · sul palco': ' · on stage', ' · ascolto': ' · listening', 'Fuori dalle stanze': 'Not in a room',
  'connessione persa': 'connection lost', 'sul palco': 'on stage', 'in ascolto': 'listening', 'fuori': 'out',
  '🎤  APERTO · tocca per chiudere': '🎤  OPEN · tap to close',
  '🔕  CHIUSO · tocca per aprire': '🔕  CLOSED · tap to open',
  'In ascolto: non sei sul palco': 'Listening: you are not on stage',
  'Non sei in una stanza': 'You are not in a room',
  '🔇  SILENZIATO · tocca per mandarlo': '🔇  MUTED · tap to send it',
  '🎵  PASSA · tocca per silenziare': '🎵  PASSING · tap to mute',
  '● IN ONDA: la stanza ti sente': '● ON AIR: the room hears you',
  '⚠ ClubPi non è più collegato alla stanza: rientro in corso…': '⚠ ClubPi lost the room: rejoining…',
  '○ Non sei in una stanza (vai in Account)': '○ You are not in a room (go to Account)',
  '○ Sei in ascolto, non sul palco': '○ You are listening, not on stage',
  '○ Non in onda: 1 e 2 sono chiusi': '○ Not on air: 1 and 2 are closed',
  "○ Non in onda: l'audio di ClubPi è silenziato": '○ Not on air: ClubPi audio is muted',
  '○ Non in onda: il microfono in Clubhouse è chiuso': '○ Not on air: the Clubhouse microphone is closed',
  '⚠  Connessione persa · rientro…': '⚠  Connection lost · rejoining…',
  '🎙  IN ONDA · tocca per chiudere': '🎙  ON AIR · tap to close',
  "🔇  Tocca per silenziare l'audio": '🔇  Tap to mute the audio',
  '◐  A metà · tocca per andare in onda': '◐  Half open · tap to go on air',
  '🔕  FUORI ONDA · tocca per andare in onda': '🔕  OFF AIR · tap to go on air',
  'Chiudo…': 'Closing…', 'Vado in onda…': 'Going on air…',

  // ---------------------------------------------------------------- Musica
  'Musica': 'Music', 'Link': 'Link',
  '🌙 Sfuma e pausa': '🌙 Fade and pause', '🌙 Sfumo…': '🌙 Fading…',
  'Volume Plexamp': 'Plexamp volume',
  "Scegli i brani dall'app Plexamp sul telefono: tocca l'icona del lettore e seleziona <b>ClubPi</b>.":
    'Pick tracks in the Plexamp app on your phone: tap the player icon and select <b>ClubPi</b>.',
  '● collegato a ClubPi · nel mix': '● connected to ClubPi · in the mix',
  '● collegato · fuori dalla diretta': '● connected · outside the live mix',
  '● collegato a ClubPi': '● connected to ClubPi',
  '⚠ suona fuori dal mix': '⚠ playing outside the mix',
  '⚠ non risponde (container plexamp)': '⚠ not responding (plexamp container)',
  '⚠ non risponde': '⚠ not responding', '○ spento': '○ off',
  'Riporta Plexamp sulle sue uscite': 'Send Plexamp back to its outputs',
  'Avvia Plexamp': 'Start Plexamp', 'Riavvia Plexamp': 'Restart Plexamp', 'Riavvio…': 'Restarting…',
  'Niente in coda': 'Nothing queued',
  'Volume del lettore ClubPi': 'ClubPi player volume', '🎶 Apri Music Assistant': '🎶 Open Music Assistant',
  "Scegli la musica dall'app o dall'interfaccia di Music Assistant (YouTube Music, Spotify, Plex, radio…) e il lettore <b>ClubPi</b>. Lì puoi anche attivare Spotify Connect e AirPlay per il lettore ClubPi: così suoni direttamente dall'app Spotify o da un iPhone.":
    'Pick music in the Music Assistant app or web interface (YouTube Music, Spotify, Plex, radio…) and choose the <b>ClubPi</b> player. There you can also enable Spotify Connect and AirPlay for the ClubPi player, so you can play straight from the Spotify app or an iPhone.',
  '○ server non raggiungibile': '○ server unreachable', '● ClubPi suona': '● ClubPi is playing',
  '● ClubPi pronto': '● ClubPi ready', '● server attivo': '● server running',
  'In riproduzione sul lettore ClubPi': 'Playing on the ClubPi player', 'In pausa': 'Paused',
  'Lettore ClubPi in attesa': 'ClubPi player waiting',
  'Link o cosa cercare su YouTube': 'Link, or what to search on YouTube',
  '▶ Suona': '▶ Play', '＋ In coda': '＋ Queue', 'Aggiungo…': 'Adding…', 'Carico…': 'Loading…',
  'Volume del link': 'Link volume', 'Togli': 'Remove',
  'Incolla un link (YouTube, YouTube Music, SoundCloud, Bandcamp, Mixcloud, una radio, un file audio, una playlist) o scrivi cosa cercare. Puoi anche usare <b>Condividi → ClubPi</b> da un\'altra app.':
    'Paste a link (YouTube, YouTube Music, SoundCloud, Bandcamp, Mixcloud, a radio stream, an audio file, a playlist) or type what to search. You can also use <b>Share → ClubPi</b> from another app.',
  'Niente in riproduzione': 'Nothing playing', 'brano {0} di {1}': 'track {0} of {1}', ' · in diretta': ' · live',
  'Una sorgente alla volta (le altre vanno in pausa)': 'One source at a time (the others pause)',
  '🔉 abbassata per la clip': '🔉 lowered for a clip', 'in pausa': 'paused',
  '🔊 Dove suona': '🔊 Where it plays', '🔎 Cerca dispositivi': '🔎 Find devices', 'ᛒ Casse Bluetooth': 'ᛒ Bluetooth speakers',
  'In "Dove suona" puoi accendere più uscite insieme: la musica (di qualunque sorgente) è la stessa ovunque. I ricevitori DLNA vanno qualche secondo in ritardo.':
    'In "Where it plays" you can turn on several outputs at once: the music (from any source) is the same everywhere. DLNA receivers lag a few seconds behind.',
  'nella stanza Clubhouse': 'in the Clubhouse room', 'uscita del Pi': 'computer output', 'cerco…': 'searching…',
  'Cerco casse Bluetooth (10 s)… metti la cassa in modalità abbinamento.':
    'Looking for Bluetooth speakers (10 s)… put the speaker in pairing mode.',
  '· collegata': '· connected', '· abbinata': '· paired', 'Scollega': 'Disconnect', 'Collega': 'Connect',
  'Dimenticare "{0}"?': 'Forget "{0}"?', 'Per usarla di nuovo andrà abbinata da capo.': 'To use it again you will have to pair it again.',
  'Dimentica': 'Forget', '🔎 Cerca casse': '🔎 Find speakers', 'Nessuna cassa trovata.': 'No speakers found.',

  // ---------------------------------------------------------------- compressore e mixer
  'Compressore': 'Compressor',
  'Livella il volume di musica e clip prima della stanza. Il misuratore "verso la stanza" mostra il risultato.':
    'Evens out the volume of music and clips before the room. The "to the room" meter shows the result.',
  '{0}: {1}. Il misuratore "verso la stanza" mostra il risultato.': '{0}: {1}. The "to the room" meter shows the result.',
  'Volume generale del mix': 'Overall mix volume', 'nel mix': 'in the mix', 'Porta nel mix': 'Move into the mix',
  'Le altre sorgenti (clip, AirPlay…) compaiono qui mentre suonano.': 'Other sources (clips, AirPlay…) show up here while they play.',

  // ---------------------------------------------------------------- Clip
  '⬆ Carica': '⬆ Upload', '✎ Modifica': '✎ Edit', '✓ Fine': '✓ Done',
  '⏹ Ferma tutte le clip': '⏹ Stop all clips', 'Volume di tutte le clip': 'Volume of all clips',
  'Una alla volta: sì': 'One at a time: yes', 'Una alla volta: no': 'One at a time: no',
  '🔉 Musica sotto le clip: sì': '🔉 Music under clips: yes', '🔉 Musica sotto le clip: no': '🔉 Music under clips: no',
  'Livello della musica durante le clip': 'Music level during clips',
  'Tocca una clip per farla partire, toccala di nuovo per fermarla. Con "Musica sotto le clip" Plexamp si abbassa mentre suona una clip e torna su quando finisce. In "Modifica" le clip sono divise per gruppo (si ordinano dentro il gruppo): ⭐ le aggiunge ai Preferiti, poi volume, ripetizione 🔁, gruppo e 🔉; in fondo i gruppi (nome, colore, ordine).':
    'Tap a clip to start it, tap it again to stop it. With "Music under clips" the music is lowered while a clip plays and comes back up when it ends. In "Edit" clips are split by group (you reorder them within the group): ⭐ adds them to Favourites, then volume, repeat 🔁, group and 🔉; at the bottom, the groups (name, colour, order).',
  '⭐ Preferiti': '⭐ Favourites', 'Senza gruppo': 'No group', 'Tutte': 'All',
  'Nessuna clip. Tocca "Carica" (mp3, wav, ogg, opus, flac, m4a, aac; massimo 30 MB).':
    'No clips. Tap "Upload" (mp3, wav, ogg, opus, flac, m4a, aac; up to 30 MB).',
  'Nessuna clip.': 'No clips.',
  'Togli dai preferiti': 'Remove from favourites', 'Aggiungi ai preferiti': 'Add to favourites',
  'Tieni premuto e trascina per spostare': 'Press and hold, then drag to move',
  'Nuovo nome della clip': 'New clip name', 'Cancellare "{0}"?': 'Delete "{0}"?',
  'Il file viene eliminato dal Pi.': 'The file is deleted from the computer.',
  'Nessun gruppo': 'No group', '🔁 sì': '🔁 yes', '🔁 no': '🔁 no', '🔉 sì': '🔉 yes', '🔉 no': '🔉 no',
  'Preascolto solo qui (la stanza non sente)': 'Preview here only (the room does not hear it)',
  'Suona nella stanza': 'Play in the room', 'Preascolto non riuscito: {0}': 'Preview failed: {0}',
  '▾ Apri tutti': '▾ Open all', '▸ Chiudi tutti': '▸ Close all',
  'Metti in ordine alfabetico le clip di questa sezione': 'Sort the clips in this section alphabetically',
  'Colore dei Preferiti': 'Favourites colour', 'Colore del gruppo "{0}"': 'Colour of group "{0}"',
  'Nome del gruppo': 'Group name', 'Cancellare il gruppo "{0}"?': 'Delete group "{0}"?',
  'Le clip restano, senza gruppo.': 'The clips stay, without a group.',
  'Nessun preferito: tocca ☆ su una clip.': 'No favourites: tap ☆ on a clip.',
  'Gruppo vuoto: scegli questo gruppo dal menu di una clip.': 'Empty group: choose this group from a clip\'s menu.',
  '＋ Nuovo gruppo': '＋ New group', 'Nuovo gruppo': 'New group', 'Nome (es. Jingle, Effetti, Sigle)': 'Name (e.g. Jingles, Effects, Themes)',
  'Caricamento {0}/{1}: {2}': 'Uploading {0}/{1}: {2}',
  'Caricate {0} clip': 'Uploaded {0} clips', 'Caricate {0} su {1}': 'Uploaded {0} of {1}', ' · {0} già presenti': ' · {0} already there',
  'Clip già presente: non caricata': 'Clip already there: not uploaded', '{0} clip già presenti: non caricate': '{0} clips already there: not uploaded',

  // ---------------------------------------------------------------- Account: stanza
  'Cerca una stanza, un club, una persona': 'Search for a room, a club, a person', 'Cerca': 'Search',
  '🔴 Stanze attive ora': '🔴 Live rooms now', 'Oppure con il link': 'Or with the link',
  'Incolla il link della stanza': 'Paste the room link', 'Incolla': 'Paste',
  'Entra nella stanza': 'Join the room', 'Esci dalla stanza': 'Leave the room',
  '📲 Installa ClubPi sul telefono': '📲 Install ClubPi on your phone',
  'Va bene anche il messaggio di condivisione intero: il link lo trovo io.': 'The whole share message is fine too: I will find the link.',
  'Entro nella stanza…': 'Joining the room…',
  'Apro il link ed entro (fino a 40 secondi con i link di invito).': 'Opening the link and joining (up to 40 seconds with invite links).',
  'ClubPi è già in questa stanza.': 'ClubPi is already in this room.',
  'ClubPi è già in questa stanza ({0}).': 'ClubPi is already in this room ({0}).',
  'Dentro · {0}.': 'In · {0}.', 'Dentro: {0} · {1}.': 'In: {0} · {1}.',
  'sul palco, microfono aperto': 'on stage, microphone open', 'sul palco, microfono chiuso': 'on stage, microphone closed',
  'Non sono riuscito a entrare: apri lo schermo remoto per vedere cosa chiede Clubhouse.':
    'Could not join: open the remote screen to see what Clubhouse is asking.',
  'Non sono riuscito a entrare ({0}): apri lo schermo remoto per vedere cosa chiede Clubhouse.':
    'Could not join ({0}): open the remote screen to see what Clubhouse is asking.',
  'Già nella stanza': 'Already in the room', 'Entrato nella stanza': 'Joined the room',
  'Cerco…': 'Searching…', 'Carico le stanze attive…': 'Loading live rooms…',
  'Ricerca non riuscita: {0}': 'Search failed: {0}',
  'Nessuna stanza attiva per "{0}".': 'No live rooms for "{0}".', 'Nessuna stanza attiva nella home.': 'No live rooms on the home page.',
  'Stanza di {0}': "{0}'s room", 'Stanza {0}': 'Room {0}', 'Ci sei': "You're in",
  'Il telefono non permette di leggere gli appunti: incolla a mano': 'Your phone does not allow reading the clipboard: paste by hand',
  'Ancora dentro: usa lo schermo remoto.': 'Still in: use the remote screen.', 'Uscito dalla stanza.': 'Left the room.',
  "Da Clubhouse: Condividi → ClubPi, e l'account entra da solo nella stanza.": 'From Clubhouse: Share → ClubPi, and the account joins the room by itself.',
  'Su iPhone "Condividi → ClubPi" non è possibile: copia il link e usa 📋.': 'On iPhone "Share → ClubPi" is not possible: copy the link and use 📋.',
  'Installa ClubPi (pulsante qui sopra o menu ⋮ del browser → Installa app) per mandargli le stanze con "Condividi".':
    'Install ClubPi (button above, or browser menu ⋮ → Install app) to send it rooms with "Share".',
  'ClubPi installato: ora compare in "Condividi"': 'ClubPi installed: it now shows up in "Share"',
  'Far entrare ClubPi in questa stanza?': 'Have ClubPi join this room?',
  'Suono il link condiviso…': 'Playing the shared link…',
  "Nel testo condiviso non c'è un link di Clubhouse: {0}": 'The shared text has no Clubhouse link: {0}',

  // ---------------------------------------------------------------- Account: accesso
  'Accesso a Clubhouse': 'Clubhouse sign-in', 'Italia +39': 'Italy +39', 'Numero, senza prefisso': 'Number, without country code',
  "Invia il numero e ricevi l'SMS": 'Send the number and get the SMS', 'Codice ricevuto via SMS': 'Code received by SMS',
  'Conferma il codice': 'Confirm the code', 'Cambia numero': 'Change number',
  'Pagina non riconosciuta: usa lo schermo remoto.': 'Page not recognised: use the remote screen.',
  'Accesso fatto.': 'Signed in.', 'Controlla gli SMS e scrivi il codice.': 'Check your SMS and type the code.',
  'Clubhouse non è andato avanti: controlla lo schermo remoto.': 'Clubhouse did not move on: check the remote screen.',
  'Scrivi il numero': 'Type the number', 'Invio del numero…': 'Sending the number…',
  'Scrivi il codice': 'Type the code', 'Verifica del codice…': 'Checking the code…',

  // ---------------------------------------------------------------- Account: Chromium e schermo
  'acceso': 'on', 'spento': 'off', '⏻ Spegni Chromium': '⏻ Turn Chromium off', '⏻ Accendi Chromium': '⏻ Turn Chromium on',
  'Spento non usa CPU né memoria. Il login resta salvato: riacceso è già collegato.':
    'When off it uses no CPU or memory. The login stays saved: once back on it is already signed in.',
  'Si riaccende anche da solo quando entri in una stanza, cerchi le stanze o apri lo schermo.':
    'It also turns back on by itself when you join a room, search for rooms or open the screen.',
  'Chromium spento': 'Chromium off', 'Spegnere Chromium?': 'Turn Chromium off?',
  'ClubPi è in una stanza: spegnendo Chromium esce dalla stanza.': 'ClubPi is in a room: turning Chromium off leaves the room.',
  'Spegni': 'Turn off', 'Accendo Chromium…': 'Turning Chromium on…', 'Spengo Chromium…': 'Turning Chromium off…',
  'Chromium acceso': 'Chromium on',
  'Schermo': 'Screen', '🖥  Mostra lo schermo di Clubhouse': '🖥  Show the Clubhouse screen', '✕  Nascondi lo schermo': '✕  Hide the screen',
  'Schermo di Clubhouse': 'Clubhouse screen',
  '↻ Ricarica la pagina': '↻ Reload the page', '⛶ A schermo intero': '⛶ Full screen', 'Pagina ricaricata': 'Page reloaded',
  'Testo da scrivere nella pagina': 'Text to type into the page', 'Invio': 'Enter', '▲ Su': '▲ Up', '▼ Giù': '▼ Down',
  'Schermo come immagine (se quello sopra non si apre)': 'Screen as an image (if the one above does not open)',

  // ---------------------------------------------------------------- messaggi del server
  'percorso non valido': 'invalid path', 'file non trovato': 'file not found', 'mpv non disponibile': 'mpv not available',
  'token mancante o errato': 'missing or wrong token',
  'Non sei sul palco di una stanza': 'You are not on stage in a room',
  'nessun link clubhouse.com nel testo': 'no clubhouse.com link in the text', 'codice stanza non valido': 'invalid room code',
  "Clubhouse non risponde: l'account non è collegato (vedi Accesso)": 'Clubhouse is not responding: the account is not signed in (see Sign-in)',
  'ClubPi è in una stanza: spegnendo Chromium esce dalla stanza': 'ClubPi is in a room: turning Chromium off leaves the room',
  'cartella vuota': 'empty folder', 'serve file, folder o url': 'file, folder or url needed', 'azione sconosciuta': 'unknown action',
  'scrivi un link o cosa cercare': 'type a link or what to search',
  'non riesco a riprodurre questo link (non supportato, privato o bloccato)': 'cannot play this link (unsupported, private or blocked)',
  'il lettore da link è fermo': 'the link player is stopped',
  "L'audio della stanza non va nel mix: creerebbe un'eco": 'The room audio cannot go into the mix: it would create an echo',
  'profilo sconosciuto': 'unknown preset', 'compressore non attivo (servizio clubpi-dsp)': 'compressor not running (clubpi-dsp service)',
  'Plexamp è un container: riavvialo da Portainer (container plexamp)': 'Plexamp is a container: restart it from Portainer (plexamp container)',
  'uscita sconosciuta': 'unknown output', 'indirizzo non valido': 'invalid address', 'nome non valido': 'invalid name',
  'clip non trovata': 'clip not found', 'troppi ascolti aperti': 'too many listeners open',
  'file troppo grande (massimo 30 MB)': 'file too large (30 MB max)', 'file vuoto': 'empty file', 'non è un file': 'not a file',
  'solo link clubhouse.com': 'clubhouse.com links only', 'paese non valido': 'invalid country',
  'numero mancante': 'number missing', 'codice mancante': 'code missing',
  "Non sei sul palco: l'audio passa, ma la stanza non lo sente": 'You are not on stage: the audio passes, but the room cannot hear it',
  // profili del compressore
  'Spento': 'Off', "audio così com'è": 'audio as it is', 'Solo limitatore': 'Limiter only', 'niente picchi oltre -1 dB': 'no peaks above -1 dB',
  'Leggero': 'Light', "livella un po', suono naturale": 'evens out a little, natural sound', 'Radio': 'Radio',
  'volume costante, più presenza': 'constant volume, more presence', 'Forte': 'Strong', 'tutto allo stesso livello': 'everything at the same level',
  // uscite e flussi
  'ClubPi (diretta)': 'ClubPi (live)', 'Ricevitore DLNA': 'DLNA receiver', 'Stanza (Chromium)': 'Room (Chromium)',
  'attiva': 'active', 'in attivazione': 'starting', 'non collegata': 'not connected', 'avvio…': 'starting…',
  'non trovato (spento?)': 'not found (off?)', 'usato per altro: tolto': 'used for something else: removed',
  'si ferma da solo: tolto': 'keeps stopping: removed', 'avviato': 'started', 'in riproduzione': 'playing',
};

// Messaggi con parti variabili: [espressione, traduzione con $1, $2…]
const I18N_PATTERNS_EN = [
  [/^Clubhouse ha risposto (\S+): (.*)$/s, 'Clubhouse replied $1: $2'],
  [/^stanza "(.*)" non trovata nella home$/s, 'room "$1" not found on the home page'],
  [/^Plexamp non risponde \((.*)\)$/s, 'Plexamp is not responding ($1)'],
  [/^Non collegata: metti la cassa in modalità abbinamento e riprova\. (.*)$/s, 'Not connected: put the speaker in pairing mode and try again. $1'],
  [/^formato non supportato \(senza estensione\): (.*)$/s, 'unsupported format (no extension): $1'],
  [/^formato non supportato \((.*?)\): (.*)$/s, 'unsupported format ($1): $2'],
  [/^già presente come "(.*)"$/s, 'already there as "$1"'],
  [/^non risponde \((.*)\)$/s, 'not responding ($1)'],
  [/^Musica: (.*)$/s, 'Music: $1'],
];

function T(s, ...args) {
  let out = s;
  if (LANG === 'en' && s != null) {
    const k = String(s);
    if (k in I18N_EN) out = I18N_EN[k];
    else if (!args.length) {
      for (const [re, rep] of I18N_PATTERNS_EN) if (re.test(k)) { out = k.replace(re, rep); break; }
    }
  }
  return args.length ? String(out).replace(/\{(\d+)\}/g, (m, i) => args[i] ?? m) : out;
}

// Testi fissi della pagina: nodi di testo, attributi placeholder/title/alt, ed elementi
// con data-i18n-html (testo con dentro dei tag, tradotto tutto insieme).
function translatePage(root = document.body) {
  if (LANG === 'it') return;
  root.querySelectorAll('[data-i18n-html]').forEach(el => {
    const k = el.innerHTML.replace(/\s+/g, ' ').trim();
    if (k in I18N_EN) el.innerHTML = I18N_EN[k];
  });
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: n => n.parentElement && !n.parentElement.closest('script,style,[data-i18n-html]')
      ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT});
  for (let n; (n = walk.nextNode());) {
    const k = n.nodeValue.trim();
    if (k && k in I18N_EN) n.nodeValue = n.nodeValue.replace(k, I18N_EN[k]);
  }
  root.querySelectorAll('[placeholder],[title],[alt],[aria-label]').forEach(el => {
    for (const a of ['placeholder', 'title', 'alt', 'aria-label']) {
      const v = el.getAttribute(a);
      if (v && v in I18N_EN) el.setAttribute(a, I18N_EN[v]);
    }
  });
}
