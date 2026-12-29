# Configurazioni DRV

Su una nuova installazione creare i file locali dai modelli e compilarli prima di avviare i servizi. Su un server operativo conservare quelli esistenti. Non inserire token o password nei modelli.

| Modello | Destinazione |
|---|---|
| env.example | /opt/drv-bot/.env |
| drv-discord.env.example | /opt/drv-bot/drv-discord.env |
| drv-identity.env.example | /etc/drv-identity.env |
| config/config.example.yml | config/config.yml |
| config/news.example.yml | config/news.yml |
| config/welcome.example.txt | config/welcome.txt |
| config/drv_ids.example.json | config/drv_ids.json |
| config/discord_qualification_roles.example.json | config/discord_qualification_roles.json |

I tre file di ambiente devono restare riservati. Le configurazioni in config devono essere leggibili da drvbot. Conservare una copia privata separata di tutti i file locali prima di cambiare branch o aggiornare una seconda installazione. Una revisione Git che rimuove un file tracciato può rimuoverlo anche dagli altri checkout.

- Compilare i 10 ruoli XP Discord in ordine crescente e usare lo stesso ordine in DISCORD_XP_ROLE_IDS. I gradi Fluxer sono in community.roles.level_role_ids.
- Allineare fluxer_qualifications con community.war_room.qualification_role_ids. Nella mappa Discord inserire gli stessi nomi con gli ID Discord. initial_medic riguarda il controllo storico della prima importazione DRV.
- Allineare gli ID delle community e dei canali War Room con gli ambienti dei due bot. Il modello non abilita automaticamente monitoraggio dei singoli server, pubblicazione news dedicata, roster, training e ruoli Fluxer.
- Gli ID vuoti sono segnaposto. I modelli non sono una configurazione pronta per l'avvio. Non eseguire la migrazione storica dei sei profili su un nuovo database senza adattarla.
- Il messaggio di benvenuto accetta {user_id} e {recruitment_id}. Il feed WordPress di esempio è disabilitato.

## Test senza dati di produzione

Dalla radice del progetto con Python 3.12 e dipendenze installate eseguire:

    venv/bin/python -B tools/test_public.py

Il controllo usa unittest con una copia temporanea dei sorgenti e ID sintetici. Non copia gli ambienti, lo stato o le configurazioni locali. Non avvia i servizi e non verifica le API reali. I test di integrazione PostgreSQL richiedono un database di collaudo separato.
