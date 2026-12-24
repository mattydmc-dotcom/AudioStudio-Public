# AudioStudio Home — Carbon Premium (collaudo)
Launcher autonomo, non modifica gli altri moduli né il loro catalogo. Non include i binari dei programmi e non scarica o installa nulla.

## Collaudo senza nuova build
1. Apri **Avvia-Home.cmd**.
2. Quando richiesto, incolla il percorso della cartella sorgente di Music Library già preparata (contiene `.portable-build`, non è la cartella Downloads).
3. Al primo clic su una scheda, seleziona il file .exe oppure l'avvio .cmd/.bat del programma già presente. I collegamenti sono salvati in `Launcher/DATA/home.json`, non nel registro. L'avvio usa la directory del programma.
4. **Aggiungi software** registra un collegamento esterno; **Organizza** consente di ricollegare, riordinare, assegnare categorie o rimuovere schede. Nessun file audio o programma viene cancellato.
5. Ricerca e temi chiaro/scuro sono locali. I percorsi sotto la radice della suite vengono salvati relativamente; quelli esterni restano assoluti e possono essere ricollegati.

I nove moduli sono preconfigurati come schede, non come eseguibili: Mix e DJ sono in sviluppo, e nessun percorso viene presunto o avviato automaticamente. Il pulsante di ritorno alla Home nei singoli software verrà collegato nel loro restyling; questo sprint non cambia i software esistenti. Audio Editor escluso; Audacity e DJ.Studio sono collegamenti esterni. Nessun intervento sui motori.

Il modello locale si verifica con `python home.py --self-test` (non richiede Qt). UI/avvio reali su Windows da collaudare. Font Jost distribuito con SIL OFL, vedere assets/OFL.txt.

## Music Library integrata — collaudo Carbon (sprint 2)
- Chiudere prima Music Library autonoma e la Home. Sostituire **solo** i file del Launcher aggiornato, senza cancellare Launcher/DATA.
- Avviare lo stesso Avvia-Home.cmd con la stessa preparazione locale precedente. Cliccare Music Library: se il collegamento precedente punta al sorgente compatibile, lo apre direttamente. Altrimenti selezionare la **cartella sorgente** estratta dal commit stabile degli archivi episodio: https://github.com/mattydmc-dotcom/AudioStudio-Music-Library-Public/archive/cc73746d56cf09666eaf41613e6104019d3c9602.zip
- Il controllo della versione impedisce di caricare un frontend diverso da quello collaudato. Non scarica nulla automaticamente, non installa nulla. Il catalogo è quello di collaudo della preparazione scelta, non quello stabile; audio e catalogo stabile non vengono modificati.
- Il pulsante con la casetta torna alla Home, conservando la pagina Music Library, la selezione e il player. Chiudendo la finestra si chiudono i servizi della libreria. Le altre schede continuano a lanciare i programmi separatamente finché non saranno integrate.
- Carbon champagne chiaro/scuro, menu verticale, analisi locale e consultazione visiva Beatport con conferma invariata. Le fonti precedenti non sono esposte dal canale della suite; la copertina locale rimane selezionabile.
- Il codice sorgente e le impostazioni del motore autonomo non vengono riscritti. Nessuna nuova build necessaria. Verifica Qt e grafica su Windows ancora da eseguire.

## Player integrato — Carbon Soft Mint (collaudo)
- Source ZIP: https://github.com/mattydmc-dotcom/AudioStudio-Player/archive/11f6e7d5d9c9709afbf5383f2168b84c394db300.zip
- Estrai il sorgente in una nuova cartella. Chiudi il Player autonomo e la Home. Aggiorna Launcher conservando DATA.
- Se il runtime precedente non ha già mutagen e imageio-ffmpeg, esegui una sola volta **Prepara-Player.cmd** indicando la stessa cartella Music Library preparata. Scarica due pacchetti fissati in Launcher/PlayerDeps, senza installare nulla nel sistema o ricompilare. Non necessita di GitHub Actions. Internet solo per questa preparazione, poi funziona offline.
- Avvia la Home, clicca Player, seleziona la cartella sorgente estratta (contiene player.py). Le sette sorgenti motore vengono verificate prima di caricarle. Il tasto Home conserva il player e la coda; il Player gestisce l'apertura file da Explorer tramite il protocollo originale quando è già aperto nella suite.
- Tre modalità Carbon: Grande, Compatto (520 × 440; playlist espansa 650 px) e Mini (420 × 150). I tre pulsanti in testata (Grande, Compatto, Mini) cambiano layout senza ricreare il motore; Compatto è la modalità iniziale della suite e del Player autonomo (salvo avvio Mini scelto esplicitamente); la casetta ripristina le dimensioni della Home. Il pin mantiene il Player in primo piano.
- **Avvia-Player.cmd** apre il Player Carbon autonomo, senza avviare la Home, in modalità Compatto (Mini selezionabile come avvio nelle impostazioni). Usa lo stesso runtime, il sorgente verificato e le preferenze in Launcher/DATA/player-settings.json. Il protocollo originale inoltra i nuovi file alla finestra già aperta, che riproduce il nuovo brano e richiede il primo piano a Windows mantenendo la modalità scelta. Il passaggio automatico al brano successivo non ruba il focus.
- Per l'associazione: nel Player, Impostazioni → Registra AudioStudio Player in Windows; conferma e scegli manualmente **AudioStudio Player (Carbon)** nelle app predefinite. La registrazione di collaudo usa pythonw.exe del runtime portable e un ProgID distinto, senza sovrascrivere quello precedente. Se pythonw manca, il collaudo dell'associazione richiede il pacchetto eseguibile finale. Non spostare il Launcher/runtime dopo la registrazione; se necessario registralo di nuovo.
- Riproduzione, playlist, metadati, waveform, drag & drop, seek, ±10s, volume, casuale/ripeti e media keys riusano il motore precedente. L'eseguibile stabile precedente resta intatto e la nuova versione è ancora in collaudo sorgente; l'EXE finale sarà compilato solo dopo il test.
- Collaudo Windows necessario prima di consolidare il modulo.
