# War Room DRV

Modulo opzionale per organizzare più missioni contemporaneamente nella community DRV. Ogni operazione ha ID, scheda e formazione indipendenti. Scelta libera di squadra e posto durante le iscrizioni; gli organizzatori possono correggere le assegnazioni anche dopo il blocco. Ruoli operativi separati dai ruoli Fluxer.

## Attivazione

1. Creare un canale testuale `war-room` in Fluxer. Consenti ai partecipanti di leggerlo e scrivere comandi; al bot di leggere, inviare e modificare i propri messaggi.
2. Aggiungere al file `.env`:

```dotenv
WAR_ROOM_CHANNEL_ID=ID_NUMERICO_DEL_CANALE
```

3. Verifica che `FLUXER_BOT_GUILD_ID` identifichi la community. Gli organizzatori sono gli admin in `FLUXER_BOT_ADMIN_IDS`, gli operatori in `BOT_OPERATOR_IDS` e i membri dei ruoli `community.staff_role_ids` già configurati.

Non serve aggiungere il canale a `FLUXER_BOT_CHANNEL_IDS`: l'eccezione consente soltanto `.war` nel canale configurato, rispettando il filtro della community.

Senza `WAR_ROOM_CHANNEL_ID` il modulo resta disabilitato. Le tre strutture PostgreSQL (missioni, indice delle missioni attive, audit dei comandi) sono create automaticamente all'avvio. Non vengono modificati dati XP o roster.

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
- `.war mostra` visualizza i dati correnti; `.war lista [pagina]` elenca le operazioni attive e `.war storico [pagina]` tutte, 15 per pagina; `.war mostra ID` consulta una scheda archiviata.
- Una scheda persistente per operazione, aggiornata sullo stesso messaggio. Alla conclusione resta come archivio; la missione successiva ha una nuova scheda. Le risposte ai comandi sono messaggi separati.
- Il testo della scheda è limitato a 3800 caratteri: un aggiornamento troppo lungo viene rifiutato senza salvare modifiche parziali.
- La chiusura non assegna automaticamente missioni completate, sticker o XP: il registro roster resta gestito dallo staff.

## Persistenza e recupero

Missioni e ID dei messaggi risiedono in PostgreSQL. I comandi sono serializzati per community e deduplicati mediante ID messaggio. Il bot riprova ogni 30 secondi gli aggiornamenti non completati, anche dopo un riavvio. Una scheda eliminata viene ricreata dopo una risposta HTTP 404.

Se l'invio iniziale ha esito incerto (timeout, errore server o arresto tra invio e salvataggio), il bot non ripubblica alla cieca. Se la scheda è presente, lo staff esegue `.war collega ID_MESSAGGIO`: vengono verificati autore bot e numero operazione. Per scegliere la scheda da recuperare usa sempre l’ID: `.war 2 collega ID_MESSAGGIO`. Un riepilogo in errore non impedisce gli aggiornamenti delle altre operazioni. Se il messaggio non esiste, è necessario verificare il canale e ripristinare manualmente il flag `publishing` della riga interessata nel database; non azzerarlo senza verifica, per evitare duplicati.

I log riportano gli errori; `.war mostra` permette di leggere i dati salvati anche se la pubblicazione non è riuscita. Esegui il backup PostgreSQL con le normali procedure del progetto.

## Verifica

```bash
python3 -m unittest discover -s tests -p test_war_room.py -v
```

Test automatici: permessi, iscrizioni, posti occupati, riserve, blocco, ciclo missione, limiti testo, obiettivi e controllo contesto. Prima dell'uso operativo prova con due account nel canale: prenotazione simultanea dello stesso posto, blocco e assegnazione staff, riavvio del servizio e aggiornamento dello stesso ID messaggio. Le chiamate reali Fluxer e PostgreSQL vanno verificate nell'ambiente del server.


### Comandi con ID

```text
.war crea "Operazione Everon"
.war crea "Operazione Altis"
.war lista
.war 2 gioco reforger
.war 3 gioco arma3
.war 2 squadra crea Alpha 2
.war 2 ruolo aggiungi Alpha Medico
.war 2 apri
.war 2 partecipa Alpha Medico
.war 3 briefing Briefing della seconda operazione
.war 2 mostra
.war 3 mostra
```

Gli ID 2 e 3 sono esempi: usa quelli restituiti dal bot. Quando è presente una sola missione attiva restano validi i vecchi comandi senza ID. Con più missioni attive un comando senza ID viene rifiutato, salvo i comandi globali `crea`, `lista`, `storico` e `aiuto`. Con nessuna missione attiva, `.war mostra` mostra l'ultima archiviata; le modifiche richiedono una missione attiva. `.war mostra 2` resta un alias di `.war 2 mostra`.

Ogni giocatore può partecipare a più operazioni, con un solo posto per ciascuna. Bloccare, concludere o lasciare una missione non modifica le altre. Non è previsto un controllo automatico delle sovrapposizioni di orario.