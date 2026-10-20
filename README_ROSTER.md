# Roster, missioni completate e distintivi

[Torna all'installazione](README.md) · [Configurazione](README_CONFIGURAZIONE.md)

Il roster mantiene una scheda per ID Fluxer collegato a un'identità di gioco. Ottieni grado, XP, tempo di gioco, rating, classifica, qualifiche e completamenti registrati dallo staff. I bot e gli utenti senza collegamento non generano una scheda.

## Attivazione

Scegli il canale e integra queste chiavi nella sezione `community` esistente:

```yaml
  roster:
    enabled: true
    channel_id: 'ID_CANALE_ROSTER'
    interval_seconds: 43200
```

Sostituisci l'ID, mantieni `FLUXER_BOT_GUILD_ID` sulla community corretta e concedi al bot accesso, invio, lettura cronologia e incorporamento link/immagini. Puoi mantenere il canale in sola lettura per i membri. I comandi roster vanno in un canale autorizzato da `FLUXER_BOT_CHANNEL_IDS`.

Riavvia `drv-fluxer-bot` dopo la configurazione. Le tabelle del modulo vengono create automaticamente.

## Collega e aggiorna le schede

Tutti i comandi roster e registro missioni sono riservati allo staff umano.

```text
.roster bind @utente arma3 Nome giocatore
.roster bind @utente reforger Nome giocatore
.roster unbind @utente arma3
.roster sync
.roster refresh @utente
```
![alt text](mermaid-diagram.png)
Dopo la rimozione dell’ultimo collegamento, il ciclo completo elimina la scheda; lo storico resta conservato.

Scegli un giocatore già rilevato dal monitor. Con più identità collegate allo stesso ID Fluxer ottieni una sola scheda aggregata.

Il primo ciclo parte all'avvio del bot; quelli successivi rispettano `interval_seconds`, pari a 12 ore nella configurazione distribuita. `sync` aggiorna tutto, `refresh` il membro scelto. Le registrazioni sono salvate subito; la scheda viene aggiornata al ciclo successivo, salvo aggiornamento manuale.

Le schede esistenti vengono modificate sullo stesso ID messaggio. Non disponi di un comando per riordinarle: il bot non cancella e ripubblica messaggi per cambiarne posizione. Cambiare canale nella configurazione non migra né rimuove le vecchie schede.

Dopo la rimozione dell'ultimo collegamento, il ciclo completo elimina la scheda; lo storico del membro resta nel database. Un membro non più presente nella community viene saltato, senza una cancellazione automatica del suo storico.

## Registro missioni ed eventi

Mantieni distinti i due strumenti:

- **War Room:** preparazione e svolgimento dell'operazione.
- **Registro roster:** riconoscimento esplicito di missioni completate o partecipazioni a eventi.

Concludere una War Room non registra automaticamente un completamento nel roster.

```text
.mission create CODICE mission arma3 Titolo della missione
.mission create CODICE event community Titolo dell'evento
.mission title CODICE Nuovo titolo
.mission sticker CODICE URL_HTTPS
.mission sticker CODICE -
.mission complete CODICE @utente @altro_utente
.mission revoke CODICE @utente
.mission list [PAGINA]
.mission history @utente [PAGINA]
```

Scegli un codice univoco per community: massimo 48 caratteri fra lettere minuscole, cifre, trattino e underscore. `CODICE` è una chiave testuale, distinta dall'ID numerico di una War Room. Per un'altra edizione della stessa missione scegli un altro codice.

I tipi ammessi sono `mission` ed `event`; i giochi sono `arma3`, `reforger` e `community`. Titoli e nomi giocatore in questi comandi sono testo libero dopo gli argomenti iniziali: non occorrono virgolette. Mantieni il titolo entro 180 caratteri.

`complete` richiede utenti collegati. Ripetere la stessa coppia codice/utente non incrementa il totale. Solo il tipo `mission` incrementa “Missioni completate”; `event` registra una partecipazione. L'audit conserva autore e momento della registrazione o revoca.

### Esempio operativo

```text
.mission create radio-everon mission reforger Operazione Stazione Radio
.mission sticker radio-everon https://cdn.example.org/distintivi/radio.png
.mission complete radio-everon @utente
.roster refresh @utente
```

Scegli una URL reale e una menzione valida prima dell'invio. Per un distintivo senza missione operativa puoi registrare un `event`: resterà comunque associato a una voce con titolo.

## Immagini dei distintivi e qualifiche

La versione attuale usa un embed per voce con titolo, tipo, gioco e immagine in `embed.image.url`. Non invia uno sticker nativo separato. Scegli una URL HTTPS diretta, stabile e raggiungibile dal sistema multimediale Fluxer; `-` rimuove solo l'immagine.

La scheda mostra gli ultimi dieci distintivi, mentre il totale e il registro conservano tutte le assegnazioni. Con `.mission history` leggi lo storico completo, dieci voci per pagina. Il bot non impone un layout orizzontale delle immagini: la resa dipende dal client Fluxer.

Le qualifiche mostrano i ruoli attualmente posseduti, usando le etichette configurate. Note e valutazioni dettagliate non compaiono nella scheda pubblica. Dopo modifiche manuali ai ruoli su Fluxer ottieni l'aggiornamento con `.roster refresh @utente` o attendi il ciclo periodico.

## Cancellazioni e invii incerti

Una scheda accertata come eliminata tramite HTTP 404 viene ricreata con un nuovo ID. Un timeout o un errore di permessi non autorizza una nuova pubblicazione.

Disponi di:

```text
.roster pending
.roster recover @utente ID_MESSAGGIO
.roster recover @utente absent
.roster sync
```

**Limite della versione attuale:** il controllo di `recover @utente ID_MESSAGGIO` cerca il vecchio prefisso della scheda, mentre il renderer aggiunge un divisorio e un titolo. Può quindi rifiutare una scheda valida prodotta dal formato corrente. In questo caso mantieni la prenotazione e richiedi una correzione del controllo nel codice; non scegliere `absent` per aggirare il rifiuto.

Scegli `absent` soltanto dopo avere accertato che il messaggio non esiste: cancella la prenotazione e consente un nuovo invio. Una scelta errata può generare un duplicato.