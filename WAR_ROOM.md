# War Room: missioni e squadre

[Indice DRV Community Bridge](README.md) · [Discord e identità](DISCORD.md) · [Addestramento](ADDESTRAMENTO.md) · [Roster](README_ROSTER.md)

Nella War Room organizzi più missioni contemporaneamente. Ogni operazione mantiene ID, scheda, squadre, obiettivi e iscrizioni indipendenti. La modalità mista permette ai membri di scegliere il posto durante le iscrizioni e allo staff di gestire la formazione.

## Attivazione e accesso

Scegli un canale testuale e disponi del suo ID in `.env`:

```dotenv
WAR_ROOM_CHANNEL_ID=ID_CANALE_WAR_ROOM
```

Mantieni `FLUXER_BOT_GUILD_ID` sulla community del canale. Concedi ai membri lettura e invio comandi; al bot accesso, invio e lettura cronologia. Dopo la modifica riavvia `drv-fluxer-bot`.

Il canale ha un'eccezione per `.war`, `.corso`, `.training` e `.qualifiche`, anche se non compare in `FLUXER_BOT_CHANNEL_IDS`. Non estende l'accesso agli altri comandi.

Gli organizzatori sono gli amministratori del bot, gli operatori e i membri dei ruoli staff configurati. I comandi personali `partecipa`, `riserva` e `lascia` non richiedono un ruolo Fluxer chiamato PUBLIC: sono azioni accessibili ai membri durante le iscrizioni.

## ID e scheda persistente

```text
.war aiuto
.war crea "Operazione Stazione Radio"
.war lista [PAGINA]
.war storico [PAGINA]
.war ID mostra
.war mostra ID
.war qualifiche
```

Scegli sempre l'ID restituito dal bot. Puoi creare missioni con lo stesso titolo: gli ID le distinguono. Liste e storico mostrano 15 voci per pagina; lo storico comprende anche le operazioni attive.

Con una sola missione attiva puoi omettere l'ID; con più missioni attive è necessario. Senza missioni attive, `.war mostra` consulta l'ultima archiviata. Corsi e sessioni usano comandi dedicati: `.war` non modifica gli addestramenti.

La scheda pubblicata alla creazione è quella che si aggiorna sullo stesso messaggio. **`mostra` produce una copia di consultazione**, non una nuova scheda sincronizzata.

## Preparazione della missione

Disponi dei comandi seguenti come organizzatore:

```text
.war ID titolo Nuovo titolo
.war ID briefing Briefing dell'operazione
.war ID gioco arma3
.war ID data YYYY-MM-DD HH:MM
.war ID squadra crea Alpha 4
.war ID ruolo aggiungi Alpha Caposquadra
.war ID ruolo aggiungi Alpha Medico
.war ID ruolo aggiungi Alpha "Fuciliere 1"
.war ID ruolo aggiungi Alpha "Fuciliere 2"
.war ID obiettivo aggiungi Conquistare la stazione radio
.war ID obiettivo aggiungi Difendere la posizione
```

Scegli `arma3` oppure `reforger`. La data segue `Europe/Rome`, ad esempio `2026-11-07 21:30`. Racchiudi i nomi con spazi tra virgolette; i nomi di squadre e posti distinguono maiuscole e minuscole.

La capienza di una squadra va da 1 a 32 e limita i posti definibili: non li crea automaticamente. Per ruoli ripetuti scegli nomi distinti, come “Fuciliere 1” e “Fuciliere 2”.

Nella versione corrente non disponi di comandi per eliminare o rinominare squadre/posti, cambiare la capienza di una squadra o rimuovere un obiettivo missione. `rimuovi @utente` libera una persona dalla formazione, non elimina la squadra. Scegli quindi la struttura prima di aprire le iscrizioni.

## Iscrizioni e assegnazioni

Come organizzatore apri con:

```text
.war ID apri
```

Come membro scegli il posto o la riserva:

```text
.war ID partecipa Alpha Medico
.war ID riserva
.war ID lascia
```

`partecipa` iscrive chi scrive: non accetta una menzione per iscrivere un'altra persona. Ogni membro può occupare un posto oppure essere in riserva per ciascuna missione. Cambiare posto libera quello precedente soltanto dopo il superamento dei controlli. Le riserve non vengono promosse automaticamente.

Come organizzatore disponi di:

```text
.war ID assegna @utente Alpha Caposquadra
.war ID rimuovi @utente
```

Un posto occupato non viene sovrascritto: sposta o rimuovi prima l'occupante. Dopo il blocco soltanto lo staff può correggere la formazione. Puoi partecipare a più operazioni, ma il bot non controlla le sovrapposizioni di orario.

## Qualifiche per i posti

I nomi dei posti sono separati dai ruoli Fluxer. Chiamare un posto “Medico” non gli attribuisce automaticamente un requisito.

Scegli esplicitamente una qualifica configurata:

```text
.war ID ruolo requisito Alpha Medico Medico consigliata
.war ID ruolo requisito Alpha Medico Medico obbligatoria
.war ID ruolo requisito Alpha Medico nessuno
```

- **Libero:** nessun requisito.
- **Consigliata:** ottieni l'iscrizione anche senza il ruolo, con avviso.
- **Obbligatoria:** l'assenza del ruolo impedisce sia `partecipa` sia l'assegnazione ordinaria dello staff.

Se ometti la modalità, vale `community.war_room.default_requirement_mode`, impostata a `consigliata` nella configurazione distribuita. I requisiti storici privi di modalità restano obbligatori.

Lo staff dispone della deroga esplicita:

```text
.war ID deroga @utente Alpha Medico "Affiancamento con un medico qualificato"
```

La motivazione è obbligatoria, entro 200 caratteri. La deroga assegna il posto e resta nel registro, ma non concede la qualifica Fluxer.

Un errore nella lettura dei ruoli o una qualifica non configurata blocca la modifica anche in modalità consigliata. Cambiare requisito verifica l'occupante attuale e cancella la precedente deroga; lasciare o spostare l'utente elimina la sua deroga. La revoca successiva di una qualifica non espelle automaticamente chi è già iscritto.

## Svolgimento e chiusura

```text
.war ID blocca
.war ID sblocca
.war ID avvia
.war ID obiettivo INDICE "in corso"
.war ID obiettivo INDICE completato
.war ID termina Obiettivi raggiunti
.war ID annulla Motivo dell'annullamento
```

Il ciclo ordinario è **preparazione → iscrizioni aperte → bloccata → in corso → conclusa**. `sblocca` riapre una missione bloccata; `avvia` richiede il blocco. `annulla` chiude una missione non ancora conclusa o annullata.

Per gli obiettivi scegli `"da fare"`, `"in corso"`, `completato` o `fallito`. `INDICE` è la posizione dell'obiettivo nella scheda, a partire da 1, e non l'ID della missione.

Mantieni esito e motivo nel testo di chiusura per rendere leggibile lo storico. La scheda conclusa resta consultabile e non accetta ulteriori modifiche operative. La conclusione non assegna XP, qualifiche o completamenti al roster: disponi dei relativi comandi nelle guide dedicate.

## Pubblicazione e recupero

PostgreSQL conserva dati, audit e ID dei messaggi. Il publisher riprova periodicamente gli aggiornamenti rimasti pendenti; il limite della scheda è 3800 caratteri prima del marcatore finale.

Se una scheda viene cancellata, **la cancellazione viene rilevata al successivo aggiornamento effettivo**, tramite HTTP 404; il ciclo seguente la ripubblica con un nuovo ID messaggio. `mostra` da solo non forza questo processo. Le schede già concluse non vengono controllate continuamente se non hanno aggiornamenti pendenti.

Per un invio dall'esito incerto, cerca prima il messaggio nel canale. Se esiste, disponi del recupero staff:

```text
.war ID collega ID_MESSAGGIO
```

Il bot controlla autore e marcatore dell'operazione. Se il messaggio non esiste, non disponi di un comando pubblico equivalente ad `absent`: occorre una riconciliazione amministrativa mirata del record, dopo avere accertato l'assenza del messaggio. Mantieni la prenotazione finché l'esito non è chiarito.

Comandi e risposte restano messaggi separati dalla scheda: questa versione non applica una pulizia automatica dei messaggi degli utenti.