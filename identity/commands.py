import logging
import re
import psycopg
from fluxer.players import safe_text

def tag(n):
    return f"DRV-{n:06d}"

def number(s):
    if re.fullmatch(r"(?:drv-)?[0-9]{1,18}",s,re.I):
        return int(s.split("-")[-1])

def handle(db,provider,uid,args,admin=False):
    if provider not in ('fluxer','discord') or not re.fullmatch(r'[1-9][0-9]{5,19}',uid):
        return "Account non valido."
    try:
        with db.connection() as c:
            c.execute("SET LOCAL lock_timeout='2s'")
            c.execute("SET LOCAL statement_timeout='5s'")
            c.execute("SET LOCAL search_path=pg_catalog,public")
            response=execute(c,provider,uid,args,admin and provider=='fluxer')
            c.commit()
            return response
    except psycopg.errors.UniqueViolation:
        return "Account già collegato. Nessuna fusione eseguita."
    except psycopg.Error as e:
        logging.warning("Identità DRV: %s",e.sqlstate)
        return "Identità DRV temporaneamente non disponibile. Controlla .drv prima di riprovare."

def execute(c,p,u,args,staff):
    cmd=args[0].casefold() if args else ""
    other="fluxer" if p=="discord" else "discord"
    actor=p+":"+u
    def one(sql,*params):
        return c.execute(sql,params).fetchone()
    def owner(provider,account):
        r=one("SELECT drv_id FROM drv_identities WHERE provider=%s AND account_id=%s",provider,account)
        return r["drv_id"] if r else None
    def audit(n,action,detail):
        c.execute("INSERT INTO drv_identity_audit(drv_id,actor,action,detail) VALUES(%s,%s,%s,%s)",
                  (n,actor,action,psycopg.types.json.Jsonb(detail)))
    def label(r):
        return tag(r['drv_id'])+" · "+safe_text(r['display_name'] or "Nome da assegnare")
    def profile(n):
        r=one("SELECT drv_id,display_name FROM drv_members WHERE drv_id=%s AND merged_into IS NULL",n)
        if not r:
            return "Profilo assente o accorpato."
        chats=[x['provider'] for x in c.execute("SELECT provider FROM drv_identities WHERE drv_id=%s ORDER BY provider",(n,))]
        games=one("""SELECT count(*) AS n,coalesce(sum(xp),0) AS xp FROM drv_legacy_links
                     JOIN players USING(external_id) WHERE drv_id=%s""",n)
        from drv_awards import totals
        game,bonus=totals(c,n)
        return f"🪪 **{label(r)}**\nAccount: {', '.join(chats) or '—'}\nIdentità storiche: {games['n']} · XP storici: {game}\nXP amministrativi: {bonus:+d} · Totale: {game+bonus}"
    def page(tokens):
        return int(tokens[0]) if len(tokens)==1 and re.fullmatch('[1-9][0-9]{0,4}',tokens[0]) else 1

    def listing(sql,params,index):
        rows=c.execute(sql+" ORDER BY p.id LIMIT 9 OFFSET %s",(*params,(index-1)*8)).fetchall()
        if not rows:
            return "Nessuna identità in questa pagina."
        lines=[f"Pagina {index}"+(" · segue" if len(rows)>8 else "")]
        for row in rows[:8]:
            name=safe_text(row['display_name'])[:56]
            lines.append(f"#{row['id']} · {row['game']} · {name} · {row['xp']} XP")
        return "\n".join(lines)

    if cmd=='scollega':
        if p!='fluxer' or not staff:
            return 'Riservato agli amministratori Fluxer.'
        if (len(args) not in (4,6) or not number(args[1]) or args[2].lower() not in ('arma3','reforger')
                or not re.fullmatch(r'#[1-9][0-9]{0,17}',args[3])):
            return 'Uso: .drv scollega DRV-ID arma3|reforger #ID'
        n,game,pid=number(args[1]),args[2].lower(),int(args[3][1:])
        c.execute('SELECT pg_advisory_xact_lock(42601177)')
        c.execute('LOCK TABLE fluxer_player_links IN SHARE MODE')
        item=one("""SELECT l.external_id,l.linked_at,g.display_name,g.xp FROM drv_legacy_links l
            JOIN players g USING(external_id) JOIN drv_members m USING(drv_id)
            WHERE m.merged_into IS NULL AND l.drv_id=%s AND g.id=%s AND split_part(l.external_id,':',1)=%s
            FOR UPDATE OF l""",n,pid,game)
        if not item:
            return 'Associazione non trovata.'
        key=item['external_id']
        if one('SELECT 1 FROM fluxer_player_links WHERE external_id=%s',key):
            return 'Collegamento principale protetto dal vecchio roster.'
        if not one("""SELECT 1 FROM drv_identity_audit WHERE drv_id=%s AND action='link_alias'
                      AND detail->>'external_id'=%s AND created_at>= %s""",n,key,item['linked_at']):
            return 'Nessuna aggiunta alias verificabile. Operazione bloccata.'
        if one('SELECT 1 FROM game_sessions WHERE external_id=%s AND ended_at IS NULL',key):
            return 'Sessione ancora aperta. Riprova dopo la disconnessione.'
        if one("""SELECT 1 FROM xp_transactions WHERE external_id=%s AND amount>0 AND
                (created_at AT TIME ZONE 'Europe/Rome')::date=(now() AT TIME ZONE 'Europe/Rome')::date""",key):
            return 'Alias con XP positivi oggi. Attendi il prossimo giorno italiano per preservare il limite.'
        if len(args)==4:
            rid=one("""INSERT INTO drv_identity_audit(drv_id,actor,action,detail)
                VALUES (%s,%s,'preview_unlink',jsonb_build_object('external_id',%s::text,'xp',%s::bigint)) RETURNING id""",
                n,actor,key,item['xp'])['id']
            return (f"{tag(n)} · {safe_text(item['display_name'])} · {item['xp']} XP usciranno dal profilo e resteranno sul giocatore. "
                    f"Il residuo DRV rimane invariato. Entro 5 minuti: `.drv scollega {n} {game} #{pid} conferma {rid}`")
        if args[4].lower()!='conferma' or not args[5].isdigit() or len(args[5])>18 or not one("""
             SELECT 1 FROM drv_identity_audit WHERE id=%s AND actor=%s AND drv_id=%s
             AND action='preview_unlink' AND detail->>'external_id'=%s AND detail->>'xp'=%s
             AND created_at>=%s AND created_at>clock_timestamp()-interval '5 minutes'""",
             int(args[5]),actor,n,key,str(item['xp']),item['linked_at']):
            return 'Anteprima non valida, variata o scaduta.'
        c.execute('DELETE FROM drv_legacy_links WHERE drv_id=%s AND external_id=%s',(n,key))
        audit(n,'unlink_alias',dict(external_id=key,player_id=pid,xp=item['xp']))
        return f"Alias scollegato da {tag(n)}. XP conservati sulla scheda di gioco."
    if cmd=='associa' and len(args)>=3 and args[2].casefold() in ('arma3','reforger'):
        if p!='fluxer' or not staff:
            return "Riservato agli amministratori del server Fluxer."
        n,game=number(args[1]),args[2].casefold()
        if not n or len(args)<4:
            return "Uso: .drv associa DRV-ID gioco nickname oppure #ID"
        by_id=bool(re.fullmatch(r'#[1-9][0-9]{0,17}',args[3]))
        confirm=by_id and len(args)==5 and args[4].casefold()=='conferma'
        if by_id and not confirm and len(args)!=4:
            return "Uso: .drv associa DRV-ID gioco #ID [conferma]"
        c.execute("SELECT pg_advisory_xact_lock(42601177)")
        if confirm:
            c.execute("LOCK TABLE fluxer_player_links IN SHARE MODE")
        member=one("SELECT drv_id,display_name FROM drv_members WHERE drv_id=%s AND merged_into IS NULL FOR UPDATE",n)
        if not member:
            return "Profilo assente o accorpato."
        query="SELECT id,external_id,display_name,xp FROM players WHERE split_part(external_id,':',1)=%s AND "
        if by_id:
            found=c.execute(query+"id=%s FOR SHARE",(game,int(args[3][1:]))).fetchall()
        else:
            found=c.execute(query+"lower(display_name)=lower(%s) LIMIT 2",(game," ".join(args[3:]))).fetchall()
        if len(found)!=1:
            return f"Nome assente o ambiguo. Controlla .drv orfani {game} e usa #ID."
        item=found[0]
        key=item['external_id']
        old=one("SELECT drv_id FROM drv_legacy_links WHERE external_id=%s",key)
        if old:
            return "Identità già associata a "+tag(old['drv_id'])+". Nessuna modifica."
        legacy=one("SELECT fluxer_user_id FROM fluxer_player_links WHERE external_id=%s",key)
        if legacy and owner('fluxer',legacy['fluxer_user_id'])!=n:
            return "Conflitto con il roster Fluxer. Nessuna modifica."
        total=one("SELECT coalesce(sum(xp),0) AS xp FROM drv_legacy_links JOIN players USING(external_id) WHERE drv_id=%s",n)['xp']
        description=f"{game} · #{item['id']} · {safe_text(item['display_name'])} · {item['xp']} XP"
        if not confirm:
            return (f"Anteprima · {label(member)}\n{description}\nXP storici: {total} → {total+item['xp']}\n"
                    f"Verifica il titolare prima di inviare:\n`.drv associa {tag(n)} {game} #{item['id']} conferma`")
        c.execute("INSERT INTO drv_legacy_links(external_id,drv_id) VALUES(%s,%s)",(key,n))
        audit(n,'link_alias',dict(external_id=key,player_id=item['id'],xp=item['xp']))
        return f"✅ {tag(n)} · {description}\nXP storici: {total+item['xp']}"
    if cmd=='associa':
        if p!='fluxer' or not staff:
            return "Riservato agli amministratori del server Fluxer."
        if (len(args) not in (4,5) or not number(args[1]) or
            args[2].lower() not in ('discord','fluxer') or
            not re.fullmatch('[1-9][0-9]{5,19}',args[3])):
            return "Uso: .drv associa DRV-ID discord|fluxer ID_UTENTE [conferma]"
        n,provider,target=number(args[1]),args[2].lower(),args[3]
        c.execute("SELECT pg_advisory_xact_lock(42601177)")
        member=one("SELECT drv_id,display_name FROM drv_members WHERE drv_id=%s AND merged_into IS NULL FOR UPDATE",n)
        if not member:
            return "Profilo assente o accorpato."
        current=owner(provider,target)
        if current:
            return "Account già associato a "+tag(current)+". Nessuna modifica."
        if one("SELECT 1 FROM drv_identities WHERE drv_id=%s AND provider=%s",n,provider):
            return "Profilo già collegato a questa piattaforma. Nessuna sostituzione."
        if one("""SELECT 1 FROM drv_identity_requests WHERE expires_at>clock_timestamp()
              AND (drv_id=%s OR (source_provider<>%s AND target_id=%s))""",n,provider,target):
            return "Richiesta pendente. Attendi la scadenza o chiedi al mittente di annullarla."
        if len(args)!=5 or args[4].casefold()!='conferma':
            return (f"Anteprima · {label(member)} ← {provider} `{target}`\nVerifica il titolare. "
                    f"Per applicare: `.drv associa {tag(n)} {provider} {target} conferma`")
        c.execute("""INSERT INTO drv_identities(provider,account_id,drv_id,origin)
                     VALUES(%s,%s,%s,'fluxer_admin')""",(provider,target,n))
        audit(n,'admin_link_chat',dict(provider=provider,account_id=target))
        return f"✅ Account {provider} collegato a {tag(n)} dallo staff."
    if cmd in ('collega','conferma','annulla','crea','nome'):
        c.execute("SELECT pg_advisory_xact_lock(42601177)")
        c.execute("DELETE FROM drv_identity_requests WHERE expires_at<=clock_timestamp()")
    me=owner(p,u)
    if cmd=='conferma':
        n=number(args[1]) if len(args)==2 else None
        if not n:
            return "Uso: .drv conferma DRV-000001"
        if me:
            return "Account già associato a "+tag(me)+". Nessuna fusione."
        req=one("""SELECT q.source_id FROM drv_identity_requests q
             JOIN drv_members m USING(drv_id)
             JOIN drv_identities i ON i.drv_id=q.drv_id AND i.account_id=q.source_id AND i.provider=q.source_provider
             WHERE q.drv_id=%s AND q.source_provider=%s AND q.target_id=%s
             AND q.expires_at>clock_timestamp() AND m.merged_into IS NULL FOR UPDATE OF q,i,m""",n,other,u)
        if not req:
            return "Richiesta assente, scaduta o destinata a un altro account."
        c.execute("""INSERT INTO drv_identities(provider,account_id,drv_id,origin,verified_at)
                     VALUES(%s,%s,%s,'dual_chat',now())""",(p,u,n))
        c.execute("DELETE FROM drv_identity_requests WHERE drv_id=%s",(n,))
        audit(n,'link_chat',dict(source=other,source_id=req['source_id'],target=p,target_id=u))
        return "✅ Account collegato a "+tag(n)
    if cmd in ('','id','collega','annulla'):
        if not me:
            return "Account senza profilo. Avvia il collegamento dalla chat già associata o contatta lo staff."
        if cmd=='':
            return profile(me)
        if cmd=='id':
            return tag(me)
        if cmd=='annulla':
            c.execute("DELETE FROM drv_identity_requests WHERE drv_id=%s AND source_provider=%s AND source_id=%s",(me,p,u))
            return "Nessuna richiesta in uscita attiva."
        if len(args)!=3 or args[1].casefold()!=other or not re.fullmatch('[1-9][0-9]{5,19}',args[2]):
            return f"Uso: .drv collega {other} ID_NUMERICO"
        target=args[2]
        if owner(other,target) or one("SELECT 1 FROM drv_identities WHERE drv_id=%s AND provider=%s",me,other):
            return "Associazione già presente o in conflitto. Rivolgiti allo staff."
        c.execute("""INSERT INTO drv_identity_requests VALUES(%s,%s,%s,%s,clock_timestamp()+interval '5 minutes')
            ON CONFLICT(drv_id) DO UPDATE SET source_provider=excluded.source_provider,
            source_id=excluded.source_id,target_id=excluded.target_id,expires_at=excluded.expires_at""",(me,p,u,target))
        return f"Dal tuo account {other} entro 5 minuti scrivi `.drv conferma {tag(me)}`. Per revocare: `.drv annulla`."
    if not staff:
        return f"Comandi: .drv · .drv id · .drv collega {other} ID · .drv conferma DRV-ID · .drv annulla"
    n=number(args[1]) if len(args)>1 else None
    if cmd=='mostra' and n:
        extra=listing("SELECT p.id,p.display_name,p.xp,split_part(p.external_id,':',1) AS game FROM players p JOIN drv_legacy_links l USING(external_id) WHERE l.drv_id=%s",(n,),page(args[2:]))
        return profile(n)+"\n"+extra
    if cmd=='nome' and n and len(args)>2:
        name=" ".join(args[2:])
        if len(name)>48 or '@' in name:
            return "Nome massimo 48 caratteri, senza @."
        if not one("UPDATE drv_members SET display_name=%s WHERE drv_id=%s AND merged_into IS NULL RETURNING drv_id",name,n):
            return "Profilo non trovato."
        audit(n,'rename',dict(name=name))
        return label(dict(drv_id=n,display_name=name))
    if cmd=='crea' and len(args)>=4 and args[1].lower() in ('fluxer','discord') and re.fullmatch('[1-9][0-9]{5,19}',args[2]):
        provider,target,name=args[1].lower(),args[2]," ".join(args[3:])
        if len(name)>48 or '@' in name or owner(provider,target):
            return "Nome non valido o account già associato."
        if one("SELECT 1 FROM drv_identity_requests WHERE source_provider<>%s AND target_id=%s",provider,target):
            return "Richiesta di collegamento pendente."
        new=one("INSERT INTO drv_members(display_name) VALUES(%s) RETURNING drv_id",name)['drv_id']
        c.execute("INSERT INTO drv_identities(provider,account_id,drv_id,origin) VALUES(%s,%s,%s,'staff')",(provider,target,new))
        audit(new,'create',dict(provider=provider,account=target))
        return "Creato "+tag(new)
    if cmd in ('lista','cerca'):
        term=" ".join(args[1:]) if cmd=='cerca' else ''
        offset=10*(max(1,n or 1)-1) if cmd=='lista' and (n or 1)<100000 else 0
        data=c.execute("""SELECT drv_id,display_name FROM drv_members WHERE merged_into IS NULL
          AND strpos(lower(coalesce(display_name,'')),lower(%s))>0 ORDER BY drv_id LIMIT 10 OFFSET %s""",(term,offset))
        return "\n".join(label(r) for r in data) or "Nessun risultato."
    if cmd=='orfani' and len(args)>1:
        game=args[1].casefold()
        if game not in ('arma3','reforger'):
            return "Uso: .drv orfani arma3|reforger [pagina]"
        return listing("SELECT p.id,p.display_name,p.xp,split_part(p.external_id,':',1) AS game FROM players p LEFT JOIN drv_legacy_links l USING(external_id) WHERE l.drv_id IS NULL AND split_part(p.external_id,':',1)=%s",(game,),page(args[2:]))
    if cmd=='orfani':
        return "\n".join(f"{r['game']} · {r['n']} identità · {r['xp']} XP" for r in c.execute("""
           SELECT split_part(external_id,':',1) AS game,count(*) AS n,sum(xp) AS xp FROM players
           LEFT JOIN drv_legacy_links USING(external_id) WHERE drv_id IS NULL GROUP BY 1""")) or "Nessun orfano."
    if cmd=='storico' and n:
        return "\n".join(f"{r['created_at']:%Y-%m-%d %H:%M} · {r['action']} {safe_text(r['alias_name'])[:40]}" for r in c.execute(
            "SELECT created_at,action,detail->>'external_id' AS alias_name FROM drv_identity_audit WHERE drv_id=%s ORDER BY id DESC LIMIT 10",(n,))) or "Nessun evento."
    return "Staff: lista [pagina] · cerca nome · mostra ID · nome ID nome · crea discord ID nome · orfani · storico ID"

def fluxer_command(bot,message,args):
    author=message.get("author") or {}
    if author.get("bot") or message.get("webhook_id") or not message.get("guild_id"):
        return None
    uid=str(author.get("id") or "")
    if args and args[0].casefold() in ("award","awardlog"):
        from drv_awards import command
        return command(bot,message,args)
    if args and args[0].casefold() in ("associa","scollega"):
        try:
            from fluxer.community import ADMIN
            community=bot.community
            actor,_=community.context(message)
            if actor!=uid or not uid:
                return None
            path=f"/guilds/{community.guild}"
            info=community.api("GET",path)
            allowed=str(info.get("owner_id") or "")==uid
            if not allowed:
                member=community.member(uid)
                roles=community.api("GET",path+"/roles")
                allowed=bool(community.permissions(roles,member) & ADMIN)
            if not allowed:
                return "Riservato agli amministratori del server Fluxer."
        except Exception as exc:
            logging.warning("Verifica amministratore Fluxer: %s",type(exc).__name__)
            return "Permessi Fluxer non verificabili. Nessuna modifica."
        return handle(bot.db,"fluxer",uid,args,True)
    return handle(bot.db,"fluxer",uid,args,bot.is_admin(uid))
