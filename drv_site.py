"""ID locali DRV. Nessuna chiamata di rete, nessun accesso al database."""
import json
import re
from pathlib import Path


def validate(data):
    scalar = ('fluxer_guild', 'discord_guild', 'fluxer_war', 'discord_war', 'initial_medic')
    if not isinstance(data, dict) or set(data) != {*scalar, 'discord_xp', 'fluxer_qualifications'}:
        raise ValueError('Chiavi errate in config/drv_ids.json')
    xp, skills = data['discord_xp'], data['fluxer_qualifications']
    if not isinstance(xp, list) or len(xp) != 10:
        raise ValueError('Servono 10 gradi Discord in ordine crescente')
    if not isinstance(skills, dict) or len(skills) != 10 or 'Medico' not in skills:
        raise ValueError('Catalogo qualifiche Fluxer incompleto')
    for values in ([data['fluxer_guild'],data['fluxer_war'],data['initial_medic'],*skills.values()],
                   [data['discord_guild'],data['discord_war'],*xp]):
        if any(not isinstance(x,str) or not re.fullmatch('[1-9][0-9]{5,19}',x) for x in values):
            raise ValueError('ID non valido in config/drv_ids.json')
        if len(set(values)) != len(values):
            raise ValueError('ID duplicati nella stessa piattaforma')
    return data


def load():
    path = Path(__file__).resolve().parent/'config'/'drv_ids.json'
    if not path.is_file():
        raise FileNotFoundError(f'Configurare {path} dal modello drv_ids.example.json')
    return validate(json.loads(path.read_text(encoding='utf-8')))


SITE = load()
