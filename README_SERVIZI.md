# Servizi, news, benvenuto e manutenzione

[Indice DRV Community Bridge](README.md) · [Discord e identità](DISCORD.md) · [Configurazione](README_CONFIGURAZIONE.md)

Mantieni una sola istanza di ciascun processo. Monitor, bot comandi, news e welcome condividono la configurazione ambiente, ma hanno responsabilità e registri separati.

## Unità systemd

Le [unità fornite](systemd/README.md) usano il percorso `/opt/drv-bot` e l'utente `drvbot`.

| Unità | Processo | Ambiente |
| --- | --- | --- |
| drv-bot | main.py | .env |
| drv-fluxer-bot | bot_main.py | .env |
| drv-discord-bot | discord_main.py | drv-discord.env e /etc/drv-identity.env |
| drv-news | news_main.py | .env |
| drv-welcome | welcome_main.py | .env |

Da un clone nuovo installa le unità mancanti. Su un server operativo confronta anche le personalizzazioni locali con `systemctl cat NOME.service` prima di aggiornare.

```bash
cd /opt/drv-bot
sudo systemd-analyze verify systemd/*.service &&
sudo cp -n systemd/*.service /etc/systemd/system/ &&
sudo systemctl daemon-reload
```

Dopo aver compilato i file locali e verificato il database, avvia il monitor. Verifica che il JSON sia recente prima di avviare i bot.

```bash
sudo systemctl enable --now drv-bot
sudo journalctl -u drv-bot -n 40 --no-pager
```

Avvia solo i moduli configurati. Roster, War Room e corsi Fluxer dipendono da `drv-fluxer-bot`. Per Discord segui la [verifica dedicata](DISCORD.md#verifica-prima-dellavvio).

```bash
sudo systemctl enable --now drv-fluxer-bot
sudo systemctl enable --now drv-news drv-welcome
```

## Gestione ordinaria

```bash
sudo systemctl status drv-bot drv-fluxer-bot drv-news drv-welcome --no-pager
sudo journalctl -u drv-fluxer-bot -n 100 --no-pager
sudo journalctl -u drv-welcome -f --since "5 minutes ago"
sudo systemctl restart drv-fluxer-bot
```

Scegli il servizio pertinente. Dopo modifiche alle unità occorre `daemon-reload` e poi il riavvio; dopo modifiche a `.env` basta riavviare i processi che leggono quei valori. Per i YAML riavvia i processi interessati. Il testo welcome viene riletto a ogni invio.

Per una sessione manuale, disponi dell'ambiente nel terminale prima dello script:

```bash
cd /opt/drv-bot
set -a
source .env
set +a
```

Questa forma richiede un file compatibile con Bash: mantieni tra virgolette i valori con spazi o caratteri speciali. Non avviare manualmente una seconda copia di un servizio già attivo.

## Benvenuto personalizzabile

Il listener riceve `GUILD_MEMBER_ADD` per `FLUXER_GUILD_ID`, ignora i bot e pubblica nel canale `FLUXER_WELCOME_CHANNEL_ID`.

Legge il file indicato da `WELCOME_MESSAGE_FILE`; in assenza di valore usa `config/welcome.txt` rispetto alla directory dello script. Anche un percorso relativo esplicito viene risolto rispetto a quella directory.

Scegli il testo UTF-8 con i segnaposto:

```text
Benvenuto <@{user_id}> nella community!
Per presentarti e chiedere il reclutamento, raggiungi <#{recruitment_id}>.
```

`{user_id}` è l'ID del nuovo membro e `{recruitment_id}` quello del canale reclutamento. Le parentesi angolari e i prefissi `@`/`#` producono le menzioni. Mantieni il messaggio non vuoto e entro 4000 unità UTF-16 dopo la sostituzione; alcune emoji occupano più di una unità.

Puoi modificare il testo mentre il servizio è attivo, senza riavvio. Il listener non assegna un ruolo di ingresso: un testo come “Civile — Sobrio” è una presentazione, non una modifica dei ruoli.

### Registro dei membri salutati

SQLite conserva la coppia community/utente in `welcomed`. La registrazione avviene dopo l'invio riuscito; i rientri successivi e i riavvii del servizio non generano altri saluti per la stessa coppia. Non viene eseguito un invio retroattivo a tutti i membri già presenti.

Il percorso predefinito è `/opt/drv-bot/state/welcome.sqlite3`, personalizzabile con `WELCOME_DB_PATH`. Mantieni scrivibili per `drvbot` sia il file sia la cartella, perché SQLite deve creare i file di transazione.

Per leggere il registro puoi eseguire questo comando **a servizio attivo**:

```bash
sudo -u drvbot /opt/drv-bot/venv/bin/python - <<'PY'
import sqlite3

path = "/opt/drv-bot/state/welcome.sqlite3"
with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
    rows = db.execute(
        "SELECT guild_id, user_id FROM welcomed ORDER BY user_id"
    ).fetchall()
    print(f"Registrazioni: {len(rows)}")
    for guild_id, user_id in rows:
        print(f"Community: {guild_id} | Utente: {user_id}")
PY
```

Scegli il percorso effettivo se diverso dal predefinito. Questa lettura non modifica il database.

Se compare `attempt to write a readonly database`, il welcome può essere stato inviato senza registrare il membro. Leggi i permessi, le ACL e le restrizioni systemd prima di cambiarli:

```bash
sudo systemctl show drv-welcome -p User -p Group -p ProtectSystem -p ReadWritePaths
sudo ls -ld /opt/drv-bot/state
sudo ls -l /opt/drv-bot/state/welcome.sqlite3*
sudo getfacl -p /opt/drv-bot/state /opt/drv-bot/state/welcome.sqlite3
```

Se `getfacl` non è disponibile, appartiene al pacchetto Ubuntu `acl`. Dopo una sostituzione del file riavvia il listener affinché riapra il database. La sola apertura in un editor non dimostra la causa di un errore.

Mantieni una sola istanza del listener: il registro non rende atomici l'invio HTTP e il successivo salvataggio SQLite. Un arresto fra le due operazioni può lasciare un invio non registrato.

## News Steam e WordPress

Scegli le sorgenti in `config/news.yml` e il canale in `FLUXER_NEWS_CHANNEL_ID`. La configurazione distribuita comprende Steam Arma 3 (App ID 107410), Steam Reforger (1874880) e il feed WordPress del Bollettino DRV.

Le impostazioni distribuite sono:

- controllo ogni 300 secondi;
- prima raccolta senza pubblicare gli articoli già presenti;
- età massima di 72 ore;
- massimo cinque pubblicazioni per ciclo;
- riassunti da 1000 caratteri per Steam e 3000 per WordPress.

La coda e la deduplicazione risiedono in PostgreSQL. Gli articoli pubblicati non vengono rimessi in coda dal semplice riavvio. Gli errori degli elementi pendenti restano registrati e vengono ritentati nei cicli successivi, entro i limiti di età.

Il publisher usa embed con titolo, descrizione, fonte ed eventuale immagine, neutralizzando le menzioni. Il titolo è limitato a 256 caratteri e la descrizione a 4000. Cambiare `summary_length` vale per gli articoli inseriti successivamente: non rigenera quelli già salvati.

Dopo avere caricato `.env`, disponi della consultazione:

```bash
./venv/bin/python news_cli.py status
./venv/bin/python news_cli.py channels
```

Per eseguire un ciclo manuale, ferma prima `drv-news`:

```bash
sudo systemctl stop drv-news
./venv/bin/python news_cli.py run-once
sudo systemctl start drv-news
```

`run-once` raccoglie e **pubblica realmente** la coda idonea. Non è un'anteprima.

### Ripubblicazione amministrativa

La ripubblicazione genera un nuovo messaggio. Dopo avere caricato `.env`, ferma il publisher e leggi gli articoli:

```bash
sudo systemctl stop drv-news
psql "$DATABASE_URL" -c "SELECT id, title, published_at, should_post, posted_at FROM news_items ORDER BY id DESC LIMIT 20;"
psql "$DATABASE_URL"
```

Nella console SQL sostituisci `ID_ARTICOLO` con l'ID numerico verificato:

```sql
UPDATE news_items
SET should_post = TRUE, posted_at = NULL, post_error = NULL
WHERE id = ID_ARTICOLO
RETURNING id, title, published_at;
\q
```

Poi disponi il riavvio:

```bash
sudo systemctl start drv-news
```

Resta applicato `max_age_hours`: un articolo troppo vecchio viene nuovamente scartato. Mantieni il limite salvo una scelta deliberata, perché ampliarlo può rendere pubblicabile anche altra coda pendente.

## Backup

Mantieni insieme PostgreSQL, `.env`, i file in `config/` e `state/`. PostgreSQL contiene progressione, collegamenti, news, roster, missioni, corsi, valutazioni e audit. SQLite conserva soltanto il registro welcome.

Per una copia coordinata del bot, scegli una breve finestra senza scritture applicative. L'esempio assume PostgreSQL locale e tutti e cinque i servizi installati e attivi. Se Discord è assente, ometti la sua unità e i due relativi file di ambiente:

```bash
sudo install -d -m 700 /var/backups/drv-bot
sudo systemctl stop drv-bot drv-fluxer-bot drv-news drv-welcome drv-discord-bot
sudo bash -c 'set -e
stamp=$(date +%Y%m%d-%H%M%S)
sudo -u postgres pg_dump -Fc drvbot > "/var/backups/drv-bot/postgres-$stamp.dump"
tar -czf "/var/backups/drv-bot/files-$stamp.tar.gz" -C /opt/drv-bot .env config state drv-discord.env -C /etc drv-identity.env
chmod 600 "/var/backups/drv-bot/postgres-$stamp.dump" "/var/backups/drv-bot/files-$stamp.tar.gz"
'
sudo systemctl start drv-bot drv-fluxer-bot drv-news drv-welcome drv-discord-bot
```

Leggi l'esito dei comandi: un errore non costituisce un backup riuscito. Per PostgreSQL remoto scegli la connessione appropriata e credenziali protette. Mantieni le copie fuori dal repository e trasferiscile anche su una destinazione separata.

Il file `drv-identity.env` è alla radice dell’archivio. Estrai in una directory privata e riposizionalo in `/etc` con proprietario root e modalità 0600. Per ripristinare ferma i servizi, ripristina PostgreSQL con gli strumenti PostgreSQL e i file mantenendo proprietari e permessi compatibili con `drvbot`, poi avvia i servizi. Non sovrascrivere un database in uso con una copia di file.

## Aggiornamenti del repository

Prima di aggiornare mantieni un backup e leggi le modifiche locali:

```bash
cd /opt/drv-bot
sudo -u drvbot git status --short
sudo -u drvbot git fetch origin
sudo -u drvbot git diff HEAD..origin/main -- README.md config env.example requirements.txt
```

I comandi presuppongono che `drvbot` possieda il clone e disponga dell'accesso GitHub necessario. Se il clone è gestito da un altro utente, scegli quell'utente per Git.

Mantieni le personalizzazioni di `config/config.yml`, `config/news.yml` e `config/welcome.txt`: sono file versionati e possono entrare in conflitto con gli aggiornamenti. Con una working tree pulita e modifiche esaminate:

```bash
sudo systemctl stop drv-bot drv-fluxer-bot drv-news drv-welcome drv-discord-bot
sudo -u drvbot git pull --ff-only
sudo -u drvbot ./venv/bin/python -m pip install -r requirements.txt
sudo systemctl start drv-bot drv-fluxer-bot drv-news drv-welcome drv-discord-bot
```

Se `pull` o l'installazione delle dipendenze falliscono, risolvi l'errore prima di proseguire. Non scegliere `reset --hard` per eliminare conflitti senza avere conservato le modifiche locali. Un aggiornamento dei soli README non richiede il riavvio dei servizi.

Il `.gitignore` esclude `.env`, file runtime di stato e SQLite. Un file già tracciato non viene escluso retroattivamente: `git rm --cached -- PERCORSO` lo toglie dall'indice mantenendolo sul disco; le versioni precedenti restano nella cronologia.

## Consultazione XP da terminale

Dopo avere caricato l'ambiente, disponi anche della CLI:

```bash
./venv/bin/python -m xp.cli leaderboard --limit 10
./venv/bin/python -m xp.cli profile arma3:nome_giocatore
./venv/bin/python -m xp.cli history arma3:nome_giocatore --limit 20
```

Scegli l'identità effettivamente registrata dal monitor. Per la gestione quotidiana dei membri leggi la [guida ai comandi Fluxer](README_COMANDI.md).