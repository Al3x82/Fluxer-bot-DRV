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
- [Giocatori, ruoli, ticket e moderazione](#giocatori-ruoli-ticket-e-moderazione)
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
| [`fluxer/`](fluxer/) | Client bot, comandi, collegamenti, webhook, snapshot e gestione community |
| [`tests/test_community.py`](tests/test_community.py) | Test offline con REST e database simulati |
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

Il file presente nel repository si chiama **`env.example`**, senza punto iniziale. Sostituiscre tutti i valori di esempio prima di avviare i processi. I valori con spazi devono essere quotati se si carica il file tramite Bash.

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

Il client ricava API e Gateway dall'istanza. Per un deployment con endpoint separati, configurare `FLUXER_BOT_API_BASE` e `FLUXER_BOT_GATEWAY_URL`. Inserire il token senza il prefisso `Bot `, così è utilizzabile anche dal publisher news.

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

L'unità inclusa usa `drvbot`, carica `.env`, riavviare il processo in caso di uscita e permettere la scrittura in `/opt/drv-bot/state`.

### Bot, news e benvenuto con systemd

Il repository contiene soltanto l'unità del monitor. Per gli altri processi puoi creare unità distinte basate sul modello seguente:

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
| `.players [arma3\|reforger\|ts]` | Presenze nell’ultima rilevazione del monitor |
| `.ticket open <oggetto>` / `.ticket close` / `.ticket list` | Ticket privati e cronologia |
| `.rolesync [utente]` | Sincronizzazione immediata dei gradi, per admin |
| `.warn <utente> <motivo>` / `.warnings <utente>` | Richiami persistenti, per staff |
| `.kick <utente> <motivo>` / `.ban <utente> <motivo>` / `.unban <utente> <motivo>` | Moderazione con conferma, per staff |
| `.purge <1-100>` / `.confirm <codice>` | Pulizia selettiva e conferma delle azioni |
| `.xp` | Profilo e XP delle identità collegate |
| `.rank` | Posizione e grado del membro collegato |
| `.leaderboard [arma3\|reforger] [N]` | Classifica delle identità di gioco, con filtro opzionale; da 1 a 25 risultati |
| `.fxleaderboard [N]` | Classifica dei membri Fluxer, con XP aggregati delle identità collegate; da 1 a 25 risultati |
| `.whoami` | ID Fluxer e identità collegate |
| `.link <arma3\|reforger> <nome>` | Collegamento autonomo, se abilitato |
| `.unlink <arma3\|reforger>` | Rimozione di un proprio collegamento |
| `.bind <fluxer_id> <arma3\|reforger> <nome>` | Collegamento di un membro, riservato agli admin |
| `.award <arma3\|reforger> <nome> <xp> <motivo>` | Variazione manuale XP, riservata agli admin |

`.leaderboard` mostra 10 risultati per impostazione predefinita. Sono supportati `.leaderboard 15`, `.leaderboard arma3` e `.leaderboard reforger 20`; il filtro accetta anche maiuscole. Il numero viene limitato tra 1 e 25, come per `.fxleaderboard`. Argomenti non validi o aggiuntivi restituiscono la sintassi del comando senza interrogare il database.

Alias disponibili: `commands`/`comandi`, `profile`/`profilo`, `posizione`, `top`/`classifica`, `fxtop`/`fxclassifica`, `id`.

### Esempi

```text
.bind 123456789012345678 arma3 Alex
.bind 123456789012345678 reforger Alex
.xp
.rank
.leaderboard arma3 10
.fxleaderboard 10
.award arma3 Alex 50 Partecipazione missione ufficiale
```

Il giocatore deve essere già stato rilevato dal monitor. `.award` accetta importi da **−10000 a +10000**, escluso zero; il primo intero dopo il nome viene interpretato come importo. La transazione è deduplicata tramite l'ID del messaggio e non usa il limite giornaliero degli XP automatici.

Un bot fidato può inviare `.fxleaderboard 10` per richiamare la classifica. La pianificazione appartiene al bot esterno: il progetto non include uno scheduler giornaliero delle classifiche.

## Giocatori, ruoli, ticket e moderazione

### Giocatori online

```text
.players
.players arma3
.players reforger
.players ts
```

Il comando legge `STATE_FILE` e non interroga direttamente i server. Distingue server offline, nomi A2S non disponibili e nessun giocatore rilevato. Per TeamSpeak mostra utente e canale. Una rilevazione più vecchia di `state_max_age_seconds` è segnalata come non aggiornata. I nomi sono escapati e non attivano menzioni.

### Alias con barra

Con `text_slash_aliases: true`, `/players`, `/xp`, `/ticket open ...` e gli altri comandi passano attraverso lo stesso dispatcher dei comandi con punto. Sono **messaggi testuali**: non registrano application commands, non gestiscono `INTERACTION_CREATE` e non offrono risposte ephemeral, pulsanti o modali. Se il client intercetta la barra e non permette di inviare il testo, usa il prefisso `.`.

### Configurazione community

Aggiungi o aggiorna la sezione `community` in `config/config.yml`. Mantieni la sezione `xp` esistente. Tutte le funzioni che modificano Fluxer sono inizialmente disabilitate nel file fornito.

```yaml
community:
  text_slash_aliases: true
  state_max_age_seconds: 120
  log_channel_id: 'ID_CANALE_LOG_STAFF'
  staff_role_ids:
    - 'ID_RUOLO_STAFF'

  roles:
    enabled: false
    interval_seconds: 300
    level_role_ids:
      1: 'ID_SCHEGGIA'
      2: 'ID_FALCETTO'
      3: 'ID_RONCOLA'
      4: 'ID_FALCE'
      5: 'ID_MANNAIA'
      6: 'ID_ARATRO'
      7: 'ID_MIETITREBBIA'
      8: 'ID_TREBBIA_INFERNALE'
      9: 'ID_FLAGELLO_DEI_CAMPI'
      10: 'ID_LEGGENDA_DRV'

  tickets:
    enabled: false
    category_id: 'ID_CATEGORIA_TICKET_PRIVATA'

  moderation:
    enabled: false
```

Sostituire i segnaposto con ID numerici quotati. In `.env`, gli operatori facoltativi sono:

```dotenv
BOT_OPERATOR_IDS=111111111111111111,222222222222222222
```

Admin, operatori e membri dei ruoli staff configurati possono usare la moderazione. `.bind`, `.award` e `.rolesync` sono riservati agli admin configurati. Non usare `@everyone` come ruolo staff. Le operazioni di moderazione, ticket e sincronizzazione manuale rifiutano gli account bot anche se presenti nell’elenco dei bot fidati.

### Sincronizzazione dei gradi XP

Creare prima i dieci ruoli in Fluxer e inserire i rispettivi ID. Devono avere **permessi zero**, essere non gestiti da integrazioni e trovarsi sotto il ruolo del bot. Assegnare al bot `Gestisci ruoli`, poi abilitare `roles.enabled`.

Il worker usa la somma degli XP delle identità Arma 3/Reforger collegate a ogni membro. Ogni 300 secondi assegna il grado corrente e rimuove soltanto gli altri ruoli presenti nella mappa XP. Non modifica ruoli di appartenenza, staff, specializzazione o Civile. Supporta anche retrocessioni dopo variazioni manuali XP; se l’aggiunta del nuovo ruolo fallisce, non rimuove il precedente.

I membri già elaborati sono conservati in `drv_role_members`, così i gradi possono essere rimossi dopo la cancellazione dell’ultimo collegamento. Gli utenti mai collegati non vengono promossi automaticamente.

```text
.rolesync
.rolesync 123456789012345678
```

La sincronizzazione parte nel processo `bot_main.py` dopo l’autenticazione REST e non richiede un nuovo servizio. Non sono necessari eventi Gateway aggiuntivi. La mappa va mantenuta stabile: sostituire un ID non rimuove automaticamente il vecchio ruolo, che è ormai fuori dalla mappa.

### Ticket privati

Crea una categoria dedicata che neghi **Visualizza canale** a `@everyone` e conceda accesso soltanto allo staff previsto. Il bot verifica categoria, community e overwrite di accesso prima della creazione e verifica il canale restituito. Gli amministratori Fluxer mantengono il loro accesso amministrativo.

Configurare `category_id`, gli ID staff e abilita `tickets.enabled`. Il bot richiede `Gestisci canali`, `Gestisci ruoli` per gli overwrite, `Visualizza canale`, `Invia messaggi` e `Leggi cronologia`.

```text
.ticket open Problema con il collegamento al profilo di gioco
.ticket list
.ticket close
```

- Un ticket attivo per richiedente, con prenotazione persistente per evitare creazioni concorrenti.
- Il richiedente vede solo l’elenco dei propri ticket; lo staff vede i 20 più recenti.
- La chiusura avviene nel canale ticket, da parte del richiedente o dello staff.
- La chiusura rinomina il canale e lascia al richiedente la cronologia in sola lettura; non cancella il canale.
- Se `FLUXER_BOT_CHANNEL_IDS` è configurato, apri i ticket da un canale autorizzato. `.ticket close` funziona anche nei canali ticket registrati, senza autorizzare lì gli altri comandi.
- Se la creazione ha esito incerto, la prenotazione resta in verifica: il bot non crea automaticamente un altro canale.

I record sono in `drv_tickets`. Lo staff può diagnosticare una prenotazione in verifica con:

```sql
SELECT id, owner_id, channel_id, status, error
FROM drv_tickets
WHERE status IN ('creating', 'error')
ORDER BY id;
```

In caso di errore, verificare il canale remoto e i suoi permessi prima di correggere il record. Non rimuovere una prenotazione finché non si ha escluso che il canale sia già stato creato. Questa versione non offre ancora un comando di riconciliazione, cancellazione automatica o esportazione del transcript.

### Moderazione e audit

Abilitare `moderation.enabled` dopo aver configurato lo staff. Il bot necessita di `Espelli membri`, `Banna membri` o `Gestisci messaggi` secondo il comando. Le azioni restano soggette ai permessi effettivi applicati dall’API e alla gerarchia dei ruoli.

```text
.warn @utente Linguaggio non conforme al regolamento
.warnings @utente
.kick @utente Motivo dell'espulsione
.ban @utente Motivo del ban
.unban 123456789012345678 Revoca del provvedimento
.purge 20
.confirm CODICE_RESTITUITO_DAL_BOT
```

Richiami: registrazione locale e consultazione dei 20 più recenti; nessun DM automatico. Kick, ban, unban e purge generano una richiesta da confermare **entro due minuti, dallo stesso operatore e nello stesso canale**. Una conferma scaduta o già utilizzata non viene eseguita. Senza conferma l’azione resta pendente.

Kick e ban proteggono proprietario, bot, autore del comando, admin/operatori configurati e staff. Il ruolo del destinatario deve essere inferiore sia a quello del bot sia a quello dell’operatore, salvo il controllo dell’operatore quando è proprietario.

`.purge N` seleziona fino a N messaggi precedenti al comando, esclude i messaggi fissati e ne ricontrolla lo stato prima di eliminarli. Il codice di conferma è legato agli ID selezionati, non a messaggi arrivati successivamente. La cancellazione usa richieste singole; in caso di errore registra il numero di eliminazioni confermate e interrompe il flusso.

L’audit persistente è in `drv_mod_actions`, con autore, destinatario, motivo, stato ed esito. `log_channel_id` abilita anche un riepilogo nel canale staff. Le richieste REST di modifica non vengono ritentate automaticamente dopo un errore: un timeout potrebbe nascondere un’operazione già applicata. I comandi non implementano ancora timeout temporanei o filtri automatici antispam.

### Installazione dell’aggiornamento

Copia i file aggiornati in `/opt/drv-bot`, preservando `.env`, `state/` e le impostazioni locali del YAML. In particolare aggiorna `bot_main.py`, `fluxer/bot_client.py`, `fluxer/bot_commands.py` e aggiungi `fluxer/players.py`, `fluxer/community.py`, `fluxer/community_store.py`.

```bash
cd /opt/drv-bot
sudo -u drvbot ./venv/bin/python -m pip install -r requirements.txt
sudo systemctl restart drv-fluxer-bot
sudo journalctl -u drv-fluxer-bot -n 100 --no-pager
```

Le nuove tabelle vengono create all’avvio senza rimuovere i dati esistenti. I moduli community non richiedono nuove dipendenze. Per il primo collaudo usare `.players`, poi configurare e abilitare una funzione alla volta. Verifica l’accesso a un ticket anche con un utente esterno allo staff.

I test offline si eseguono dalla root del progetto:

```bash
./venv/bin/python -m unittest discover -s tests -v
```

Coprono il comportamento dei comandi con REST e database simulati. Non sostituiscono il collaudo di schema PostgreSQL, API e permessi nell’istanza Fluxer installata.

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

Le soglie sono definite in [`xp/levels.py`](xp/levels.py). Con soli XP di gioco e senza variazioni manuali, 10000 XP equivalgono teoricamente a **500 ore accreditate**. Il grado dipende dagli XP, non da un controllo diretto delle ore, ; l’assegnazione del ruolo Fluxer è disponibile abilitando `community.roles`.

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

Con `.env` già caricato, arrestare il servizio news e individua l'articolo:

```bash
sudo systemctl stop drv-news
psql "$DATABASE_URL" -c "SELECT id, title, published_at, should_post, posted_at FROM news_items ORDER BY id DESC LIMIT 20;"
```

Aprire `psql "$DATABASE_URL"` e sostituire `123` con l'ID verificato:

```sql
UPDATE news_items
SET should_post = TRUE, posted_at = NULL, post_error = NULL
WHERE id = 123
RETURNING id, title, published_at;
```

Poi eseguire un ciclo e riavviare il servizio:

```bash
./venv/bin/python news_cli.py run-once
sudo systemctl start drv-news
```

Questa operazione invia **un nuovo messaggio** e non aggiorna il precedente. Rimane applicato `max_age_hours`: un articolo oltre 72 ore viene scartato di nuovo. Per pubblicare deliberatamente un articolo più vecchio si può impostare temporaneamente `max_age_hours: 0`, verificando prima tutta la coda pendente e ripristinando poi il valore originale.

Il modulo [`news/rss.py`](news/rss.py) rimane nel monitor per l'ingestione dei feed di `config/config.yml`; il servizio Steam/WordPress e la pubblicazione sono gestiti da `news_main.py`.

## Benvenuto

Il listener pubblica un saluto quando riceve `GUILD_MEMBER_ADD` per la community configurata. Ignora gli account bot, menziona il nuovo membro e lo indirizza al canale di reclutamento.

Il testo presenta il nuovo arrivato come **Civile — Sobrio**. Il listener invia il messaggio, ma **non assegna il ruolo**: il ruolo d'ingresso va gestito nella community o con il bot dedicato ai ruoli.

SQLite conserva la coppia community/utente per evitare saluti duplicati, anche dopo il riavvio. Un membro già registrato non riceve un secondo saluto se esce e rientra.

In questa versione il testo è nella funzione `message_for()` di [`welcome_main.py`](welcome_main.py). La lettura da un file di testo configurabile non è ancora implementata.

## Verifiche e manutenzione

### Controlli dopo l'avvio

1. Verificare che lo stato dei server sia coerente con la loro raggiungibilità.
2. Controllare `state/drv-state.json` e il messaggio webhook, inclusi i nomi disponibili via A2S.
3. In Fluxer inviare `.ping`, poi collega un'identità già rilevata con `.bind`.
4. Verificare `.xp`, `.rank` e `.fxleaderboard` con almeno un membro collegato.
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

Dopo aggiornamenti di codice o configurazione, riavviare i processi interessati. Conservare backup di PostgreSQL, `.env` e `state/`; per una copia coerente del database SQLite arrestare prima il listener di benvenuto.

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

- I comandi slash **nativi** non sono implementati: gli alias `/comando` sono normali messaggi e non compaiono nel menu dei comandi registrati. La roadmap ufficiale Fluxer del 5 ottobre 2026 indica le interazioni native come ancora in sviluppo: [Roadmap 2026](https://fluxer.app/blog/roadmap-2026).
- `BOT_OPERATOR_IDS` abilita gli operatori per ticket e moderazione. `.bind`, `.award` e `.rolesync` restano riservati a `FLUXER_BOT_ADMIN_IDS`.
- Il testo di benvenuto è ancora incorporato nello script.
- Le unità systemd aggiuntive mostrate sopra sono modelli di installazione e non file già inclusi nel repository.
- La documentazione è verificata rispetto ai sorgenti; la connessione ai server, a PostgreSQL e a Fluxer va collaudata nell'ambiente di destinazione.

## Roster membri, missioni ed eventi

Il roster pubblica **una scheda per ID Fluxer bindato**, con le identità di gioco
aggregate, grado, XP, tempo di gioco, rating per gioco, classifica, numero di
missioni completate e distintivi. Non inserisce utenti privi di bind o bot.

### Attivazione e aggiornamento di una installazione esistente

Questa versione aggiunge `fluxer/roster.py`, `fluxer/roster_store.py` e
`tests/test_roster.py`; aggiorna `fluxer/community.py`, `fluxer/bot_commands.py`,
`config/config.yml` e questo README. **Non estrarre l'intero archivio sopra
l'installazione attiva:** conserva `.env`, configurazione personale e tutto
`state/`, incluso `welcome.sqlite3`. Il roster usa PostgreSQL, non quel file SQLite.
Non sono richieste nuove dipendenze.

1. Fai un backup del database e dei file che stai per aggiornare.
2. Ferma soltanto il bot comandi: `sudo systemctl stop drv-fluxer-bot`.
3. Copia i quattro file Python applicativi elencati sopra nella directory
   `fluxer/` dell'installazione. Copia facoltativamente test e README.
4. Integra questa sezione **dentro la chiave `community:` già esistente** di
   `config/config.yml`, senza creare una seconda chiave `community`:

```yaml
  roster:
    enabled: true
    channel_id: 'ID_CANALE_ROSTER'
    interval_seconds: 43200
```

Imposta `community.staff_role_ids` con gli ID dei ruoli autorizzati; sono
riconosciuti anche gli amministratori già configurati e `BOT_OPERATOR_IDS`.
Mantieni gli ID YAML tra apici. `FLUXER_BOT_GUILD_ID` deve identificare la stessa
community del canale. Il bot deve poter visualizzare il canale, inviare messaggi,
leggere la cronologia e incorporare link/immagini. Ai membri puoi lasciare il
canale in sola lettura. I comandi vanno eseguiti in un canale già consentito da
`FLUXER_BOT_CHANNEL_IDS`; non è necessario accettare comandi nel roster.

5. Avvia e controlla:

```bash
sudo systemctl start drv-fluxer-bot
sudo journalctl -u drv-fluxer-bot -n 100 --no-pager
```

Le nuove tabelle `drv_roster_messages`, `drv_roster_events`, `drv_roster_awards`
e `drv_roster_audit` vengono create automaticamente quando il roster è abilitato.
In configurazione distribuita il modulo è **disabilitato** finché non inserisci gli ID.

### Sincronizzazione e ordine

- Primo ciclo all'avvio del bot; cicli successivi ogni 43.200 secondi (12 ore).
  Riavviare il servizio avvia un nuovo ciclo, non un invio duplicato.
- `.roster sync` anticipa un aggiornamento, senza cambiare il timer periodico.
- Le registrazioni staff vengono salvate immediatamente; la pubblicazione
  attende il ciclo successivo, salvo comando manuale.
- Gli ID messaggio sono conservati in PostgreSQL. Le schede esistenti vengono
  modificate con PATCH; il bot **non ordina, sposta, cancella/ripubblica per
  cambiare posizione**, né interpreta l'ordine deciso dallo staff.
- Uno spostamento manuale che conserva canale e ID messaggio non richiede
  modifiche al bot. Questa release non implementa uno strumento di spostamento.
- Un messaggio accertato come cancellato viene ricreato con un nuovo ID.
  Errori 403, timeout o errori server non autorizzano la ricreazione.
- Dopo la rimozione dell'ultimo bind, il ciclo completo elimina la scheda;
  missioni, eventi e audit restano conservati per ID Fluxer.
- Un utente non più presente nella community viene saltato; l'eventuale scheda
  rimane finché lo staff non rimuove i bind.
- Non cambiare il canale configurato come metodo per riordinare: il bot non
  migra né elimina le schede nel vecchio canale.

### Comandi staff

Tutte le operazioni roster/mission sono riservate a utenti umani autorizzati,
anche se altri bot sono abilitati ad altri comandi. Con roster attivo i comandi
self-service `.link` e `.unlink` sono disabilitati; `.bind` admin rimane disponibile.

| Comando | Funzione |
| --- | --- |
| `.roster bind @utente arma3 Nome giocatore` | Collega un giocatore già rilevato dal monitor |
| `.roster bind @utente reforger Nome giocatore` | Collega la seconda identità alla stessa scheda |
| `.roster unbind @utente arma3` | Rimuove un collegamento senza eliminare lo storico |
| `.roster sync` | Aggiorna tutte le schede e rimuove quelle senza bind |
| `.roster refresh @utente` | Aggiorna una scheda bindata |
| `.mission create <codice> <mission\|event> <arma3\|reforger\|community> <titolo>` | Registra una missione o un evento |
| `.mission title <codice> <titolo>` | Corregge il titolo senza perdere le assegnazioni |
| `.mission sticker <codice> <URL_HTTPS>` | Associa l'immagine del distintivo alla missione/evento |
| `.mission sticker <codice> -` | Rimuove l'immagine, mantenendo registrazione e titolo |
| `.mission complete <codice> @utente ...` | Assegna completamento/distintivo agli utenti bindati |
| `.mission revoke <codice> @utente ...` | Revoca un completamento o una partecipazione |
| `.mission list [pagina]` | Elenca il catalogo, dieci voci per pagina |
| `.mission history @utente [pagina]` | Elenca le registrazioni del membro |

Le menzioni possono essere sostituite da ID Fluxer numerici. Titoli senza
virgolette, massimo 180 caratteri; codici univoci nella community, massimo 48
caratteri tra lettere minuscole, cifre, trattino e underscore. Per ripetizioni
della stessa missione usa codici diversi, ad esempio `iron-20261008`.

Esempio (sostituisci la menzione con quella reale):

```text
.mission create iron-20261008 mission arma3 Operazione Iron Valley
.mission sticker iron-20261008 https://TUO-CDN/iron-valley.png
.mission complete iron-20261008 @Alex @Mario
.mission create anniversario-2026 event community Anniversario DRV
.mission complete anniversario-2026 @Alex
.roster sync
```

Solo il tipo `mission` incrementa «Missioni completate». Il tipo `event` assegna
un distintivo di partecipazione. Ripetere `complete` per la stessa coppia
missione/utente non incrementa il totale: è protetta da una chiave primaria.
Registrazioni e revoche conservano lo staff responsabile e l'orario di esecuzione
nell'audit; `awarded_at` è l'orario di registrazione, non una data storica dichiarata.
Non vengono inferiti completamenti da ore, XP o presenza sul server.

### Sticker affiancati al nome

La scheda usa l'**immagine dello sticker in `embed.author.icon_url`**, accanto al
nome missione/evento (`embed.author.name`). Non invia uno sticker nativo separato:
in questo modo la coppia immagine/nome è modificabile nello stesso messaggio.
Gli asset grafici saranno creati in seguito. Finché non è assegnato un URL,
compare comunque il nome della missione/evento.

Usa un URL HTTPS diretto e stabile, raggiungibile dal sistema multimediale della
tua istanza Fluxer. Non usare percorsi locali o link firmati in scadenza. Il bot
non scarica file da tali URL. La resa finale delle icone deve essere verificata
sulla tua versione Fluxer; il pacchetto non è stato collegato alla tua istanza.

Fluxer documenta fino a dieci embed per messaggio: vengono mostrati gli **ultimi
10 distintivi**. Il contatore include tutte le missioni e `.mission history`
permette allo staff di consultare l'intero registro. Un avviso nella scheda segnala
quando il numero dei distintivi supera quelli visualizzati.
Riferimento API consultato: https://fluxerapp-fluxer.mintlify.app/resources/messages
(documentazione indicizzata; l'indirizzo potrebbe essere stato spostato).

### Recupero di un invio incerto

Un blocco PostgreSQL impedisce a due cicli/processi di pubblicare insieme. Prima
di POST viene salvata una prenotazione: se il server riceve il messaggio ma il
bot perde la risposta, la scheda rimane in verifica e non viene reinviata.

```text
.roster pending
.roster recover @utente ID_MESSAGGIO_ESISTENTE
.roster sync
```

`recover` accetta soltanto una scheda dello stesso utente, nello stesso canale,
con autore il bot. Se dopo aver verificato il canale lo staff accerta che il
messaggio **non esiste**, può sbloccare la creazione con:

```text
.roster recover @utente absent
.roster sync
```

Non usare `absent` senza controllare: annulla la prenotazione e permette un nuovo
invio. Gli errori delle singole schede sono registrati nei log; il ciclo continua
per gli altri membri. Nessuna autorizzazione viene dedotta da un nickname.

### Verifica locale e prova sulla propria istanza

```bash
python3 -m unittest discover -s tests -v
```