# DRV Bot per Fluxer

Con DRV Bot colleghi Arma 3, Arma Reforger e TeamSpeak alla tua community Fluxer. Ottieni lo stato dei server, la progressione dei membri, un roster aggiornabile, missioni organizzate nella War Room e percorsi di addestramento con qualifiche.

Questa guida accompagna l'installazione del **bot su un nuovo server che ospita un'istanza Fluxer già funzionante**. Il repository non installa Fluxer, i server di gioco o TeamSpeak. Puoi mantenere questi ultimi su altre macchine, purché siano raggiungibili dal monitor.

## Funzionalità principali

- **Monitoraggio:** stato, mappa, presenze e nomi dei giocatori; query A2S per i giochi, RCON opzionale per i nomi Reforger e ServerQuery per TeamSpeak.
- **Progressione:** sessioni persistenti, XP per tempo rilevato, limite giornaliero, gradi e classifiche aggregate per membro Fluxer.
- **Roster:** una scheda per membro collegato, aggiornata sullo stesso messaggio, con qualifiche, missioni completate e immagini dei distintivi.
- **War Room:** più missioni contemporanee, squadre, posti operativi, obiettivi, iscrizioni, riserve e assegnazioni dello staff.
- **Addestramento:** corsi riutilizzabili, sessioni con istruttore, valutazioni individuali e assegnazione delle qualifiche tramite ruoli Fluxer.
- **Gestione community:** sincronizzazione dei gradi XP, ticket privati, richiami e moderazione con conferma.
- **News:** annunci Steam e feed WordPress, con coda persistente e deduplicazione.
- **Benvenuto:** testo personalizzabile in un file UTF-8 e registro SQLite dei membri già salutati.

Le missioni e le sessioni non assegnano automaticamente XP o completamenti al roster. Scegli esplicitamente le registrazioni da attribuire ai membri.

## Guide dedicate

| Guida | Contenuto |
| --- | --- |
| [Configurazione](README_CONFIGURAZIONE.md) | Ambiente, canali, permessi, monitor, ruoli e moduli opzionali |
| [Comandi e progressione](README_COMANDI.md) | Profili, collegamenti, XP, classifiche, ticket e moderazione |
| [Roster](README_ROSTER.md) | Schede, registro missioni/eventi e distintivi |
| [War Room](WAR_ROOM.md) | Missioni, squadre, iscrizioni, requisiti e ciclo operativo |
| [Addestramento](ADDESTRAMENTO.md) | Corsi, sessioni, valutazioni, note private e qualifiche |
| [Servizi e manutenzione](README_SERVIZI.md) | Systemd, news, welcome, backup e aggiornamenti |

## 1. Prepara l'istanza Fluxer

Scegli la community da collegare e raccogli gli ID della community, degli amministratori e dei canali. Disponi di:

- un account bot aggiunto alla community e del relativo token;
- un webhook per il messaggio di stato dei server;
- canali per comandi, stato, news, benvenuto e reclutamento;
- canali roster e War Room, se intendi attivare queste funzioni.

Concedi al bot accesso ai canali interessati, invio messaggi e lettura della cronologia. Per roster e news concedi anche l'incorporamento di link/immagini. Per assegnare gradi e qualifiche serve **Gestisci ruoli**, con il ruolo del bot sopra quelli assegnabili. Leggi i permessi specifici nella [configurazione](README_CONFIGURAZIONE.md#permessi-e-responsabilità).

Mantieni separati il token del bot e l'URL del webhook: il monitor pubblica tramite webhook, gli altri servizi usano il bot.

## 2. Installa codice e dipendenze

Gli esempi prevedono Ubuntu, Python 3.10 o successivo, PostgreSQL locale, directory `/opt/drv-bot` e utente di servizio `drvbot`. Scegli un'installazione pulita: i comandi seguenti presuppongono che utente e directory non esistano.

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

## 3. Predisponi il database del bot

Mantieni il database del bot separato da quello interno di Fluxer. Su PostgreSQL locale:

```bash
sudo -u postgres psql
```

Nella console PostgreSQL:

```sql
CREATE USER drvbot;
\password drvbot
CREATE DATABASE drvbot OWNER drvbot;
\q
```

Con `\password` scegli la password senza scriverla in un comando SQL salvato nella cronologia. Il bot crea le proprie tabelle all'avvio; i moduli aggiungono le strutture di cui hanno bisogno.

## 4. Predisponi ambiente e configurazione

```bash
cd /opt/drv-bot
sudo -u drvbot cp env.example .env
sudo nano .env
sudo chown drvbot:drvbot .env
sudo chmod 600 .env
sudo install -d -o drvbot -g drvbot -m 2770 /opt/drv-bot/state
sudo nano /opt/drv-bot/config/config.yml
```

Leggi il modello `env.example` come elenco iniziale: contiene segnaposto e non comprende tutte le opzioni dei moduli più recenti. Nella [guida alla configurazione](README_CONFIGURAZIONE.md) trovi anche War Room, RCON e welcome.

**Il file `config/config.yml` nel repository contiene ID della community DRV e alcuni moduli già abilitati.** Su una nuova community scegli i tuoi ID prima di avviare il bot. Finché la configurazione non è completa, poni a `false`:

```yaml
community:
  roles:
    enabled: false
  roster:
    enabled: false
  training:
    enabled: false
  tickets:
    enabled: false
  moderation:
    enabled: false
```

Quello sopra è un frammento: modifica le chiavi già presenti, senza duplicare `community` o cancellare le sezioni `xp`, `rating` e `news`. Sostituisci anche `staff_role_ids`; per un'installazione ancora senza qualifiche scegli `qualification_role_ids: {}`. Lascia `WAR_ROOM_CHANNEL_ID` vuoto finché il relativo canale non è pronto.

Disponi almeno di questi valori validi in `.env`:

```dotenv
DATABASE_URL=postgresql://drvbot:PASSWORD_CODIFICATA@127.0.0.1:5432/drvbot
DRV_CONFIG=/opt/drv-bot/config/config.yml
STATE_FILE=/opt/drv-bot/state/drv-state.json
MESSAGE_ID_FILE=/opt/drv-bot/state/fluxer_status_message_id

FLUXER_INSTANCE_URL=https://chat.example.org
FLUXER_BOT_TOKEN=TOKEN_DEL_BOT
FLUXER_BOT_PREFIX=.
FLUXER_BOT_GUILD_ID=ID_COMMUNITY
FLUXER_BOT_ADMIN_IDS=ID_AMMINISTRATORE
FLUXER_BOT_CHANNEL_IDS=ID_CANALE_COMANDI
FLUXER_BOT_ALLOW_SELF_LINK=false
FLUXER_BOT_INTENTS=513
FLUXER_GATEWAY_AUTH_STYLE=bot
FLUXER_WEBHOOK_URL=URL_WEBHOOK_STATO
```

Sostituisci ogni segnaposto. Nella URL PostgreSQL codifica i caratteri riservati della password con percent-encoding. Nel token del bot ometti il prefisso `Bot `. Mantieni vuote le liste facoltative di operatori e bot fidati finché non scegli gli ID autorizzati.

Per ogni server scegli host e porta di query effettivi; poni a `false` le relative variabili `ARMA3_ENABLED`, `REFORGER_ENABLED` o `TS_ENABLED` se il servizio non è previsto. Completa news e welcome soltanto se intendi avviarli.

## 5. Attiva i servizi

Il progetto dispone di quattro processi indipendenti:

| Servizio | Script | Compito |
| --- | --- | --- |
| `drv-bot` | `main.py` | Monitor, stato JSON, webhook e sessioni XP |
| `drv-fluxer-bot` | `bot_main.py` | Comandi, roster, War Room, addestramento e gestione community |
| `drv-news` | `news_main.py` | Raccolta e pubblicazione news |
| `drv-welcome` | `welcome_main.py` | Benvenuto ai nuovi membri |

Per il monitor disponi già dell'unità nel repository:

```bash
sudo cp /opt/drv-bot/systemd/drv-bot.service /etc/systemd/system/
```

Per gli altri processi leggi il [modello systemd e la procedura completa](README_SERVIZI.md#unità-systemd). Crea le unità dei servizi scelti, poi:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now drv-bot drv-fluxer-bot
```

Se hai configurato anche news e welcome e creato le relative unità:

```bash
sudo systemctl enable --now drv-news drv-welcome
```

Systemd legge `.env` tramite `EnvironmentFile`. Non occorre aprire un server HTTP aggiuntivo per il bot: il monitor e il bot condividono il file JSON locale e PostgreSQL.

## 6. Prendi in gestione la community

Leggi lo stato dei servizi installati:

```bash
sudo systemctl status drv-bot drv-fluxer-bot --no-pager
sudo journalctl -u drv-bot -u drv-fluxer-bot -n 60 --no-pager
```

Nel canale comandi ottieni la guida con `.help` e le presenze con `.players`. Quando il monitor ha rilevato un giocatore, collega la sua identità con `.bind` oppure, se il roster è attivo, con `.roster bind`.

Procedi quindi con le guide dedicate: scegli i gradi, attiva il roster, predisponi le qualifiche e organizza missioni e corsi. Mantieni una copia di PostgreSQL, `.env`, configurazioni e directory `state/`: insieme contengono impostazioni, registri e riferimenti ai messaggi persistenti.

## Offri un caffè o qualche token IA

Se il progetto ti è utile, puoi sostenere il tempo di sviluppo e i costi degli strumenti IA. Le donazioni sono volontarie e non sbloccano funzioni di gioco.

[![Offri un caffè o token IA](diagrams/donate.svg)](https://paypal.me/giagno)

## Contatti

Se avete domande o richieste potete accedere al nostro canale:

https://chat.drunkenreapersveterans.org/