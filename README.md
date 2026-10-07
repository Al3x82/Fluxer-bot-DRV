# 🍻 DRV Bot · Fluxer

**Monitoraggio server, progressione XP e automazioni per i Drunken Reapers Veterans.**

Un progetto Python per collegare l'infrastruttura di **Arma 3**, **Arma Reforger** e **TeamSpeak 3** alla community Fluxer: stato dei server, giocatori online, profili, classifiche, notizie e messaggi di benvenuto.

Il monitor, il bot a comandi, il servizio news e il listener di benvenuto sono processi separati. PostgreSQL conserva i dati del progetto; un file JSON espone lo stato dei server ai processi locali, senza richiedere un server HTTP aggiuntivo.

> Documentazione allineata al codice dell'archivio del **7 ottobre 2026**. Le differenze tra funzionalità previste e implementazione attuale sono riportate in [Stato e limiti](#stato-e-limiti).

## Indice

- [Funzionalità](#funzionalità)
- [Architettura](#architettura)
- [Installazione](#installazione)
- [Configurazione](#configurazione)
- [Avvio e servizi](#avvio-e-servizi)
- [Comandi Fluxer](#comandi-fluxer)
- [XP e livelli](#xp-e-livelli)
- [News Steam e WordPress](#news-steam-e-wordpress)
- [Benvenuto](#benvenuto)
- [Verifiche e manutenzione](#verifiche-e-manutenzione)
- [Stato e limiti](#stato-e-limiti)

## Funzionalità

| Area | Implementazione |
| --- | --- |
| Arma 3 e Reforger | Query `A2S_INFO` e `A2S_PLAYER`, stato, mappa, conteggio e nomi dei giocatori quando disponibili |
| TeamSpeak 3 | ServerQuery, utenti raggruppati per canale, esclusione dei client Query e degli spacer dal conteggio stanze |
| Stato Fluxer | Un messaggio aggiornato via webhook con sezioni distinte per i tre server |
| Eventi | Transizioni online/offline e ingressi/uscite dei giocatori e degli utenti TeamSpeak |
| Progressione | Sessioni persistenti, XP per intervalli di gioco, limite giornaliero e gradi con nomi DRV |
| Profili Fluxer | Collegamento alle identità di gioco, profilo XP e posizione in classifica |
| Classifiche | Classifica delle identità di gioco e classifica aggregata dei membri Fluxer |
| Interazione tra bot | Autorizzazione dei bot fidati tramite ID configurati nell'ambiente |
| News | Annunci Steam, feed WordPress, deduplicazione, coda e pubblicazione con embed |
| Benvenuto | Saluto personalizzato all'ingresso, richiamo al reclutamento e deduplicazione SQLite |

## Architettura

| Processo | Entrypoint | Responsabilità |
| --- | --- | --- |
| Monitor | [`main.py`](main.py) | Rilevamento server, eventi, sessioni XP, stato JSON e messaggio webhook |
| Bot Fluxer | [`bot_main.py`](bot_main.py) | Connessione Gateway, comandi, profili, collegamenti e classifiche |
| News | [`news_main.py`](news_main.py) | Raccolta Steam/WordPress e pubblicazione nel canale news |
| Benvenuto | [`welcome_main.py`](welcome_main.py) | Gestione degli eventi `GUILD_MEMBER_ADD` e invio del saluto |

**Persistenza:** PostgreSQL per giocatori, transazioni XP, eventi, sessioni, collegamenti e notizie; SQLite per l'elenco dei membri già salutati.

**Stato locale:** `state/drv-state.json` contiene `generated_at` e `servers` (`ARMA3`, `REFORGER`, `TEAMSPEAK`). La scrittura avviene tramite file temporaneo e sostituzione atomica. Il JSON rappresenta l'ultimo stato rilevato; i dati storici restano nel database.

### File principali

| Percorso | Contenuto |
| --- | --- |
| [`env.example`](env.example) | Modello delle variabili d'ambiente da copiare in `.env` |
| [`config/config.yml`](config/config.yml) | Regole XP, parametri rating e feed RSS del monitor |
| [`config/news.yml`](config/news.yml) | Sorgenti e policy del servizio news dedicato |
| [`database/db.py`](database/db.py) | Schema e accesso a PostgreSQL |
| [`monitor/`](monitor/) | Query A2S/TeamSpeak, eventi, formattazione e stato |
| [`fluxer/`](fluxer/) | Client bot, comandi, collegamenti e webhook |
| [`xp/`](xp/) | Sessioni, assegnazione XP, livelli, rating e CLI |
| [`news/`](news/) | Sorgenti, coda persistente e publisher Fluxer |
| [`news_cli.py`](news_cli.py) | Diagnostica e ciclo news manuale |
| [`systemd/drv-bot.service`](systemd/drv-bot.service) | Unità systemd del monitor |
| `state/` | Stato generato, ID del messaggio webhook e database di benvenuto |

## Installazione

Gli esempi assumono un host Ubuntu, un'installazione in `/opt/drv-bot` e l'utente di servizio `drvbot`. Python **3.10 o successivo** è necessario per la sintassi utilizzata. PostgreSQL può trovarsi sullo stesso host o su un host raggiungibile.

### 1. Prerequisiti e codice

```bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-pip postgresql postgresql-client
sudo useradd --system --home /opt/drv-bot --shell /usr/sbin/nologin drvbot
sudo git clone https://github.com/Al3x82/Fluxer-bot-DRV.git /opt/drv-bot
sudo chown -R drvbot:drvbot /opt/drv-bot

cd /opt/drv-bot
sudo -u drvbot python3 -m venv venv
sudo -u drvbot ./venv/bin/python -m pip install --upgrade pip
sudo -u drvbot ./venv/bin/python -m pip install -r requirements.txt
```

Se utente o directory esistono già, riutilizzali e adatta i comandi. Per PostgreSQL remoto non è necessaria l'installazione del server locale.

### 2. Database dedicato

Non riutilizzare il database interno di Fluxer.

```bash
sudo -u postgres psql
```

```sql
CREATE USER drvbot WITH PASSWORD 'SOSTITUIRE_CON_PASSWORD';
CREATE DATABASE drvbot OWNER drvbot;
\q
```

Il codice inizializza le proprie tabelle all'avvio; bot e news aggiungono le strutture specifiche dei rispettivi moduli.

### 3. Ambiente e permessi

```bash
cd /opt/drv-bot
sudo -u drvbot cp env.example .env
sudo nano .env
sudo chmod 600 .env
sudo chown drvbot:drvbot .env
sudo -u drvbot mkdir -p state
```

Il file presente nel repository si chiama **`env.example`**, senza punto iniziale. Sostituire tutti i valori di esempio prima di avviare i processi. I valori con spazi devono essere quotati se si carica il file tramite Bash.

## Configurazione

### Monitor e database

```dotenv
DATABASE_URL=postgresql://drvbot:PASSWORD@127.0.0.1:5432/drvbot
DRV_CONFIG=/opt/drv-bot/config/config.yml

CHECK_INTERVAL=30
FAIL_THRESHOLD=3

ARMA3_ENABLED=true
ARMA3_HOST=127.0.0.1
ARMA3_A2S_PORT=2303

REFORGER_ENABLED=true
REFORGER_HOST=127.0.0.1
REFORGER_A2S_PORT=17777

TS_ENABLED=true
TS_HOST=127.0.0.1
TS_QUERY_PORT=10011
TS_VOICE_PORT=9987

FLUXER_WEBHOOK_URL=https://fluxer.example.org/api/v1/webhooks/ID/TOKEN
STATE_FILE=/opt/drv-bot/state/drv-state.json
MESSAGE_ID_FILE=/opt/drv-bot/state/fluxer_status_message_id
LOG_LEVEL=INFO
```

Gli host e le porte sopra sono esempi. Per Reforger impostare la porta **A2S configurata nel server**: il valore `2001` nel modello non dimostra che la porta di gioco risponda anche alle query. Verificare inoltre la raggiungibilità del ServerQuery TeamSpeak dalla macchina del bot.

`FAIL_THRESHOLD` richiede più query fallite prima di confermare un passaggio offline. Un errore di `A2S_PLAYER` non rende offline un server che risponde a `A2S_INFO`.

### Bot Fluxer

```dotenv
FLUXER_INSTANCE_URL=https://fluxer.example.org
FLUXER_BOT_TOKEN=TOKEN_DEL_BOT
FLUXER_BOT_PREFIX=.
FLUXER_BOT_GUILD_ID=123456789012345678
FLUXER_BOT_ADMIN_IDS=111111111111111111,222222222222222222
FLUXER_BOT_CHANNEL_IDS=333333333333333333
FLUXER_BOT_ALLOW_SELF_LINK=false
FLUXER_BOT_INTENTS=513
FLUXER_GATEWAY_AUTH_STYLE=bot
FLUXER_TRUSTED_BOT_IDS=444444444444444444
```

- `FLUXER_BOT_ADMIN_IDS` abilita i comandi amministrativi per gli ID indicati.
- `FLUXER_BOT_CHANNEL_IDS` limita i comandi ai canali elencati; vuoto significa nessun filtro sui canali.
- `FLUXER_TRUSTED_BOT_IDS` permette ai bot indicati, ad esempio Astrokat, di richiamare i comandi. Restano applicati i filtri community/canale e i controlli admin.
- `FLUXER_BOT_ALLOW_SELF_LINK=false` lascia il collegamento iniziale agli amministratori tramite `.bind`.

Il client ricava API e Gateway dall'istanza. Per un deployment con endpoint separati, configurare`FLUXER_BOT_API_BASE` e `FLUXER_BOT_GATEWAY_URL`. Inserire il token senza il prefisso `Bot `, così è utilizzabile anche dal publisher news.

### News e benvenuto

```dotenv
NEWS_CONFIG=/opt/drv-bot/config/news.yml
FLUXER_NEWS_CHANNEL_ID=555555555555555555

FLUXER_GUILD_ID=123456789012345678
FLUXER_WELCOME_CHANNEL_ID=666666666666666666
FLUXER_RECRUITMENT_CHANNEL_ID=777777777777777777
WELCOME_DB_PATH=/opt/drv-bot/state/welcome.sqlite3
```

Il listener di benvenuto usa **`FLUXER_GUILD_ID`**, mentre il bot a comandi usa **`FLUXER_BOT_GUILD_ID`**: impostare entrambi sulla community prevista. Il benvenuto riutilizza gli endpoint ricavati dal client; `FLUXER_API_URL` e `FLUXER_GATEWAY_URL` sono fallback quando gli endpoint derivati non sono disponibili.

Il bot deve avere accesso ai canali interessati e permessi di lettura/invio; il servizio news deve poter inviare embed. Il benvenuto richiede gli eventi Gateway dei membri.

## Avvio e servizi

### Avvio manuale

Gli script non caricano automaticamente `.env`. Da Bash:

```bash
cd /opt/drv-bot
set -a
source .env
set +a

./venv/bin/python main.py
```

Per gli altri processi, usare terminali separati con lo stesso ambiente:

```bash
./venv/bin/python bot_main.py
./venv/bin/python news_main.py
./venv/bin/python welcome_main.py
```

Ogni comando resta in esecuzione fino a `Ctrl+C`. Evitare di avviare manualmente una seconda copia di un processo già gestito da systemd.

### Monitor con systemd

```bash
sudo cp /opt/drv-bot/systemd/drv-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now drv-bot.service
sudo systemctl status drv-bot.service
sudo journalctl -u drv-bot.service -f
```

L'unità inclusa usa `drvbot`, caricare `.env`, riavviare il processo in caso di uscita e permette la scrittura in `/opt/drv-bot/state`.

### Bot, news e benvenuto con systemd

Il repository contiene soltanto l'unità del monitor. Per gli altri processi si può creare unità distinte basate sul modello seguente:

```ini
[Unit]
Description=DRV Fluxer Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=drvbot
Group=drvbot
WorkingDirectory=/opt/drv-bot
EnvironmentFile=/opt/drv-bot/.env
ExecStart=/opt/drv-bot/venv/bin/python /opt/drv-bot/bot_main.py
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/opt/drv-bot/state

[Install]
WantedBy=multi-user.target
```

| Nome dell'unità da creare | Script in `ExecStart` |
| --- | --- |
| `drv-fluxer-bot.service` | `/opt/drv-bot/bot_main.py` |
| `drv-news.service` | `/opt/drv-bot/news_main.py` |
| `drv-welcome.service` | `/opt/drv-bot/welcome_main.py` |

Salvare le unità in `/etc/systemd/system/`, adattando descrizione e `ExecStart`, poi eseguire:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now drv-fluxer-bot drv-news drv-welcome
```

## Comandi Fluxer

Gli esempi assumono `FLUXER_BOT_PREFIX=.`. Senza configurazione, il parser usa `!`; alcuni messaggi di utilizzo nel codice conservano questo prefisso.

| Comando | Funzione |
| --- | --- |
| `.help` | Elenco dei comandi; include quelli admin per gli utenti autorizzati |
| `.ping` | Verifica della risposta del bot |
| `.xp` | Profilo e XP delle identità collegate |
| `.rank` | Posizione e grado del membro collegato |
| `.leaderboard [arma3\|reforger] [N]` | Sintassi indicata nell'help per la classifica delle identità di gioco; vedi il limite sotto |
| `.fxleaderboard [N]` | Classifica dei membri Fluxer, con XP aggregati delle identità collegate; da 1 a 25 risultati |
| `.whoami` | ID Fluxer e identità collegate |
| `.link <arma3\|reforger> <nome>` | Collegamento autonomo, se abilitato |
| `.unlink <arma3\|reforger>` | Rimozione di un proprio collegamento |
| `.bind <fluxer_id> <arma3\|reforger> <nome>` | Collegamento di un membro, riservato agli admin |
| `.award <arma3\|reforger> <nome> <xp> <motivo>` | Variazione manuale XP, riservata agli admin |

> **Limite della versione:** il dispatcher passa gli argomenti di `.leaderboard` come lista a un metodo che si aspetta un server. Il parsing del filtro e del numero di risultati deve essere corretto. Per una classifica delle identità usa la CLI XP; per i membri collegati usa `.fxleaderboard`.

Alias disponibili: `commands`/`comandi`, `profile`/`profilo`, `posizione`, `top`/`classifica`, `fxtop`/`fxclassifica`, `id`.

### Esempi

```text
.bind 123456789012345678 arma3 Alex
.bind 123456789012345678 reforger Alex
.xp
.rank
.fxleaderboard 10
.award arma3 Alex 50 Partecipazione missione ufficiale
```

Il giocatore deve essere già stato rilevato dal monitor. `.award` accetta importi da **−10000 a +10000**, escluso zero; il primo intero dopo il nome viene interpretato come importo. La transazione è deduplicata tramite l'ID del messaggio e non usa il limite giornaliero degli XP automatici.

Un bot fidato può inviare `.fxleaderboard 10` per richiamare la classifica. La pianificazione appartiene al bot esterno: il progetto non include uno scheduler giornaliero delle classifiche.

## XP e livelli

I valori attuali in [`config/config.yml`](config/config.yml) sono:

```yaml
xp:
  enabled: true
  game_interval_minutes: 30
  game_interval_xp: 10
  session_max_credit_seconds: 30
  session_max_gap_seconds: 90
  daily_cap_timezone: Europe/Rome
  daily_cap: 400
```

Il monitor accredita **10 XP ogni 30 minuti di presenza rilevata in gioco**. Il tempo deriva dai cicli di osservazione; non viene recuperato indiscriminatamente dopo lunghi intervalli senza monitoraggio. Gli intervalli già elaborati e le transazioni sono registrati in PostgreSQL.

Il limite è **400 XP al giorno per identità di gioco**, secondo `Europe/Rome`. Le identità Arma 3 e Reforger sono distinte; la classifica Fluxer ne somma gli XP dopo il collegamento. L'ingresso/uscita e la sola presenza su TeamSpeak non assegnano XP.

Le identità A2S sono costruite con server e nome normalizzato, ad esempio `arma3:alex`. Non sono Steam ID verificati: un cambio di nickname può creare una nuova identità.

### Gradi DRV

| Livello | Grado | XP richiesti |
| --- | --- | ---: |
| 1 | Scheggia | 0 |
| 2 | Falcetto | 200 |
| 3 | Roncola | 500 |
| 4 | Falce | 1000 |
| 5 | Mannaia | 1700 |
| 6 | Aratro | 2700 |
| 7 | Mietitrebbia | 4000 |
| 8 | Trebbia Infernale | 5700 |
| 9 | Flagello dei Campi | 7700 |
| 10 | Leggenda DRV | 10000 |

Le soglie sono definite in [`xp/levels.py`](xp/levels.py). Con soli XP di gioco e senza variazioni manuali, 10000 XP equivalgono teoricamente a **500 ore accreditate**. Il grado dipende dagli XP, non da un controllo diretto delle ore, e non assegna automaticamente un ruolo Fluxer.

Il modulo rating mantiene un punteggio separato: iniziale **1000**, minimo **0**, massimo **3000**. Questa versione non lo modifica automaticamente in base alla presenza o ai risultati delle partite.

## News Steam e WordPress

Il servizio dedicato usa [`config/news.yml`](config/news.yml):

| Sorgente | Identificativo |
| --- | --- |
| Arma 3 — annunci Steam | App ID `107410`, chiave `steam:107410` |
| Arma Reforger — annunci Steam | App ID `1874880`, chiave `steam:1874880` |
| Bollettino Ufficiale DRV — WordPress | Chiave `wordpress:drv_bollettino` |

Policy attuali: controllo ogni **300 secondi**, bootstrap senza pubblicazione degli articoli già presenti, età massima **72 ore** e massimo **5 pubblicazioni per ciclo**. Una regex opzionale può escludere titoli.

Le notizie sono deduplicate tramite `item_key`, conservate in PostgreSQL e pubblicate nel canale `FLUXER_NEWS_CHANNEL_ID`. Gli errori di invio restano registrati; gli elementi ancora pendenti vengono ritentati nei cicli successivi, finché non diventano troppo vecchi. Il riavvio non rimette in coda gli articoli già marcati come pubblicati.

### Presentazione e lunghezza

- Titolo cliccabile, descrizione e fonte nel footer dell'embed.
- Immagini Steam ricavate dai placeholder `STEAM_CLAN_IMAGE` quando presenti.
- Intestazione dedicata **BOLLETTINO UFFICIALE DRV** per la sorgente WordPress del clan.
- Testo WordPress letto da `content:encoded`, con fallback alla descrizione RSS; HTML e coda «Leggi tutto» rimossi.
- Menzioni automatiche disabilitate nei payload news.

`summary_length` è attualmente **1000** per Steam e **3000** per WordPress. Per allungare il Bollettino modifica `news.wordpress.summary_length` in `config/news.yml`, fino al massimo di **4000** previsto dal codice. Il publisher limita a 4000 caratteri la descrizione dell'embed e a 256 il titolo.

Gli articoli già inseriti non vengono aggiornati da un nuovo fetch (`ON CONFLICT DO NOTHING`): cambiare `summary_length` vale per i nuovi inserimenti, non rigenera il testo già salvato.

### Diagnostica news

Dopo aver caricato `.env`:

```bash
./venv/bin/python news_cli.py channels
./venv/bin/python news_cli.py test-steam 107410 --label "Arma 3"
./venv/bin/python news_cli.py test-steam 1874880 --label "Arma Reforger"
./venv/bin/python news_cli.py status
./venv/bin/python news_cli.py run-once
```

`run-once` raccoglie le sorgenti e **pubblica** la coda idonea. Fermare prima il servizio news evita l'esecuzione contemporanea di due publisher.

### Ripubblicare una notizia

Con `.env` già caricato, arresta il servizio news e individua l'articolo:

```bash
sudo systemctl stop drv-news
psql "$DATABASE_URL" -c "SELECT id, title, published_at, should_post, posted_at FROM news_items ORDER BY id DESC LIMIT 20;"
```

Apri `psql "$DATABASE_URL"` e sostituisci `123` con l'ID verificato:

```sql
UPDATE news_items
SET should_post = TRUE, posted_at = NULL, post_error = NULL
WHERE id = 123
RETURNING id, title, published_at;
```

Poi esegui un ciclo e riavvia il servizio:

```bash
./venv/bin/python news_cli.py run-once
sudo systemctl start drv-news
```

Questa operazione invia **un nuovo messaggio** e non aggiorna il precedente. Rimane applicato `max_age_hours`: un articolo oltre 72 ore viene scartato di nuovo. Per pubblicare deliberatamente un articolo più vecchio puoi impostare temporaneamente `max_age_hours: 0`, verificando prima tutta la coda pendente e ripristinando poi il valore originale.

Il modulo [`news/rss.py`](news/rss.py) rimane nel monitor per l'ingestione dei feed di `config/config.yml`; il servizio Steam/WordPress e la pubblicazione sono gestiti da `news_main.py`.

## Benvenuto

Il listener pubblica un saluto quando riceve `GUILD_MEMBER_ADD` per la community configurata. Ignora gli account bot, menziona il nuovo membro e lo indirizza al canale di reclutamento.

Il testo presenta il nuovo arrivato come **Civile — Sobrio**. Il listener invia il messaggio, ma **non assegna il ruolo**: il ruolo d'ingresso va gestito nella community o con il bot dedicato ai ruoli.

SQLite conserva la coppia community/utente per evitare saluti duplicati, anche dopo il riavvio. Un membro già registrato non riceve un secondo saluto se esce e rientra.

In questa versione il testo è nella funzione `message_for()` di [`welcome_main.py`](welcome_main.py). La lettura da un file di testo configurabile non è ancora implementata.

## Verifiche e manutenzione

### Controlli dopo l'avvio

1. Verifica che lo stato dei server sia coerente con la loro raggiungibilità.
2. Controlla `state/drv-state.json` e il messaggio webhook, inclusi i nomi disponibili via A2S.
3. In Fluxer invia `.ping`, poi collega un'identità già rilevata con `.bind`.
4. Verifica `.xp`, `.rank` e `.fxleaderboard` con almeno un membro collegato.
5. Controlla news e benvenuto dai rispettivi log; il primo fetch delle news può non pubblicare nulla per il bootstrap.

### CLI XP

```bash
./venv/bin/python -m xp.cli leaderboard --limit 10
./venv/bin/python -m xp.cli profile arma3:alex
./venv/bin/python -m xp.cli history arma3:alex --limit 20
```

### Log e riavvio

Per le unità effettivamente installate:

```bash
sudo systemctl status drv-bot drv-fluxer-bot drv-news drv-welcome
sudo journalctl -u drv-bot -u drv-fluxer-bot -u drv-news -u drv-welcome -n 100 --no-pager
sudo systemctl restart drv-bot drv-fluxer-bot drv-news drv-welcome
```

### Aggiornare le dipendenze

```bash
cd /opt/drv-bot
sudo -u drvbot ./venv/bin/python -m pip install -r requirements.txt
```

Dopo aggiornamenti di codice o configurazione, riavvia i processi interessati. Conserva backup di PostgreSQL, `.env` e `state/`; per una copia coerente del database SQLite arresta prima il listener di benvenuto.

### Problemi frequenti

| Sintomo | Controllo |
| --- | --- |
| `KeyError: DATABASE_URL` | Caricare `.env` nel terminale oppure verificare `EnvironmentFile` nell'unità |
| `403 MISSING_PERMISSIONS` | Accesso del bot al canale, invio messaggi e permessi per gli embed |
| Query A2S fallita | Host, porta query, firewall e configurazione del server di gioco |
| Server online senza nomi | Esito di `A2S_PLAYER`; il solo `A2S_INFO` non fornisce i nomi |
| XP non accreditati | Nomi A2S, continuità delle rilevazioni, intervalli completati e limite giornaliero |
| News non pubblicate | Bootstrap, età dell'articolo, filtri, `should_post`, `posted_at` e `post_error` |
| Gateway rifiutato | Endpoint, versione API, token e `FLUXER_GATEWAY_AUTH_STYLE` coerenti con l'istanza |
| Astrokat non ottiene risposta | ID in `FLUXER_TRUSTED_BOT_IDS`, prefisso e filtri community/canale |
| Benvenuto non ripetuto | Presenza della coppia community/utente in `welcome.sqlite3` |

### Dati da escludere da Git

Non pubblicare `.env`, token, password, URL webhook privati o database runtime. Il `.gitignore` attuale esclude ambiente, JSON di stato e ID dei messaggi, ma **non esclude i file SQLite**: l'archivio contiene `state/welcome.sqlite3`. Prima di pubblicare il repository, rimuovi dal tracciamento i dati runtime e aggiungi regole appropriate, mantenendo il database operativo sul server.

## Stato e limiti

Questa documentazione descrive il codice disponibile, senza considerare concluse le funzionalità soltanto previste:

- Il parsing degli argomenti di `.leaderboard` richiede la correzione descritta nella sezione comandi.
- `.players`, comandi slash, sincronizzazione automatica dei ruoli, ticket e moderazione non sono implementati nel dispatcher attuale.
- `BOT_OPERATOR_IDS` compare in `env.example`, ma il codice attuale non lo usa per autorizzare i comandi; gli admin sono definiti da `FLUXER_BOT_ADMIN_IDS`.
- Il testo di benvenuto è ancora incorporato nello script.
- Il monitor registra le transizioni e le presenze; non salva un evento `SERVER_STATE` a ogni ciclo.
- Le unità systemd aggiuntive mostrate sopra sono modelli di installazione e non file già inclusi nel repository.
- La documentazione è verificata rispetto ai sorgenti; la connessione ai server, a PostgreSQL e a Fluxer va collaudata nell'ambiente di destinazione.
