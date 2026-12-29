# DRV Community Bridge

Con il bot Python di **Drunken Reapers Veterans (DRV)** gestisci una community di Arma 3 e Arma Reforger su **Fluxer e Discord**. Il monitor raccoglie lo stato dei server e di TeamSpeak. Il profilo DRV collega gli account delle due piattaforme e permette ai membri di consultare progressione e qualifiche.

| Da dove partire | Guida |
| --- | --- |
| Sono un giocatore | [Collega gli account e verifica il profilo](DISCORD.md#collegare-due-account) |
| Gestisco un server esistente | [File locali](CONFIGURAZIONE_LOCALE.md) · [Backup e aggiornamenti](README_SERVIZI.md#backup) |
| Voglio aggiungere Discord | [Configurazione e collaudo](DISCORD.md) |
| Parto da zero | Leggi prima i requisiti del database qui sotto |

> **Database nuovo** — Il codice include strumenti di migrazione legati ai profili storici DRV. La procedura completa per inizializzare le identità su un database vuoto resta da validare. Puoi provare i sorgenti con dati sintetici senza avviare i bot.

## Come comunicano i servizi

```mermaid
flowchart TD
    G[Arma 3 e Reforger] --> M[Monitor]
    T[TeamSpeak] --> M
    M --> S[Stato JSON]
    M --> P[(PostgreSQL)]
    S --> F[Bot Fluxer]
    S --> D[Bot Discord]
    F <--> P
    D <--> P
```

Fluxer gestisce missioni e corsi. Discord pubblica lo stato e può mostrare roster e War Room. Le iscrizioni da Discord sono disabilitate nel modello iniziale. Il servizio di benvenuto conserva il proprio registro in SQLite.

| Servizio | Script | Funzione |
| --- | --- | --- |
| `drv-bot` | `main.py` | Stato dei server, presenze e progressione XP |
| `drv-fluxer-bot` | `bot_main.py` | Comandi, roster, War Room, corsi e qualifiche |
| `drv-discord-bot` | `discord_main.py` | Comandi Discord, pubblicazione dello stato e sincronizzazione dei ruoli |
| `drv-news` | `news_main.py` | Pubblicazione delle notizie |
| `drv-welcome` | `welcome_main.py` | Accoglienza dei nuovi membri su Fluxer |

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
| [Flussi operativi](README_FLUSSI.md) | Diagrammi di roster, missioni, corsi e qualifiche |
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

Gli esempi prevedono Ubuntu, Python 3.12, PostgreSQL locale, directory `/opt/drv-bot` e utente di servizio `drvbot`. Scegli un'installazione pulita: i comandi seguenti presuppongono che utente e directory non esistano.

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

Per provare i sorgenti in una copia temporanea con ID sintetici esegui il comando seguente. I test PostgreSQL richiedono un ambiente di collaudo separato.

```bash
sudo -u drvbot ./venv/bin/python -B tools/test_public.py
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

Verifica lo schema delle identità prima di attivare i bot. [Controlli e limiti della migrazione](DISCORD.md#database-e-identità).

## 4. Prepara la configurazione

Segui la [tabella dei modelli](CONFIGURAZIONE_LOCALE.md). Su un clone nuovo crea i file mancanti dalla radice del progetto. Su un server operativo conserva le copie già compilate.

```bash
cd /opt/drv-bot
sudo install -d -o drvbot -g drvbot -m 2770 state
sudo -u drvbot bash -eu <<'SH'
umask 077
cp -n env.example .env
for src in config/*.example.*; do
    cp -n "$src" "${src/.example./.}"
done
SH
```

Compila `.env` e i file in `config/` seguendo la [guida di configurazione](README_CONFIGURAZIONE.md). **Compila anche `config/drv_ids.json`**. I moduli che importano `drv_site` verificano subito gli ID di entrambe le piattaforme, anche se il servizio Discord è spento. I valori vuoti non superano la validazione.

```bash
sudo -u drvbot ./venv/bin/python -B -c 'from drv_site import SITE; print("Formato ID valido")'
```

Questo controllo verifica formato e duplicati. Verifica separatamente che gli ID corrispondano ai canali e ai ruoli effettivi.

## 5. Avvia i servizi configurati

Le [unità systemd](systemd/README.md) presuppongono il percorso `/opt/drv-bot`. Verifica canali, permessi e gerarchia dei ruoli prima di abilitare la sincronizzazione. Segui la [procedura systemd](README_SERVIZI.md#unità-systemd). Avvia prima il monitor e verifica che aggiorni il file di stato. Per Discord completa i [controlli di avvio](DISCORD.md#verifica-prima-dellavvio). Su un server esistente verifica gli account scollegati prima di riavviare i bot.

Se hai già caricato l’ambiente del servizio Discord, puoi verificare la configurazione e la leggibilità del file di stato con `venv/bin/python -B discord_main.py --check`.

## Prima di pubblicare modifiche

Conserva i backup dei database e delle configurazioni fuori dal repository. Dopo aver selezionato i file con `git add`, esegui questi controlli dalla radice del progetto.

```bash
git diff --cached --check
venv/bin/python -B tools/check_index.py
git diff --cached --stat
```

Lo script controlla l’intero indice Git, segnala percorsi privati e possibili ID reali ed esegue i test pubblici sui file selezionati. Rivedi anche `git diff --cached` in locale per individuare eventuali credenziali e dati personali sfuggiti ai controlli. I test isolati non verificano i servizi in produzione.

## Offri un caffè o qualche token IA

Se il progetto ti è utile, puoi sostenere il tempo di sviluppo e i costi degli strumenti IA. Le donazioni sono volontarie e non sbloccano funzioni di gioco.

[![Offri un caffè o token IA](diagrams/donate.svg)](https://paypal.me/giagno)

## Contatti

Se avete domande o richieste potete accedere al nostro canale:

https://chat.drunkenreapersveterans.org/