# Configurazione DRV Bot

[Indice DRV Community Bridge](README.md) · [Discord e identità](DISCORD.md)

Prima di configurare i moduli, [crea i file locali dai modelli](CONFIGURAZIONE_LOCALE.md). Compila `config/drv_ids.json` per entrambe le piattaforme. Discord usa due [file ambiente dedicati](DISCORD.md).

Per Fluxer mantieni le credenziali in `.env`, le regole operative in `config/config.yml`, le sorgenti news in `config/news.yml` e il testo di benvenuto in `config/welcome.txt`. Gli script non caricano automaticamente `.env`: le unità systemd lo leggono tramite `EnvironmentFile`.

## Ambiente e database

```dotenv
DATABASE_URL=postgresql://drvbot:PASSWORD_CODIFICATA@127.0.0.1:5432/drvbot
DRV_CONFIG=/opt/drv-bot/config/config.yml
NEWS_CONFIG=/opt/drv-bot/config/news.yml
STATE_FILE=/opt/drv-bot/state/drv-state.json
MESSAGE_ID_FILE=/opt/drv-bot/state/fluxer_status_message_id
CHECK_INTERVAL=30
FAIL_THRESHOLD=3
LOG_LEVEL=INFO
```

Scegli valori reali prima dell'avvio. Il monitor scrive lo stato JSON mediante sostituzione atomica; il bot legge quel file per `.players`. Gli ID dei messaggi e i database runtime non sono configurazioni da copiare da un'altra community.

## Collegamento Fluxer

```dotenv
FLUXER_INSTANCE_URL=https://chat.example.org
FLUXER_BOT_TOKEN=TOKEN_DEL_BOT
FLUXER_BOT_PREFIX=.
FLUXER_BOT_GUILD_ID=ID_COMMUNITY
FLUXER_BOT_ADMIN_IDS=ID_ADMIN_1,ID_ADMIN_2
BOT_OPERATOR_IDS=
FLUXER_BOT_CHANNEL_IDS=ID_CANALE_COMANDI
FLUXER_TRUSTED_BOT_IDS=
FLUXER_BOT_ALLOW_SELF_LINK=false
FLUXER_BOT_INTENTS=513
FLUXER_GATEWAY_AUTH_STYLE=bot
WAR_ROOM_CHANNEL_ID=
```

Mantieni il token senza prefisso `Bot `. Gli ID sono valori numerici; nelle liste ambiente separali con virgole. Non scrivere i segnaposto sopra nell'installazione definitiva.

Il client ricava gli endpoint dall'istanza. Per endpoint separati disponi di `FLUXER_BOT_API_BASE` e `FLUXER_BOT_GATEWAY_URL`. Il listener welcome dispone anche dei fallback `FLUXER_API_URL` e `FLUXER_GATEWAY_URL`: mantienili coerenti con l'istanza, se presenti.

Con `FLUXER_BOT_CHANNEL_IDS` vuoto il filtro generale sui canali non si applica. Con una lista esplicita, i comandi ordinari funzionano soltanto lì. Nel canale `WAR_ROOM_CHANNEL_ID` sono ammessi anche `.war`, `.corso`, `.training` e `.qualifiche`, senza doverlo aggiungere alla lista generale. La chiusura dei ticket registrati ha un'eccezione dedicata.

Gli alias `/comando`, quando abilitati, sono normali messaggi testuali: non sono comandi slash nativi. In DM disponi soltanto delle funzioni private descritte nella [guida addestramento](ADDESTRAMENTO.md).

## Permessi e responsabilità

| Soggetto | Autorizzazione applicativa |
| --- | --- |
| Amministratore del bot | ID in `FLUXER_BOT_ADMIN_IDS`; dispone anche di `.bind`, `.award` e `.rolesync` |
| Staff | Amministratori del bot, ID in `BOT_OPERATOR_IDS` o membri di `community.staff_role_ids` |
| Istruttore | Abilitazione sul corso e nomina a istruttore principale della sessione |
| Membro | Consultazione e azioni personali consentite dallo stato dell'attività |
| Bot fidato | ID in `FLUXER_TRUSTED_BOT_IDS`; restano validi filtri e controlli dei singoli comandi |

Un ruolo amministratore nell'interfaccia Fluxer non sostituisce automaticamente la configurazione dello staff del bot. Mantieni distinti i permessi applicativi e quelli che l'API richiede al bot.

Concedi al bot:

- accesso, invio e lettura cronologia nei canali operativi;
- incorporamento link/immagini per roster e news;
- Gestisci ruoli per gradi e qualifiche, con i ruoli assegnabili sotto quello del bot;
- Gestisci canali e Gestisci ruoli per creazione ticket e relativi overwrite;
- Espelli membri, Banna membri o Gestisci messaggi per le funzioni di moderazione scelte.

Mantieni i ruoli XP e qualifica senza permessi, non gestiti da integrazioni e sotto il ruolo del bot. Non scegliere `@everyone` come ruolo staff.

## Monitor Arma 3, Reforger e TeamSpeak

```dotenv
ARMA3_ENABLED=true
ARMA3_HOST=IP_SERVER_ARMA3
ARMA3_A2S_PORT=2303

REFORGER_ENABLED=true
REFORGER_HOST=IP_SERVER_REFORGER
REFORGER_A2S_PORT=17777

TS_ENABLED=true
TS_HOST=IP_SERVER_TEAMSPEAK
TS_QUERY_PORT=10011
TS_VOICE_PORT=9987

FLUXER_WEBHOOK_URL=URL_WEBHOOK_STATO
```

Scegli le porte effettivamente configurate sui server: la porta A2S non coincide necessariamente con quella di gioco. Il valore Reforger `2001` presente in `env.example` è da adattare, non è una garanzia di risposta A2S.

Il monitor usa A2S per stato e conteggio dei giochi; i nomi dipendono dalla disponibilità della query giocatori. TeamSpeak usa ServerQuery ed esclude client Query e spacer dai conteggi pertinenti. Mantieni raggiungibili le porte dal server del bot, anche quando i servizi risiedono su macchine diverse.

### Nomi Reforger tramite RCON

Se A2S restituisce nomi generici, disponi del lettore RCON:

```dotenv
REFORGER_RCON_ENABLED=true
REFORGER_RCON_HOST=IP_SERVER_REFORGER
REFORGER_RCON_PORT=19999
REFORGER_RCON_PASSWORD=PASSWORD_RCON
REFORGER_RCON_TIMEOUT=10
```

La dipendenza opzionale `berconpy` è importata dal modulo RCON ma non compare nell'attuale `requirements.txt`. Prima di abilitare RCON, disponila nell'ambiente del bot:

```bash
sudo -u drvbot /opt/drv-bot/venv/bin/python -m pip install berconpy
```

Il modulo richiede l'elenco tramite `#players` e gestisce anche la risposta asincrona. A2S continua a fornire stato e conteggio; con RCON attivo i nomi provengono da RCON. Una risposta RCON non valida non viene trasformata in identità giocatore attendibili. Mantieni accessibile la porta RCON soltanto alle macchine autorizzate.

## Configurazione community su una nuova istanza

Il YAML distribuito contiene impostazioni e ID DRV. Scegli i valori della tua community prima di abilitare i moduli. Un punto di partenza senza moduli di gestione attivi è:

```yaml
community:
  text_slash_aliases: true
  state_max_age_seconds: 120
  log_channel_id: ''
  staff_role_ids: []

  roles:
    enabled: false
    interval_seconds: 300
    level_role_ids: {}

  roster:
    enabled: false
    channel_id: ''
    interval_seconds: 43200

  war_room:
    default_requirement_mode: consigliata
    qualification_labels: {}
    qualification_role_ids: {}

  training:
    enabled: false

  tickets:
    enabled: false
    category_id: ''

  moderation:
    enabled: false
```

Mantieni una sola chiave `community` nel file. Le sezioni `xp`, `rating` e `news` restano allo stesso livello. Racchiudi gli ID YAML tra apici, ad esempio `staff_role_ids: ['ID_RUOLO_STAFF']`, sostituendo il segnaposto con l'ID reale.

### Gradi XP

Scegli dieci ruoli distinti e associa le chiavi da 1 a 10 di `community.roles.level_role_ids` ai loro ID, rispettando [i livelli del codice](xp/levels.py). Poi poni `roles.enabled: true`.

Il worker aggiorna i gradi ogni `interval_seconds` usando gli XP aggregati delle identità collegate. Rimuove soltanto gli altri ruoli nella mappa XP; se l'aggiunta del grado nuovo fallisce, mantiene quello precedente. Mantieni stabile la mappa: un vecchio ruolo tolto dalla configurazione non viene più gestito automaticamente.

### Roster e War Room

Per il roster scegli `community.roster.channel_id` e poni `enabled: true`. L'intervallo distribuito è 43.200 secondi, pari a 12 ore.

Per la War Room scegli `WAR_ROOM_CHANNEL_ID` in `.env`; senza questo valore il modulo resta disabilitato. La modalità mista permette iscrizioni personali durante l'apertura e assegnazioni dello staff. Leggi [Roster](README_ROSTER.md) e [War Room](WAR_ROOM.md) per i comandi.

### Qualifiche e addestramento

Disponi dei ruoli Fluxer prima di inserire la mappa:

```yaml
  war_room:
    default_requirement_mode: consigliata
    qualification_role_ids:
      Medico: 'ID_RUOLO_MEDICO'
      Caposquadra: 'ID_RUOLO_CAPOSQUADRA'
    qualification_labels:
      Medico: 'Medico · Arma 3 / ACE'
  training:
    enabled: true
```

Integra le chiavi nella sezione esistente. Mantieni tutti gli ID nel YAML: il codice usa i nomi delle qualifiche e non contiene gli ID della tua community. Nomi e ID duplicati non sono ammessi.

L'etichetta cambia solo la presentazione: un unico ruolo Medico vale ovunque venga richiesto. Per qualifiche separate fra giochi scegli ruoli e nomi distinti. Il ruolo operativo non abilita a insegnare: disponi dell'autorizzazione esplicita `.corso ID_CORSO istruttore @utente abilita`.

### Ticket e moderazione

Per i ticket scegli una categoria privata: nega Visualizza canale a `@everyone` e concedi accesso allo staff previsto. Scegli il suo ID in `community.tickets.category_id`, poi poni `enabled: true`. Gli amministratori Fluxer mantengono i propri privilegi amministrativi.

Per la moderazione poni `community.moderation.enabled: true` e scegli facoltativamente `community.log_channel_id` per il riepilogo staff. I registri restano in PostgreSQL anche se l'invio al canale log fallisce.

## News e benvenuto

```dotenv
NEWS_CONFIG=/opt/drv-bot/config/news.yml
FLUXER_NEWS_CHANNEL_ID=ID_CANALE_NEWS

FLUXER_GUILD_ID=ID_COMMUNITY
FLUXER_WELCOME_CHANNEL_ID=ID_CANALE_BENVENUTO
FLUXER_RECRUITMENT_CHANNEL_ID=ID_CANALE_RECLUTAMENTO
WELCOME_DB_PATH=/opt/drv-bot/state/welcome.sqlite3
WELCOME_MESSAGE_FILE=/opt/drv-bot/config/welcome.txt
```

Mantieni `FLUXER_GUILD_ID` e `FLUXER_BOT_GUILD_ID` sulla stessa community: sono letti da servizi diversi. Scegli le fonti in `config/news.yml`, sostituendo o disabilitando il feed WordPress DRV se non pertinente.

Dopo modifiche a `.env` o ai YAML riavvia i servizi interessati. Il testo welcome viene invece riletto a ogni invio e non richiede riavvio. Leggi [servizi e manutenzione](README_SERVIZI.md) per i dettagli.