# Servizi DRV per Ubuntu

Questi modelli presuppongono /opt/drv-bot, Python 3.12 nel venv condiviso, utente e gruppo drvbot e una directory state scrivibile da drvbot. Copiarli nel repository lascia inalterate le unità in /etc/systemd/system.

- Il monitor carica .env una sola volta. Il drop-in environment.conf osservato ripete la stessa direttiva.
- Prima di installare drv-news.service verificare il nome della variabile Environment locale e riportare in .env il valore effettivo se necessario. La riga oscurata è stata omessa. NEWS_CONFIG ha come default /opt/drv-bot/config/news.yml.
- Discord usa solo drv-discord.env e /etc/drv-identity.env. Conservare separatamente i file reali. I modelli sono vuoti e le iscrizioni War Room sono disabilitate per impostazione iniziale.
- Per una nuova installazione verificare gli ID specifici DRV in drv_roles.py, drv_cards.py, drv_qual_04.py, drv_war.py, war_shared.py e config/discord_qualification_roles.json. Servono anche database inizializzato, configurazioni e credenziali locali.
- Sul server verificare con systemd-analyze verify systemd/*.service. Evitare di installare automaticamente sopra le unità attive.
