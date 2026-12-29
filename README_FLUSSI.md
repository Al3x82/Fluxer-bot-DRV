# Flussi operativi DRV

[Indice](README.md) · [Roster](README_ROSTER.md) · [War Room](WAR_ROOM.md) · [Addestramento](ADDESTRAMENTO.md)

Sostituisci ID, ID_CORSO, CODICE e @utente con i valori reali. I comandi nei riquadri vanno inviati uno alla volta.

## 1. Roster: collegamento e scheda del membro

Lo staff sceglie un giocatore già rilevato dal monitor. Per i comandi completi consulta la [guida al roster](README_ROSTER.md#collega-e-aggiorna-le-schede).

```mermaid
flowchart TD
    A[Giocatore rilevato] --> B[Lo staff collega il profilo con .roster bind]
    B --> C[Sincronizzazione del roster]
    C --> D[Una scheda per membro Fluxer]
    D --> E[Lo staff rimuove un collegamento]
    E --> F{Restano collegamenti?}
    F -->|Sì| C
    F -->|No| G[Rimozione della scheda al ciclo completo]
```

Dopo la rimozione dell’ultimo collegamento, il ciclo completo elimina la scheda; lo storico resta conservato.

## 2. War Room: preparazione della missione

![Preparazione della missione](diagrams/mermaid-diagram2.png)

Puoi sostituire obbligatoria con consigliata. Per togliere il requisito:

`.war ID ruolo requisito Alpha Medico nessuno`

## 3. War Room: iscrizioni e svolgimento

![Iscrizioni e svolgimento](diagrams/mermaid-diagram3.png)

Comandi per correggere la formazione:
| Azione | Comando |
| --- | --- |
| Ritirarsi durante le iscrizioni | `.war ID lascia` |
| Rimuovere un membro, come staff | `.war ID rimuovi @utente` |
| Riaprire una missione bloccata | `.war ID sblocca` |
| Assegnare un posto in deroga | `.war ID deroga @utente Alpha Medico "Affiancamento autorizzato"` |
| Annullare la missione | `.war ID annulla Motivo dell'annullamento` |

## 4. Corso: definizione del programma

Prima crea i ruoli qualifica in Fluxer e inserisci i loro ID nel file di configurazione.

![Definizione del corso](diagrams/mermaid-diagram4.png)

Per richiedere una qualifica d’ingresso, sostituisci `nessuno` con il nome di una qualifica configurata.

## 5. Training: organizzazione della sessione
Un corso può generare più sessioni, ognuna con il proprio ID.

![Organizzazione della sessione](diagrams/mermaid-diagram5.png)

L’assistente deve essere abilitato sul corso. Per rimuoverlo usa .training ID assistente nessuno. Durante le iscrizioni l’allievo può ritirarsi con `.training ID lascia`.

## 6. Valutazione e assegnazione della qualifica

![Valutazione e qualifica](diagrams/mermaid-diagram6.png)

La qualifica viene richiesta all’esito `idoneo`, senza aspettare `termina`. La semplice partecipazione non assegna qualifiche.

## 7. Percorso privato e gestione qualifiche

| Chi e dove | Comando | Scopo |
| --- | --- | --- |
| Allievo, in DM | `.training ID valutazione` | Leggere la propria valutazione |
| Allievo, in DM | `.training percorso` | Consultare il proprio percorso |
| Staff o istruttore autorizzato, in DM | `.training ID valutazione @allievo` | Leggere la valutazione accessibile |
| Staff o istruttore autorizzato, in DM | `.training percorso @allievo` | Consultare le sessioni accessibili |
| Membro, in War Room | `.qualifiche` | Vedere le proprie qualifiche |
| Membro, in War Room | `.qualifiche @utente` | Vedere le qualifiche del membro |
| Staff, in War Room | `.qualifiche assegna @utente Medico "Motivo"` | Riconoscere una qualifica |
| Staff, in War Room | `.qualifiche revoca @utente Medico "Motivo"` | Revocare una qualifica |
| Staff, in DM | `.qualifiche operazioni` | Controllare le richieste di modifica ruolo |
| Staff, in DM | `.qualifiche registro` | Consultare l’audit |

## 8. Missione conclusa → distintivo nel roster

![Registrazione della missione nel roster](diagrams/mermaid-diagram8.png)

La registrazione nel roster è una decisione dello staff: `.war ID termina` non esegue automaticamente `.mission complete`. Per un evento che non deve incrementare le missioni completate scegli il tipo `event` al posto di `mission`.
