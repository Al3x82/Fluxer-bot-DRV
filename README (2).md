# DRV Community Bridge

Bot Python per la community Drunken Reapers Veterans. Integra Fluxer e Discord con il monitoraggio di Arma 3, Arma Reforger e TeamSpeak.

| Servizio | Avvio | Funzione |
|---|---|---|
| drv-bot | main.py | Stato server, presenze e progressione XP |
| drv-fluxer-bot | bot_main.py | Comandi, roster, War Room, corsi e qualifiche |
| drv-discord-bot | discord_main.py | Integrazione Discord e sincronizzazione dei ruoli |
| drv-news | news_main.py | Pubblicazione delle notizie |
| drv-welcome | welcome_main.py | Accoglienza su Fluxer |

## Preparazione

Su Linux con Python 3.12, dalla radice del progetto, creare un ambiente isolato.

    python3.12 -m venv venv
    venv/bin/python -m pip install -r requirements.txt
    venv/bin/python -B tools/test_public.py

Per usare i servizi, predisporre PostgreSQL e seguire [la configurazione locale](CONFIGURAZIONE_LOCALE.md). Verificare permessi, canali e ruoli prima di abilitare la sincronizzazione. Lo stato dell'accoglienza usa SQLite. Tenere separati i backup dei database e delle configurazioni dai sorgenti.

## Gestione

Le [unità systemd](systemd/README.md) assumono il percorso /opt/drv-bot. Su un'installazione esistente preservare i file locali e verificare gli account scollegati prima di riavviare Fluxer e Discord. Per validare Discord con il suo ambiente già caricato usare il comando seguente.

    venv/bin/python -B discord_main.py --check

## Prima di pubblicare

Dopo aver selezionato i file con git add, verificare l'intero contenuto dell'indice Git.

    venv/bin/python -B tools/check_index.py
    git diff --cached --stat

Il controllo esegue i test pubblici sui file dell'indice e segnala percorsi privati e possibili ID reali. Rivedere anche le modifiche in locale per individuare segreti o dati personali non riconosciuti. I test isolati non verificano i servizi in produzione.
