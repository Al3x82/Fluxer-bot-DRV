# Addestramento DRV

[Indice DRV Community Bridge](README.md) · [Discord e identità](DISCORD.md) · [Configurazione](README_CONFIGURAZIONE.md) · [War Room](WAR_ROOM.md)

Scegli un programma riutilizzabile, disponi un istruttore autorizzato e mantieni separate iscrizione, valutazione e qualifica ottenuta.

## Attivazione

Disponi di `WAR_ROOM_CHANNEL_ID` in `.env`, di `FLUXER_BOT_GUILD_ID` e della sezione `community.training.enabled: true` nel YAML. Mantieni gli ID dei ruoli soltanto in `community.war_room.qualification_role_ids`; scegli nomi e ID distinti. Per assegnare le qualifiche il bot richiede Gestisci ruoli e ruoli senza permessi, non gestiti e inferiori al proprio. Dopo le modifiche riavvia `drv-fluxer-bot`.

I corsi e le valutazioni risiedono in PostgreSQL; non serve un nuovo servizio systemd. Il publisher della War Room mantiene anche le schede delle sessioni.

## Modello
Un corso è un programma riutilizzabile con gioco, mod, preparazione, obiettivi, durata, capienza, qualifica finale facoltativa e prerequisito facoltativo. Ogni sessione copia il programma del corso al momento della creazione: modificare un corso non riscrive le serate già organizzate. Le autorizzazioni degli istruttori, invece, sono sempre controllate sul corso attuale.

I corsi hanno ID propri. Le sessioni condividono la sequenza ID della War Room con le missioni; i comandi .training e .war separano rigorosamente i due tipi. .war non può modificare una sessione di addestramento. La scheda 🎓 si aggiorna sullo stesso messaggio; .training ID mostra produce solo una copia di consultazione.

Corsi e ruoli non vengono creati automaticamente. Scegli i ruoli della tua community e mantieni la relativa mappa nel file di configurazione. Una qualifica richiesta come prerequisito deve già esistere in quella mappa.

## Responsabilità
- Staff: crea/modifica/archivia corsi, abilita gli istruttori, crea sessioni, nomina istruttore e assistente, corregge esiti, assegna/revoca qualifiche con motivazione.
- Istruttore: deve essere abilitato su quel corso E nominato come istruttore principale della sessione. Gestisce calendario, programma della sessione, apertura/chiusura e valutazioni. La revoca dell'abilitazione interrompe immediatamente queste autorizzazioni.
- Assistente: deve essere abilitato sul corso e nominato dallo staff; compare nella scheda come supporto. Non valuta, non modifica la sessione e non accede alle note altrui. Per assumere la gestione va nominato istruttore principale.
- Membro: consulta, si iscrive, va in riserva, lascia e consulta in DM il proprio percorso.

Staff significa la policy già esistente: FLUXER_BOT_ADMIN_IDS, BOT_OPERATOR_IDS oppure community.staff_role_ids. Qualifica operativa e autorizzazione a insegnare sono separate.

## Predisponi il corso
Tutti i comandi pubblici seguenti vanno nella War Room. Scegli gli ID e le menzioni reali; racchiudi tra virgolette i nomi con spazi. Leggi `[pagina]` come argomento facoltativo: non scrivere le parentesi nel comando.

```text
.corso crea "Medico base" arma3 Medico
.corso lista [PAGINA]
.corso mostra ID_CORSO
.corso ID_CORSO programma "Triage, stabilizzazione ed evacuazione sotto copertura"
.corso ID_CORSO mods "ACE e modset DRV della serata"
.corso ID_CORSO preparazione "Mod aggiornate, TeamSpeak e configurazione radio verificati"
.corso ID_CORSO durata 90
.corso ID_CORSO posti 6
.corso ID_CORSO obiettivo aggiungi "Valutare e stabilizzare un ferito"
.corso ID_CORSO obiettivo aggiungi "Organizzare l’evacuazione con copertura"
.corso ID_CORSO istruttore @ISTRUTTORE abilita
.corso ID_CORSO istruttore @ASSISTENTE abilita
```

Per un corso senza qualifica finale scegli `nessuno` al posto di Medico alla creazione. Per un requisito di accesso scegli una qualifica già configurata:

```text
.corso ID_CORSO requisito "QUALIFICA_CONFIGURATA"
.corso ID_CORSO requisito nessuno
.corso ID_CORSO obiettivo rimuovi INDICE
.corso ID_CORSO istruttore @utente revoca
.corso ID_CORSO archivia
```

Un corso archiviato non genera nuove sessioni; quelle esistenti conservano il programma. Si possono ancora revocare/abilitare istruttori per gestire le sessioni esistenti. Il nome della qualifica finale e il gioco sono fissati alla creazione del corso; per un percorso differente crea un nuovo corso.

## Predisponi una sessione

```text
.training crea ID_CORSO "Addestramento medico — sabato"
.training ID istruttore @ISTRUTTORE
.training ID assistente @ASSISTENTE
.training ID data 2026-10-24 21:30
.training ID durata 90
.training ID posti 6
.training ID mods "Modset della serata"
.training ID preparazione "Verificare radio e TeamSpeak"
.training ID briefing "Programma della sessione"
.training ID obiettivo aggiungi "Esercitazione finale a coppie"
.training ID obiettivo rimuovi INDICE
.training ID mostra
.training ID apri
```

Per togliere l'assistente: .training ID assistente nessuno. Istruttore e assistente non occupano i posti allievo e non possono iscriversi alla stessa sessione come allievi.

```text
.training lista
.training lista PAGINA
.training storico
.training storico PAGINA
.training ID partecipa
.training ID riserva
.training ID lascia
```

Iscriversi richiede posto libero e l'eventuale prerequisito del corso. Le riserve non richiedono la qualifica e non vengono promosse automaticamente: quando si libera un posto il membro usa partecipa. Il passaggio fra riserva e iscritto è atomico; se un controllo fallisce rimane la posizione precedente.

Durata: 1–1440 minuti; capienza: 1–32 allievi; massimo 8 obiettivi. Gli spazi dipendono anche dal limite di lunghezza della scheda: se il messaggio supera 3800 caratteri la modifica viene rifiutata senza perdere dati.

## Svolgimento e valutazioni

```text
.training ID blocca
.training ID sblocca
.training ID avvia
.training ID esito @ALLIEVO idoneo
.training ID esito @ALLIEVO "da completare"
.training ID esito @ALLIEVO "da ripetere"
.training ID esito @ALLIEVO assente
.training ID termina
.training ID annulla "Motivo dell’annullamento"
```

Flusso: preparazione → iscrizioni aperte → bloccata → in corso → conclusa. Prima dell'apertura servono data e istruttore autorizzato. sblocca riapre le iscrizioni da bloccata. Le valutazioni si registrano durante in corso; dopo la conclusione le corregge soltanto lo staff. Per terminare occorre un esito per ogni iscritto, inclusi gli assenti.

| Esito | Effetto |
|---|---|
| idoneo | Registra l'esito e richiede il ruolo previsto dal corso, se configurato |
| da completare | Conserva partecipazione ed esito; le parti mancanti si annotano in privato |
| da ripetere | Conserva partecipazione, senza richiedere qualifiche |
| assente | Registra l'assenza; non assegna formazione completata né qualifica |

La qualifica viene richiesta quando si registra idoneo, senza aspettare termina. Non basta iscriversi o risultare presenti. Le sessioni non attribuiscono XP o missioni completate al roster.

Correggere un esito idoneo annulla un'assegnazione ancora pendente originata da quella valutazione, ma non revoca ruoli già posseduti: potrebbero essere stati ottenuti altrove. Per una revoca usa il comando qualifiche revoca con motivazione. Anche l'annullamento della sessione non revoca qualifiche già ottenute.

## Note e percorso privati
Scegli un DM individuale con il bot. Non incollare questi testi nei canali pubblici: il bot non può impedire che un testo scritto dall'utente in un canale sia già stato visto.

L'istruttore principale autorizzato o lo staff può scrivere:

```text
.training ID nota @ALLIEVO "Triage e stabilizzazione superati; completare evacuazione sotto copertura"
.training ID valutazione @ALLIEVO
.training percorso @ALLIEVO
.training percorso @ALLIEVO PAGINA
```

L'allievo può leggere:

```text
.training ID valutazione
.training percorso
```

Le note sono riservate a staff, istruttore principale autorizzato e interessato. Gli altri membri e gli assistenti non possono leggerle. Il percorso mostra fino a cinque sessioni per pagina; per la nota completa si consulta la singola valutazione. Una nuova nota sostituisce quella corrente, conservando quella precedente nel registro amministrativo. Massimo 1800 caratteri.

Le note sono conservate nel database del bot e nei DM dei partecipanti autorizzati: la protezione riguarda i comandi e le schede pubbliche, non l'accesso amministrativo al database/server. Il comando esito e il suo testo possono essere visibili nella War Room; sono i dettagli delle note a essere privati.

## Qualifiche, registro e roster

```text
.qualifiche
.qualifiche @utente
.qualifiche assegna @utente "Medico" "Riconoscimento formazione precedente"
.qualifiche revoca @utente "Medico" "Qualifica assegnata per errore"
```

Assegnazione e revoca sono riservate allo staff. Ogni richiesta conserva autore, data, destinatario, ruolo e motivazione; gli esiti idoneo riportano automaticamente corso e sessione come motivazione. Le modifiche manuali fatte direttamente nell'interfaccia Fluxer sono visibili al bot tramite i ruoli correnti, ma non diventano retroattivamente eventi del suo registro.

Nel roster compaiono solo le qualifiche attualmente possedute; non note né giudizi. Dopo un cambio ruolo eseguito dal bot si tenta subito l'aggiornamento della scheda dei membri bindati; resta anche la sincronizzazione periodica già configurata. Per una modifica fatta direttamente su Fluxer usa .roster refresh @utente o attendi il ciclo.

Lo staff, in DM, può vedere:

```text
.qualifiche operazioni
.qualifiche operazioni PAGINA
.qualifiche registro
.qualifiche registro PAGINA
```

operazioni mostra richieste di ruolo e stato (pending, done, superseded, cancelled); registro conserva comandi, valutazioni e modifiche delle note. Lo staff può richiedere nella War Room:

```text
.qualifiche riprova ID_RICHIESTA
.qualifiche annulla ID_RICHIESTA "Motivazione"
```

Gli errori di rete/permessi lasciano la richiesta pendente, con ritenti progressivi fino a un'ora. Prima di ogni ritento viene letto il ruolo attuale, così una risposta persa non causa una riapplicazione cieca. Una nuova richiesta per la stessa persona e ruolo sostituisce le precedenti richieste pendenti. Annullare una richiesta non è una revoca: se una chiamata precedente ha avuto esito incerto, verifica .qualifiche e usa revoca se necessario.

Gli ID dei ruoli stanno soltanto in community.war_room.qualification_role_ids. Le etichette descrittive del roster si possono personalizzare in qualification_labels, per esempio "Medico": "Medico · Arma 3 / ACE", purché la descrizione corrisponda alla qualifica scelta. Le etichette non cambiano i controlli: un solo ID Medico vale ovunque venga richiesto. Per qualifiche distinte fra giochi occorrono ruoli e nomi distinti.

## Requisiti delle missioni

```text
.war ID ruolo requisito Alpha Medico Medico consigliata
.war ID ruolo requisito Alpha Medico Medico obbligatoria
.war ID ruolo requisito Alpha Medico nessuno
.war ID deroga @utente Alpha Medico "Affiancamento con medico qualificato"
```

- Libero: nessun requisito.
- Consigliata: se manca il ruolo, iscrizione accettata con avviso.
- Obbligatoria: se manca il ruolo, partecipa e assegna vengono rifiutati senza cambiare la posizione precedente.
- Deroga: soltanto lo staff può assegnare esplicitamente quel posto senza qualifica, fornendo una motivazione. La deroga è visibile sulla scheda e conservata nel registro War Room con autore/data; non concede il ruolo Fluxer.

La configurazione default_requirement_mode: consigliata si applica quando imposti un nuovo requisito senza indicarne la modalità. I requisiti salvati con la versione precedente restano obbligatori. Una qualifica non configurata o un errore nella lettura dei ruoli non viene interpretato come assenza della qualifica: l'iscrizione viene fermata anche in modalità consigliata.

Cambiare un requisito verifica l'occupante già presente e cancella l'eventuale vecchia deroga di quel posto. Lasciare/spostare/rimuovere l'utente cancella la sua deroga; una nuova iscrizione viene ricontrollata. La revoca di un ruolo in Fluxer non espelle automaticamente gli iscritti già presenti nelle missioni: lo staff deve gestire queste situazioni.

## Aiuto e pubblicazione

Ottieni la sintassi disponibile con `.corso aiuto`, `.training aiuto` e `.qualifiche aiuto` nella War Room. Mantieni distinto `ID_CORSO` dall'ID della sessione e da `ID_RICHIESTA`, che identifica una modifica di ruolo nella coda.

## Pubblicazione e recupero
Il publisher War Room aggiorna sia missioni sia sessioni. In caso di cancellazione di una scheda, la prima modifica successiva rileva l'assenza e il ciclo seguente la ripubblica: ID sessione invariato, ID messaggio nuovo. mostra non forza la ricreazione.

Se un invio ha esito incerto il bot non ripete alla cieca la pubblicazione. Verifica la scheda nel canale e collega il suo messaggio:

```text
.training ID collega ID_MESSAGGIO
```

Il comando controlla autore bot e marcatore Operazione #ID. I guasti di una scheda non impediscono l'aggiornamento delle altre. Una scheda conclusa senza aggiornamenti pendenti non viene controllata continuamente: `mostra` resta una consultazione dei dati salvati.

## Limiti operativi

Mantieni un esito per ogni allievo prima di terminare. Non sono previsti promozione automatica delle riserve, controllo dei conflitti di calendario, scadenza automatica delle qualifiche o trasferimento automatico degli obiettivi incompleti tra sessioni. Per riprendere un percorso leggi la valutazione precedente e disponi il programma della nuova sessione.