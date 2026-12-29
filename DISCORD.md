# Discord e identità DRV

[Indice](README.md) · [Modelli locali](CONFIGURAZIONE_LOCALE.md) · [Servizi](README_SERVIZI.md)

## Collegare due account

1. Scrivi `.drv` in un canale comandi abilitato. Usa `.drv id` per controllare il tuo identificativo.
2. Da Fluxer scrivi `.drv collega discord ID_NUMERICO` usando l'ID del tuo utente Discord. Per partire da Discord usa `.drv collega fluxer ID_NUMERICO`.
3. Entro cinque minuti, dall'account di destinazione invia il comando ricevuto, ad esempio `.drv conferma DRV-000001`. Sostituisci il codice con quello della richiesta.
4. Controlla il profilo con `.drv` da entrambi gli account. Per ritirare una richiesta in sospeso usa `.drv annulla` dall'account di origine.

Se trovi due profili con progressi distinti, chiedi allo staff di verificare le associazioni prima di procedere. Non confermare richieste che non hai iniziato.

| Su Discord | Comando |
| --- | --- |
| Progressione e posizione | `.xp`, `.rank` |
| Classifica per gioco | `.top arma3 10`, `.top reforger 10` |
| Qualifiche | `.qualifiche`, `.qualifiche lista` |

## Database e identità

Il servizio Discord legge `DATABASE_URL` da `/etc/drv-identity.env`. La connessione deve raggiungere il database del bot con i permessi necessari. Il controllo `--check-identity` legge le tabelle `drv_members`, `drv_identities`, `drv_identity_requests`, `drv_legacy_links` e `players`. La voce **Solo Discord** conta i profili attivi con Discord e senza Fluxer. Non indica da sola un errore.

Su un database vuoto la creazione del database PostgreSQL non basta. `tools/identity_setup.py` presuppone che esistano già le tabelle di base e di audit. Gli strumenti di importazione storica richiedono una verifica sui dati della propria community. Evita di eseguire `apply` su un database operativo senza prova su copia e backup ripristinabile.

## Configurazione dell'amministratore

Crea il bot Discord e abilita la lettura del contenuto dei messaggi per i comandi testuali. Concedi accesso ai canali utilizzati e colloca il bot sopra i ruoli che deve gestire. Dalla radice del progetto crea solo i file mancanti.

```bash
sudo test -e /opt/drv-bot/drv-discord.env || sudo install -m 600 drv-discord.env.example /opt/drv-bot/drv-discord.env
sudo test -e /etc/drv-identity.env || sudo install -m 600 drv-identity.env.example /etc/drv-identity.env
sudoedit /opt/drv-bot/drv-discord.env /etc/drv-identity.env
```

| Variabile | Valore da verificare |
| --- | --- |
| `DISCORD_BOT_TOKEN` | Token del bot, solo nel file locale |
| `DISCORD_GUILD_ID` | `discord_guild` in `config/drv_ids.json` |
| `DISCORD_COMMAND_CHANNEL_IDS` | ID separati da virgola. Un suffisso come `:help+status` limita i comandi del canale |
| `DISCORD_STATUS_CHANNEL_ID` | Canale di destinazione dello stato |
| `STATE_FILE` | Stesso percorso del monitor, leggibile da drvbot |
| `DRV_ROSTER_SOURCE_GUILD` | Community Fluxer di origine |
| `DISCORD_ROSTER_CHANNEL_ID` | Canale Discord di destinazione |
| `DISCORD_XP_ROLE_IDS` | Dieci ID nello stesso ordine di `discord_xp` |
| `DISCORD_WAR_SOURCE_CHANNEL_ID` | `fluxer_war` |
| `DISCORD_WAR_ROOM_CHANNEL_ID` | `discord_war` |

Allinea le chiavi delle qualifiche in `config/discord_qualification_roles.json` a quelle Fluxer e inserisci i ruoli Discord. Mantieni `DISCORD_WAR_JOIN=0` durante il collaudo. Passa a `1` solo dopo aver verificato profili, canali e qualifiche.

## Verifica prima dell'avvio

Con il monitor attivo, esegui le due verifiche senza esporre i token nella riga di comando. Le unità temporanee leggono gli stessi file di ambiente del servizio Discord.

```bash
for check in --check-identity --check; do
    sudo systemd-run --wait --pipe --collect --uid=drvbot --gid=drvbot \
        --working-directory=/opt/drv-bot \
        -p EnvironmentFile=/opt/drv-bot/drv-discord.env \
        -p EnvironmentFile=/etc/drv-identity.env \
        /opt/drv-bot/venv/bin/python -B discord_main.py "$check" || break
done
```

Se manca una tabella, verifica lo schema e il database selezionato. Se il JSON non è leggibile, controlla il monitor, il percorso e i permessi. I controlli locali non provano il collegamento al gateway.

Dopo aver installato l'unità e verificato entrambi gli esiti, avvia Discord e prova `.help` e `.drv` in un canale abilitato.

```bash
sudo systemctl enable --now drv-discord-bot
sudo journalctl -u drv-discord-bot -n 50 --no-pager
```
