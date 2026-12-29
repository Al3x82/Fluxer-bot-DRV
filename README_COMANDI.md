# Comandi, profili e gestione community

[Indice DRV Community Bridge](README.md) · [Discord e identità](DISCORD.md) · [Configurazione](README_CONFIGURAZIONE.md)

Gli esempi presuppongono `FLUXER_BOT_PREFIX=.`. Leggi `[argomento]` come facoltativo e `a|b` come scelta fra alternative: non scrivere parentesi o barre nel comando effettivo. Sostituisci `ID` e `@utente` con l'ID o la menzione pertinenti.

Per le attività organizzate disponi delle guide [Roster](README_ROSTER.md), [War Room](WAR_ROOM.md) e [Addestramento](ADDESTRAMENTO.md).

## Consultazione

| Comando | Risultato |
| --- | --- |
| `.help` | Guida dei comandi; gli amministratori vedono anche la sezione admin |
| `.ping` | Risposta sullo stato del bot |
| `.players [arma3\|reforger\|ts]` | Presenze nell'ultima rilevazione del monitor |
| `.whoami` | ID Fluxer e identità di gioco collegate |
| `.xp` | Profilo delle identità collegate e progressione |
| `.rank` | Posizione e grado del membro |
| `.leaderboard [arma3\|reforger] [N]` | Classifica delle identità di gioco |
| `.fxleaderboard [N]` | Classifica aggregata dei membri Fluxer |

Scegli da 1 a 25 risultati per le classifiche; in assenza di `N` ottieni 10 righe. Con `.leaderboard 15` ottieni la classifica senza filtro, con `.leaderboard arma3 15` quella del gioco scelto.

`.players` legge `STATE_FILE` e non esegue query immediate ai server. Una rilevazione più vecchia di `community.state_max_age_seconds` viene segnalata come non aggiornata. Server offline, assenza di giocatori e nomi non disponibili sono condizioni distinte.

Disponi anche degli alias `commands`/`comandi`, `profile`/`profilo`, `posizione`, `top`/`classifica`, `fxtop`/`fxclassifica` e `id`. Gli eventuali alias con barra sono messaggi testuali, non slash nativi.

## Collega le identità di gioco

Il monitor deve avere già rilevato il giocatore. Il nome identifica un record del database; il collegamento associa quel record all'ID Fluxer.

```text
.bind ID_UTENTE arma3 Nome giocatore
.bind ID_UTENTE reforger Nome giocatore
```

`.bind` è riservato agli ID amministratori del bot. Con roster attivo lo staff dispone anche di:

```text
.roster bind @utente arma3 Nome giocatore
.roster unbind @utente arma3
```

Quando `FLUXER_BOT_ALLOW_SELF_LINK=true` e il roster è disabilitato, il membro dispone di:

```text
.link arma3 Nome giocatore
.unlink arma3
```

Con roster abilitato, `.link` e `.unlink` personali sono disabilitati: i collegamenti restano gestiti dallo staff. `.bind` continua a essere disponibile agli amministratori.

Mantieni coerenti i nomi di gioco: le identità del progetto sono basate su gioco e nome normalizzato, non su una verifica dell'account Steam. Anche quando RCON fornisce un UID, la progressione esistente resta legata all'identità basata sul nome.

## XP, gradi e classifiche

Con la configurazione distribuita ottieni **10 XP ogni 30 minuti di gioco rilevato**, con limite di **400 XP al giorno per identità di gioco**, secondo `Europe/Rome`. Gli intervalli accreditati sono persistenti. Il monitor limita il tempo riconosciuto fra rilevazioni: una lunga assenza di monitoraggio non diventa automaticamente tempo di gioco.

TeamSpeak non assegna XP per la sola presenza. Le identità Arma 3 e Reforger hanno progressioni separate; il profilo Fluxer somma gli XP delle identità collegate.

| Livello | Grado | Soglia XP |
| --- | --- | ---: |
| 1 | Scheggia | 0 |
| 2 | Falcetto | 200 |
| 3 | Roncola | 500 |
| 4 | Falce | 1000 |
| 5 | Mannaia | 1700 |
| 6 | Aratro | 2700 |
| 7 | Motozzappa | 4000 |
| 8 | Mietitrebbia | 5700 |
| 9 | Flagello dei Campi | 7700 |
| 10 | Leggenda DRV | 10000 |

Le soglie provengono da `xp/levels.py`. Con soli XP di gioco, 10.000 XP corrispondono teoricamente a 500 ore accreditate; il grado dipende dagli XP, anche se modificati dallo staff.

Il rating è separato dagli XP: la configurazione distribuita prevede valore iniziale 1000 e intervallo 0–3000. La sola presenza o la conclusione di una War Room non modificano automaticamente il rating.

### Variazioni amministrative e ruoli

```text
.award arma3 Nome giocatore 50 Partecipazione a una attività ufficiale
.award arma3 Nome giocatore -50 Rettifica della registrazione precedente
.rolesync
.rolesync @utente
```

Disponi di questi comandi soltanto come amministratore configurato. `.award` accetta da −10.000 a +10.000 XP, escluso zero, e richiede una motivazione. Il primo intero dopo il nome viene interpretato come importo; scegli con attenzione nomi che contengono numeri. La variazione manuale non usa il limite giornaliero automatico ed è deduplicata tramite ID messaggio.

Con `community.roles.enabled=true`, `.rolesync` anticipa la sincronizzazione dei gradi. Il ciclo periodico gestisce anche retrocessioni, senza modificare ruoli fuori dalla mappa XP.

## Ticket privati

Disponi dei ticket quando il modulo è abilitato e la categoria privata è configurata.

```text
.ticket open Problema con il collegamento al profilo
.ticket list
.ticket close
```

Apri il ticket da un canale comandi consentito. Ogni membro può avere un ticket attivo; l'elenco personale mostra i propri ticket, quello staff i 20 più recenti.

Per chiudere scrivi `.ticket close` nel canale del ticket. Il richiedente e lo staff possono farlo; il canale viene rinominato e il richiedente mantiene la cronologia in sola lettura. La chiusura non cancella il canale.

Una creazione dall'esito incerto resta da verificare e non genera automaticamente un secondo canale. Mantieni il registro finché non hai accertato lo stato del canale remoto; non è disponibile un comando di riconciliazione o esportazione del transcript.

## Moderazione

Disponi dei comandi seguenti come staff, con `community.moderation.enabled=true` e i permessi API necessari al bot.

```text
.warn @utente Motivo del richiamo
.warnings @utente
.kick @utente Motivo dell'espulsione
.ban @utente Motivo del ban
.unban ID_UTENTE Motivo della revoca
.purge 20
.confirm CODICE
```

`kick`, `ban`, `unban` e `purge` richiedono conferma dello stesso autore nello stesso canale entro 120 secondi. Il codice di conferma è monouso.

Mantieni distinta la richiesta dalla sua esecuzione: un timeout può lasciare incerto l'esito remoto. Il bot conserva autore, destinatario, motivo e risultato nel registro; le modifiche REST non vengono ritentate indiscriminatamente.

`.purge` esamina da 1 a 100 messaggi precedenti al comando ed esclude quelli fissati, ricontrollandoli prima della cancellazione. La selezione non distingue messaggi di membri, staff o bot; non è una regola automatica che ripulisce la War Room. Le azioni sui membri rispettano i controlli del bot e le gerarchie dei ruoli. Proprietario, bot, autore e staff protetto non sono bersagli ordinari di moderazione.

## Interazione con altri bot

Scegli gli ID autorizzati in `FLUXER_TRUSTED_BOT_IDS` per permettere, ad esempio, a un bot esterno di richiamare `.fxleaderboard 20`. La pianificazione appartiene a quel bot esterno.

Essere nella lista dei bot fidati non conferisce privilegi staff e non aggira i comandi riservati agli utenti umani. Mantieni invariati i filtri di community, canale e autorizzazione.

## Comandi privati

I DM del bot sono riservati a note, valutazioni, percorso formativo e registri delle qualifiche. `.help`, `.ping` e i comandi generali non sono aperti in DM. Leggi la [guida addestramento](ADDESTRAMENTO.md#note-e-percorso-privati) per le sintassi e le responsabilità.