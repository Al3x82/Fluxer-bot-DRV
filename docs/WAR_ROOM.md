# War Room DRV

Modulo opzionale per organizzare una missione attiva alla volta nella community configurata. Scelta libera di squadra e posto durante le iscrizioni; gli organizzatori possono correggere le assegnazioni anche dopo il blocco. Ruoli operativi separati dai ruoli Fluxer.

## Attivazione

Dopo avere integrato il ramo nel codice del server:

1. Crea un canale testuale `war-room` in Fluxer. Consenti ai partecipanti di leggerlo e scrivere comandi; al bot di leggere, inviare e modificare i propri messaggi.
2. Aggiungi al file `/opt/drv-bot/.env`:

```dotenv
WAR_ROOM_CHANNEL_ID=ID_NUMERICO_DEL_CANALE
```

3. Verifica che `FLUXER_BOT_GUILD_ID` identifichi la community. Gli organizzatori sono gli admin in `FLUXER_BOT_ADMIN_IDS`, gli operatori in `BOT_OPERATOR_IDS` e i membri dei ruoli `community.staff_role_ids` già configurati.
4. Riavvia:

```bash
sudo systemctl restart drv-fluxer-bot
sudo journalctl -u drv-fluxer-bot -n 60 --no-pager
```

Il servizio deve già caricare `.env`. Se modifichi l'unità systemd, esegui anche `sudo systemctl daemon-reload` prima del riavvio. Non serve aggiungere il canale a `FLUXER_BOT_CHANNEL_IDS`: l'eccezione consente soltanto `.war` nel canale configurato, rispettando il filtro della community.

Senza `WAR_ROOM_CHANNEL_ID` il modulo resta disabilitato. Le tre strutture PostgreSQL (missioni, indice univoco della missione attiva, audit dei comandi) sono create automaticamente all'avvio. Non vengono modificati dati XP o roster.

## Prima operazione

Esegui un comando alla volta:

```text
.war crea "Ultimo Giro"
.war gioco reforger
.war data 2026-10-17 21:30
.war briefing Conquistare e difendere la stazione radio.
.war squadra crea Alpha 4
.war ruolo aggiungi Alpha Caposquadra
.war ruolo aggiungi Alpha Medico
.war ruolo aggiungi Alpha "Fuciliere 1"
.war ruolo aggiungi Alpha "Fuciliere 2"
.war obiettivo aggiungi Conquistare la stazione radio
.war obiettivo aggiungi Difendere la posizione
.war apri
```

Giocatori:

```text
.war partecipa Alpha Medico
.war riserva
.war lascia
```

Staff:

```text
.war assegna @utente Alpha Caposquadra
.war blocca
.war avvia
.war obiettivo 1 completato
.war termina Obiettivi raggiunti
```

Sostituisci `@utente` con una menzione reale o un ID numerico. `.war aiuto` mostra tutti i comandi. Il prefisso segue `FLUXER_BOT_PREFIX`; gli esempi presuppongono `.`. I nomi sono sensibili alle maiuscole; racchiudi quelli con spazi tra virgolette.

## Regole

- Preparazione → iscrizioni aperte → bloccata → in corso → conclusa.
- `.war sblocca` riapre una formazione bloccata; `.war annulla <motivo>` annulla un'operazione non conclusa.
- Ogni persona occupa un solo posto oppure è riserva; cambiare posto libera quello precedente. I posti occupati non vengono sovrascritti: lo staff deve prima spostare o rimuovere l'occupante.
- Per più fucilieri crea posti distinti, ad esempio `Fuciliere 1` e `Fuciliere 2`. La capienza della squadra limita i posti definibili; non crea ruoli automaticamente.
- Dopo il blocco i giocatori non possono cambiare né ritirarsi: devono contattare lo staff.
- Le riserve non sono promosse automaticamente.
- `.war mostra` visualizza i dati correnti; `.war storico` elenca le ultime 15 operazioni; `.war mostra ID` consulta una scheda archiviata.
- Una scheda persistente per operazione, aggiornata sullo stesso messaggio. Alla conclusione resta come archivio; la missione successiva ha una nuova scheda. Le risposte ai comandi sono messaggi separati.
- Il testo della scheda è limitato a 3800 caratteri: un aggiornamento troppo lungo viene rifiutato senza salvare modifiche parziali.
- La chiusura non assegna automaticamente missioni completate, sticker o XP: il registro roster resta gestito dallo staff.

## Persistenza e recupero

Missioni e ID dei messaggi risiedono in PostgreSQL. I comandi sono serializzati per community e deduplicati mediante ID messaggio. Il bot riprova ogni 30 secondi gli aggiornamenti non completati, anche dopo un riavvio. Una scheda eliminata viene ricreata dopo una risposta HTTP 404.

Se l'invio iniziale ha esito incerto (timeout, errore server o arresto tra invio e salvataggio), il bot non ripubblica alla cieca. Se la scheda è presente, lo staff esegue `.war collega ID_MESSAGGIO`: vengono verificati autore bot e numero operazione. Prima di creare la missione successiva, risolvi eventuali invii incerti. Se il messaggio non esiste, è necessario verificare il canale e ripristinare manualmente il flag `publishing` della riga interessata nel database; non azzerarlo senza verifica, per evitare duplicati.

I log riportano gli errori; `.war mostra` permette di leggere i dati salvati anche se la pubblicazione non è riuscita. Esegui il backup PostgreSQL con le normali procedure del progetto.

## Verifica

```bash
python3 -m unittest discover -s tests -p test_war_room.py -v
```

Test automatici: permessi, iscrizioni, posti occupati, riserve, blocco, ciclo missione, limiti testo, obiettivi e controllo contesto. Prima dell'uso operativo prova con due account nel canale: prenotazione simultanea dello stesso posto, blocco e assegnazione staff, riavvio del servizio e aggiornamento dello stesso ID messaggio. Le chiamate reali Fluxer e PostgreSQL vanno verificate nell'ambiente del server.
