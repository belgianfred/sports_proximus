#!/usr/bin/env python3
"""Programme sport des chaînes Proximus (numéros de Flandre, de Wallonie et de Bruxelles), en français et en néerlandais.

  - guide      : guide TV Proximus Pickx, toutes les chaînes, environ une semaine
  - calendrier : calendrier Pickx Sports, pour les semaines suivantes (sans heures)
  - playsports : guide TV public de Telenet, pour Play Sports 1 et 2 et pour savoir ce qui est en direct
  - journal    : directs du jour annoncés par la DH / Les Sports+
Écrit programme.js, que index.html affiche. Aucune dépendance : Python 3.9 ou plus récent suffit.
"""
import html as html_lib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

API = "https://api.prod-ntvbe.tvapi-web.pickx.be/AGL/1.5/A/NLD/WEB/PXS/TRAY/"
REGION = 4  # numérotation de la Flandre
AUTRES_REGIONS = {"wallonie": 7, "bruxelles": 1}
OFFRES = "136,145,154,160,193,196,214,217,223,226,232"  # celles que le site public affiche
URL_CALENDRIER = "https://sports.pickx.be/nl/"
URL_CHAINES = ("https://spark-prod-be.gnp.cloud.telenet.tv/eng/web/linear-service/v2/channels"
               "?cityId=28001&language=nl&productClass=Orion-DASH")
URL_GUIDE = "https://staticqbr-prod-be.gnp.cloud.telenet.tv/eng/web/epg-service-lite/be/nl/events/segments/"
# Numéros de Play Sports chez Proximus en Flandre (liste officielle des chaînes).
PLAYSPORTS = {(f"Play Sports {i}", l): {"n": f"Play Sports {i}", "l": l, "g": "pickx", "nr": nr + i}
              for i in (1, 2) for l, nr in (("NL", 114), ("FR", 364))}
# En Wallonie et à Bruxelles, c'est l'inverse : le français en 115 et 116, le néerlandais en 365 et 366.
PLAYSPORTS_AUTRES = {f"Play Sports {i}|{l}": nr + i for i in (1, 2) for l, nr in (("FR", 114), ("NL", 364))}
FOOTBALL = re.compile(r"premier league|bundesliga|la ?liga|serie a\b|ligue 1|pro league|croky cup|champions league|"
                      r"europa league|conference league|super ?cup|\bfa cup\b|carabao|nations league|\bwsl\b", re.I)
JOURS = 8
SORTIE = Path(__file__).resolve().parent / "programme.js"
PREFIXE = "window.PROGRAMME = "
BRUXELLES = ZoneInfo("Europe/Brussels")
PAUSE = 0.15  # secondes entre deux demandes, pour ménager le site

MOIS = {m: i for i, m in enumerate(
    "januari februari maart april mei juni juli augustus september "
    "oktober november december".split(), 1)}
LANGUES = {"nld": "NL", "dut": "NL", "fra": "FR", "fre": "FR", "eng": "EN", "deu": "DE",
           "ger": "DE", "ita": "IT", "spa": "ES", "por": "PT", "ara": "AR", "tur": "TR"}
# Autres chaînes de sport, rangées avec les chaînes générales dans la page.
AUTRES_SPORT = re.compile(r"eurosport|sport 10|motorvision|automoto|w-sport|horse|extreme sports|"
                          r"inplus|plattelands|myzen", re.I)
RADIO = re.compile(r"\bradio\b|studio brussel|\bklara\b|\bmnm\b|classic 21|musiq|vivacit|la premi[eè]re|"
                   r"\bnostalgie\b|\bjoe\b|\btopradio\b|\bnrj\b|\bfun\b", re.I)

# Le premier motif trouvé gagne : du plus précis au plus général.
SPORTS = [(re.compile(m, re.I), s) for m, s in [
    (r"american ?football|football ?american|\bnfl\b", "American football"),
    (r"veldrij|cyclo-?\s?cross|superprestige|x[²2]o badkamers", "Veldrijden"),
    (r"zaalvoetbal|futsal", "Zaalvoetbal"),
    (r"mountain ?bik|\bvtt\b|\bbmx\b", "Mountainbike"),
    (r"basket|\bnba\b|\bbnxt\b", "Basketbal"),
    (r"beach ?voll|volley", "Volleybal"),
    (r"handbal", "Handbal"),
    (r"ice ?hockey|ijshockey|\bnhl\b", "IJshockey"),
    (r"hockey", "Hockey"),
    (r"padel", "Padel"),
    (r"table ?tennis|tafeltennis", "Tafeltennis"),
    (r"tennis", "Tennis"),
    (r"darts", "Darts"),
    (r"snooker|billiard|biljart|\bpool\b", "Snooker"),
    (r"formul[ea] ?[1e]|\bf1\b|motor|\bmoto|\brally|\bdtm\b|nascar|\bcar racing|autosport|racing cars|karting", "Autosport"),
    (r"biathlon|\bski|skiing|skiën|langlauf|snowboard|schansspring|bobsle|\bluge|skeleton|schaats|skating|curling|winter ?sport|wintersports", "Wintersport"),
    (r"golf", "Golf"),
    (r"rugby", "Rugby"),
    (r"box(ing|en|e)\b|boks|\bmma\b|\bufc\b|kickbox|wrestl|worstel|judo|karate|martial|\bglory\b", "Vechtsport"),
    (r"horse|equestr|paarden|jumping|ruitersport|hippi", "Paardensport"),
    (r"athleti[ck]s|atletiek|marathon|running|trail run|golden trail|walking", "Atletiek"),
    (r"swim|zwem|water ?sport|sailing|zeil|surf|rowing|roeien|diving", "Watersport"),
    (r"baseball|\bmlb\b|honkbal", "Honkbal"),
    (r"cricket", "Cricket"),
    (r"triathlon", "Triatlon"),
    (r"gymnast|turnen", "Turnen"),
    (r"cycling|wielren|cyclisme|\bronde van\b|\btour de\b", "Wielrennen"),
    (r"soccer|football|voetbal", "Voetbal"),
]]


# ----------------------------------------------------------------- Outils
def telecharger(url):
    for essai in range(3):
        try:
            requete = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (programme sport pour agences)",
                "Accept-Language": "nl-BE,nl;q=0.9",
                "Origin": "https://tv.pickx.be", "Referer": "https://tv.pickx.be/"})
            with urllib.request.urlopen(requete, timeout=40) as reponse:
                return reponse.read().decode("utf-8", "replace")
        except OSError:
            if essai == 2:
                raise
            time.sleep(2 + 3 * essai)


def api(chemin, **parametres):
    time.sleep(PAUSE)
    donnees = json.loads(telecharger(API + chemin + "?" + urllib.parse.urlencode(parametres)))
    if donnees.get("resultCode") != "OK":
        raise ValueError(f"{chemin} : {donnees.get('message') or donnees.get('resultCode')}")
    return donnees["resultObj"]


def propre(texte):
    texte = html_lib.unescape(texte or "").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", texte).strip()


def trouver_sport(*textes):
    for texte in textes:
        for motif, sport in SPORTS:
            if texte and motif.search(texte):
                return sport
    return None


# ------------------------------------------- Tri : match ou événement, ou émission
SPORTS_EQUIPES = {"Voetbal", "Basketbal", "American football", "IJshockey", "Handbal", "Rugby", "Hockey", "Zaalvoetbal", "Volleybal"}
AFFICHE = re.compile(r"\S\s+[-–]\s+\S")      # « Équipe A - Équipe B »
SANS_PROGRAMME = re.compile(r"^(play sports( open| dagpas)?|geen uitzending|einde uitzending|fin des programmes|wordt aangekondigd|programma.s .*|programme [àa] (venir|communiquer)|"
                            r"[àa] bient[ôo]t sur.*|teleshopping|t[ée]l[ée]-?achat|nieuws|news|the minute)$|bient[ôo]t sur voo", re.I)
# Émissions où l'on discute, magazines et documentaires. Pour en retirer une autre, ajouter son nom ici.
PLATEAU = re.compile(
    r"\binside\b|gameday|nfl extra|ongefilterd|(sans|non) filtre|road ?trip|making of|\bshow\b|ballroom|chalet club|"
    r"\bmagazine\b|\bpodcast\b|\bpreview\b|voorbeschouwing|nabeschouwing|persconferentie|conf[ée]rence de presse|\bfiles\b|\bstories\b|"
    r"motorstories|gearing up|the contenders|jockey fit|faultless|wereld van luiten|world of luiten|anatomy of|serving sunshine|"
    r"match that changed|\btg sport\b|t[ée]l[ée]foot|stade 2|100 ?% sport|sport ?week-?end|final score|match of the day|"
    r"r[ée]tro sport|david goffin|fish my city|alors on bouge|iedereen beweegt|nederland in beweging|elfstedentocht 1997|"
    r"yoga|fitness|sport [àa] la maison|aerobic|pilates|documentaire|documentary|inside line|fastzone|megan.s (the )?ride|meg and simon|dream big|mustangs. corral|racehorse week|equus worldwide|fox-pitt|being sven|fighting for freedom|secrets of|extreme iceland|martial arts$|teledeporte|expressports|sportclub|midmid|domenica sportiva|hall of fame|empire of winds|a simple path|beyond the boundary|mtb heroes|modern day gladiators|roads end|running the world|story of masters|ultimate goal|sportjournaal|image du jour|luxus and|fascination mercedes|mobility of tomorrow|el presidente|allez l.union|^being |laatste duel|post-season|backstage pass|eleven retro|(œ|oe)il des pros|film officiel|official film|andere tijden|studio sport$", re.I)
RESUMES = re.compile(r"samenvatting|jaaroverzicht|highlights?\b|hoogtepunten|\bbest (of|moments|plays|dunks)\b|top plays|wrapped|^matchdag$|weekly|\breview\b|\bh/l\b|"
                     r"(meilleurs|grands|beaux) moments|temps forts|\br[ée]sum[ée]s?\b|r[ée]trospective", re.I)
GENRES_PLATEAU = re.compile(r"magazine|documentary|\btalk|news|fitness", re.I)


def raison_retrait(titre, detail, sport, minutes, direct, bouquet, genres="", equipes=False, evenement=False):
    """Pourquoi l'émission n'est pas affichée, ou None si c'est un match ou un événement. En cas de doute : None.
    « ? » à la fin : à retirer seulement si aucune source ne l'annonce en direct."""
    court = detail if len(detail) < 70 and not direct else ""
    match = equipes or bool(AFFICHE.search(titre) and sport in SPORTS_EQUIPES)
    if SANS_PROGRAMME.search(titre):
        return "pas de programme"
    if RESUMES.search(titre):
        return "résumé"
    if RESUMES.search(court):
        return "résumé ?"
    if PLATEAU.search(titre) or (not match and PLATEAU.search(court)):
        return "émission"
    if match:
        return "résumé" if minutes < 35 and not direct and sport in SPORTS_EQUIPES else None
    if direct:
        return "remplissage" if bouquet and minutes < (40 if evenement else 60) else None
    if GENRES_PLATEAU.search(genres):
        return "émission ?"
    return "remplissage" if bouquet and minutes < 40 else None


# ------------------------------------------------ Étiquettes : LIVE, rediffusion
ECART = 15 * 60000      # différence d'heure acceptée entre deux guides


def cle_chaine(nom):
    n = re.sub(r"^rtbf\s|\s(tv|belgique)$", "", nom.lower())
    n = re.sub(r"[^a-z0-9+]", "", n)
    return {"eurosport": "eurosport1", "bbcone": "bbc1", "bbctwo": "bbc2", "voosportworld1": "voosport1", "voosportworld2": "voosport2"}.get(n, n)


def index_directs(emissions):
    """[(chaîne, langue, début, fin, sport, direct)] -> {chaîne: {langue: [...]}}, seulement si le guide y signale des directs."""
    index = {}
    for nom, langue, s, e, sport, direct in emissions:
        index.setdefault(cle_chaine(nom), {}).setdefault(langue, []).append((s, e, sport, direct))
    return {c: lots for c, lots in index.items() if any(lot[i][3] for lot in lots.values() for i in range(len(lot)))}


def voisins(index, z, x):
    """Ce que l'autre guide dit de la même chaîne à la même heure : liste de vrai (direct) ou faux."""
    lots = index.get(cle_chaine(z["n"]), {})
    exact = z["l"] in lots      # sinon, autre version (FR ou NL) : il faut au moins que ce soit le même sport
    trouves = []
    for s, e, sport, direct in lots[z["l"]] if exact else [v for lot in lots.values() for v in lot]:
        commun = min(e, x["e"]) - max(s, x["s"])
        # La même émission : début proche et au moins la moitié de la plus courte en commun.
        if abs(s - x["s"]) <= ECART and commun >= 0.5 * min(e - s, x["e"] - x["s"]) and (exact or sport == x["sport"]):
            trouves.append(direct)
    return trouves


def noter_retrait(retires, x, raison, chaine):
    """Compte l'émission retirée. Vrai si elle est retirée tout de suite, faux s'il faut d'abord vérifier le direct."""
    cle = f"{raison.rstrip(' ?')} | {chaine['n']} | {x['t']}"
    if raison.endswith("?"):
        x["retrait"] = cle
        return False
    retires[cle] += 1
    return True


def ecarter(lignes, retires):
    """Après la vérification du direct : retire les magazines et résumés que personne n'annonce en direct."""
    gardees = []
    for x in lignes:
        cle = x.pop("retrait", None)
        if cle and not x["live"]:
            retires[cle] += len(x["z"])
        else:
            gardees.append(x)
    return gardees


# Longues émissions qui enchaînent plusieurs sports : le guide ne peut pas dire si tout est en direct.
LONGUES = re.compile(r"sportschau|sportstudio|studio sport live", re.I)


def longue_emission(x):
    """Sur une chaîne générale : jamais « rediffusion », mais « direct non confirmé » si rien ne confirme le direct."""
    return x["z"][0]["g"] == "algemeen" and (x["e"] - x["s"] >= 3 * 3600000 or bool(LONGUES.search(x["t"])))


def etiqueter(lignes, sur, telenet, journal):
    """live = direct confirmé ; redif = rediffusion ; aucun des deux = on ne sait pas.
    sur(chaîne) : vrai si le guide lu signale lui-même les directs de cette chaîne."""
    passes = {}
    for x in sorted((x for x in lignes if x["s"]), key=lambda x: x["s"]):
        noms = {cle_chaine(z["n"]) for z in x["z"]}
        ailleurs = [d for z in x["z"] for d in voisins(telenet, z, x)]
        sport = x["sport"]
        if any(ailleurs) or any(n in noms and x["s"] - 10 * 60000 <= s <= min(x["e"] - 10 * 60000, x["s"] + 45 * 60000)
                               and sp == sport for n, s, sp in journal):
            x["live"] = True
        affiche = x["t"].lower() if AFFICHE.search(x["t"]) and sport in SPORTS_EQUIPES else None
        deja = affiche in passes and x["s"] - passes[affiche] < 3 * 86400000
        if not x["live"] and not longue_emission(x) and (any(sur(z) for z in x["z"]) or ailleurs or deja):
            x["redif"] = True
        if affiche:
            passes[affiche] = x["s"]
    return lignes


# ------------------------------------ Directs du jour annoncés par la DH / Les Sports+
URL_DH = "https://www.dhnet.be/sports/omnisports/"
CHAINES_DH = {"eén": ["vrt1"], "een": ["vrt1"], "canvas": ["vrtcanvas"], "sporza": ["vrt1", "vrtcanvas"], "eurosport": ["eurosport1", "eurosport2"],
              "bbc 1": ["bbc1"], "bbc 2": ["bbc2"], "holland 1": ["npo1"], "holland 2": ["npo2"], "holland 3": ["npo3"],
              "rtl-tvi": ["rtltvi"], "dazn": []}
SPORTS_DH = [("cyclo-cross", "Veldrijden"), ("euroligue|nba|basket", "Basketbal"), ("foot us", "American football"), ("fl[ée]chettes", "Darts"),
             ("saut [àa] ski|biathlon|ski |combin[ée]|luge|bobsleigh|patinage|skeleton|snowboard|short-?track", "Wintersport"),
             ("[ée]quitation|jumping", "Paardensport"), ("sports de combat|ufc|boxe", "Vechtsport"), ("moto|formule|automobil", "Autosport"),
             ("hockey sur gazon", "Hockey"), ("voile|natation|aviron", "Watersport")]


def lire_journal(aujourdhui):
    """Articles d'hier et d'aujourd'hui (« les directs sport de ce... ») -> [(chaîne, début, sport)]."""
    accueil, directs = telecharger(URL_DH), []
    for jour in (aujourdhui - timedelta(days=1), aujourdhui):
        m = re.search(r"/sports/omnisports/%s/[a-z0-9-]*directs-sport[A-Za-z0-9-]*/?" % jour.strftime("%Y/%m/%d"), accueil)
        if m:
            directs += lire_article(telecharger("https://www.dhnet.be" + m.group(0)), jour)
    if not directs:
        raise ValueError("liste du jour pas encore publiée")
    print(f"DH : {len(directs)} directs annoncés")
    return directs


def lire_article(page, jour):
    directs, rubrique = [], ""
    for bloc in re.findall(r"<(h[2-5]|li|p)\b[^>]*>(.*?)</\1>", page, re.S | re.I):
        texte = propre(re.sub(r"<[^>]+>", " ", bloc[1]))
        m = re.match(r"(\d{1,2})\s?h\s?(\d{2})?\s*:?\s+(.+)$", texte)
        if not m:
            rubrique = texte if len(texte) < 40 else rubrique
            continue
        h = int(m.group(1))
        if h > 23:
            continue
        j = jour + timedelta(days=1) if h < 6 else jour     # « 02h00 » = la nuit suivante
        debut = int(datetime(j.year, j.month, j.day, h, int(m.group(2) or 0), tzinfo=BRUXELLES).timestamp() * 1000)
        quoi = rubrique + " " + m.group(3)
        sport = next((s for motif, s in SPORTS_DH if re.search(motif, quoi, re.I)), None) or trouver_sport(rubrique, m.group(3))
        for nom in re.split(r",", re.sub(r"\([^)]*\)", "", m.group(3))):
            nom = propre(nom).lower()
            # Le premier nom est collé au titre : on garde la chaîne qui termine le texte.
            connu = next((c for c in sorted(CHAINES_DH, key=len, reverse=True) if nom == c or nom.endswith(" " + c)), None)
            autre = re.search(r"(voosport world \d|play sports \d|pickx\+ sports \d+|vtm(?: \d)?|rtl club|rtl plug|la une|tipik|la trois|tf1|"
                              r"france \d|ard|zdf|ketnet|ab3|be 1|npo \d|play \w+)$", nom)
            for c in CHAINES_DH[connu] if connu else [cle_chaine(autre.group(1))] if autre else []:
                directs.append((c, debut, sport))
    return directs


# ---------------------------------------------------------------- Chaînes
def groupe(nom):
    if re.match(r"(Play Sports|Pickx|DAZN|Proximus Showcase)", nom, re.I):
        return "pickx"      # le direct y est indiqué
    return "sport" if AUTRES_SPORT.search(nom) else "algemeen"


def lire_chaines(region=REGION):
    chaines, debut, total = {}, 0, 1
    while debut < total:
        lot = api("LIVECHANNELS", filter_regionId=region, filter_technicalPackages=OFFRES,
                  filter_isAdult="false", **{"from": debut, "to": debut + 49, "sortOrder": "asc"})
        total = lot.get("total", 0)
        if not lot.get("containers"):
            break
        debut += len(lot["containers"])
        for c in lot["containers"]:
            m = c["metadata"]
            nom = propre(m["channelName"])
            numeros = [r["regionalChannelNumber"] for r in c.get("regions", [])
                       if r.get("regionId") == region and r.get("regionalChannelNumber")]
            if m.get("isAdult") or RADIO.search(nom) or not numeros or min(numeros) >= 800:  # 800+ = radios
                continue
            fiche = chaines.setdefault(m["channelId"], {
                "n": re.sub(r"\s+[NF]$", "", nom),
                "l": LANGUES.get((m.get("channelLanguage") or "").lower(), "--"),
                "g": groupe(nom), "numeros": set()})
            fiche["numeros"].update(numeros)
    if len(chaines) < 20:
        raise ValueError(f"seulement {len(chaines)} chaînes trouvées")
    for f in chaines.values():
        # Certaines chaînes sport ont deux numéros (14 et 101, 264 et 351) : on garde celui
        # du bloc sport, toujours le plus grand.
        numeros = f.pop("numeros")
        f["nr"] = max(numeros) if f["g"] == "pickx" else min(numeros)
    # La même chaîne existe parfois en plusieurs exemplaires : on n'en montre qu'un.
    uniques = {}
    for canal, f in sorted(chaines.items(), key=lambda c: -c[1]["nr"] if c[1]["g"] == "pickx" else c[1]["nr"]):
        uniques.setdefault((f["n"], f["l"]), canal)
    return {canal: chaines[canal] for canal in uniques.values()}


def lire_regions(flandre):
    """Numéros des autres régions : {"wallonie": {"RTBF La Une|FR": 1, ...}, "bruxelles": {...}}."""
    connues, resultat = {f"{c['n']}|{c['l']}" for c in flandre.values()}, {}
    for nom, region in AUTRES_REGIONS.items():
        try:
            numeros = {f"{c['n']}|{c['l']}": c["nr"] for c in lire_chaines(region).values()}
        except Exception as e:  # les numéros de la lecture précédente restent alors en place
            print(f"Note : numéros de {nom} non lus, {e}")
            continue
        print(f"{nom} : {len(numeros)} chaînes, absentes de Flandre : {', '.join(sorted(set(numeros) - connues)) or 'aucune'}")
        resultat[nom] = {**{c: nr for c, nr in numeros.items() if c in connues}, **PLAYSPORTS_AUTRES}
    return resultat


# ------------------------------------------------------------------ Guide
def lire_lot(ids, debut, fin):
    """Programmes de plusieurs chaînes ; coupe la demande si la réponse est incomplète."""
    r = api("EPG", filter_startTime=debut, filter_endTime=fin,
            filter_channelIds=",".join(map(str, ids)), metasubset="epg_small")
    programmes = [(p.get("channel", {}).get("channelId") or c["metadata"]["channelId"], p["metadata"])
                  for c in r.get("containers", []) for p in c.get("containers", [])]
    if r.get("total", 0) > len(programmes):
        if len(ids) > 1:
            m = len(ids) // 2
            return lire_lot(ids[:m], debut, fin) + lire_lot(ids[m:], debut, fin)
        if fin - debut > 2 * 3600 * 1000:
            m = (debut + fin) // 2
            return lire_lot(ids, debut, m) + lire_lot(ids, m, fin)
    return programmes


def garder(m, chaine, retires):
    """Transforme un programme du guide en ligne de la page, ou None."""
    brut = propre(m.get("title"))
    genres = " ".join(m.get("genres") or [])
    direct = bool(re.match(r"(LIVE|EN DIRECT|DIRECT)\s*:", brut, re.I))
    if "Filler" in genres or not (direct or m.get("subcategory") == "Sports"):
        return None
    titre = re.sub(r"^(LIVE|EN DIRECT|DIRECT)\s*:\s*", "", brut, flags=re.I)
    mots = (m.get("extendedMetadata") or {}).get("keywords", "")
    detail = propre(m.get("episodeTitle")) or propre(m.get("longDescription"))
    detail = re.sub(r"^(LIVE|EN DIRECT|DIRECT)\s*:\s*", "", detail, flags=re.I)
    if trouver_sport(titre) == "Veldrijden":
        sport = "Veldrijden"    # Proximus le range parfois dans « Cycling »
    else:
        sport = trouver_sport(genres, titre, mots, detail) or "Andere sport"
    bouquet = chaine["g"] == "pickx"
    if bouquet and sport in SPORTS_EQUIPES and not AFFICHE.search(titre) and len(detail) < 70 and AFFICHE.search(detail):
        titre, detail = detail, titre       # l'affiche en grand, la compétition en dessous
    raison = raison_retrait(titre, detail, sport, (m["airingEndTime"] - m["airingStartTime"]) / 60000, direct, bouquet, genres)
    if len(detail) > 110:
        detail = detail[:107].rsplit(" ", 1)[0] + "…"
    if detail.strip(".").lower() in ("", titre.lower(), "sports"):
        detail = ""
    d = datetime.fromtimestamp(m["airingStartTime"] / 1000, BRUXELLES)
    f = datetime.fromtimestamp(m["airingEndTime"] / 1000, BRUXELLES)
    x = {"d": d.date().isoformat(), "h": d.strftime("%H:%M"), "f": f.strftime("%H:%M"),
         "s": m["airingStartTime"], "e": m["airingEndTime"], "sport": sport,
         "t": titre, "st": detail, "live": direct, "z": [chaine]}
    return None if raison and noter_retrait(retires, x, raison, chaine) else x


def jumeler(lignes):
    """La même émission sur la version FR et la version NL d'une chaîne = une seule ligne, deux numéros.
    Les titres peuvent être différents : on compare la chaîne, l'heure et le sport."""
    lignes.sort(key=lambda x: x["s"])
    resultat = []
    for x in lignes:
        z = x["z"][0]
        x["titres"] = {z["l"]: [x["t"], x["st"]]}
        for y in [y for y in resultat[-200:] if x["s"] - y["s"] <= 20 * 60000]:
            a = y["z"][0]
            memes_heures = x["s"] - y["s"] <= 5 * 60000 and abs(x["e"] - y["e"]) <= 10 * 60000
            if (len(y["z"]) == 1 and a["n"] == z["n"] and {a["l"], z["l"]} == {"FR", "NL"} and x["s"] < y["e"]
                    and (x["sport"] == y["sport"] or memes_heures)):
                y["z"].append(z)
                y["titres"].update(x["titres"])
                y["live"] = y["live"] or x["live"]
                if y["sport"] == "Andere sport":
                    y["sport"] = x["sport"]
                y["e"], y["f"] = max((y["e"], y["f"]), (x["e"], x["f"]))
                break
        else:
            resultat.append(x)
    # Direct découpé en deux dans une langue et pas dans l'autre : on ajoute la chaîne qui le diffuse aussi.
    for x in resultat:
        z = x["z"][0]
        if len(x["z"]) > 1 or not x["live"] or z["l"] not in ("FR", "NL"):
            continue
        for y in resultat:
            autre = next((a for a in y["z"] if a["n"] == z["n"] and {a["l"], z["l"]} == {"FR", "NL"}), None)
            commun = min(x["e"], y["e"]) - max(x["s"], y["s"])
            if autre and y["live"] and y["sport"] == x["sport"] and commun >= 0.8 * (x["e"] - x["s"]):
                x["z"].append(autre)
                x["titres"][autre["l"]] = y["titres"].get(autre["l"], [x["t"], x["st"]])
                break
    return resultat


def regrouper(lignes):
    """Même émission au même moment sur plusieurs chaînes = une seule ligne."""
    lignes.sort(key=lambda x: (x["s"], x["z"][0]["nr"]))
    resultat = []
    for x in lignes:
        for y in reversed(resultat):
            if x["s"] - y["s"] > 30 * 60 * 1000:
                continue
            if (y["t"].lower() == x["t"].lower() and y["live"] == x["live"] and y["sport"] == x["sport"]
                    and y.get("redif") == x.get("redif") and (x["live"] or y["st"] == x["st"] or AFFICHE.search(x["t"]))
                    and not [z for z in x["z"] if z in y["z"]]):
                y["z"] += x["z"]
                y["titres"] = {**x["titres"], **y["titres"]}
                y["e"], y["f"] = max((y["e"], y["f"]), (x["e"], x["f"]))
                break
        else:
            resultat.append(x)
    # Émission découpée en morceaux qui se suivent sur la même chaîne = une seule ligne.
    suite = []
    for y in resultat:
        y["z"].sort(key=lambda z: z["nr"])
        x = next((x for x in suite[-60:] if x["e"] == y["s"] and x["t"] == y["t"] and x["st"] == y["st"] and x["z"] == y["z"]
                  and x["sport"] == y["sport"] and not y["live"]), None)
        if x:
            x["e"], x["f"] = y["e"], y["f"]
        else:
            suite.append(y)
    for x in suite:     # titre propre à chaque langue, seulement s'il change
        titres = {l: v for l, v in x.pop("titres").items() if l in ("FR", "NL")}
        if len(titres) == 2 and titres["FR"] != titres["NL"]:
            x["titres"] = titres
    return suite


def lire_guide(aujourdhui):
    chaines = lire_chaines()
    ids, lignes, vus, retires, rates, demandes = list(chaines), [], set(), Counter(), 0, 0
    for j in range(JOURS):
        jour = aujourdhui + timedelta(days=j)
        debut, fin = (int(datetime(x.year, x.month, x.day, tzinfo=BRUXELLES).timestamp() * 1000)
                      for x in (jour, jour + timedelta(days=1)))
        for i in range(0, len(ids), 10):
            demandes += 1
            try:
                lot = lire_lot(ids[i:i + 10], debut, fin - 1)
            except (OSError, ValueError, KeyError) as e:
                rates += 1
                print(f"Note : {jour} lot {i // 10 + 1} non lu ({e})")
                continue
            for canal, m in lot:
                cle = (canal, m.get("airingStartTime"))
                if canal not in chaines or not cle[1] or cle in vus:
                    continue
                vus.add(cle)
                ligne = garder(m, chaines[canal], retires)
                if ligne:
                    lignes.append(ligne)
    if rates * 5 > demandes:
        raise ValueError(f"{rates} demandes sur {demandes} ont échoué")
    if not lignes:
        raise ValueError("aucun sport trouvé : le guide a peut-être changé")
    print(f"Guide : {len(chaines)} chaînes, {len(vus)} programmes, {len(lignes)} de sport")
    dernier = max(datetime.fromtimestamp(s / 1000, BRUXELLES).date() for _, s in vus)
    return {"lignes": lignes, "retires": retires, "jusqu_au": dernier.isoformat(),
            "chaines": sorted(chaines.values(), key=lambda c: c["nr"]), "regions": lire_regions(chaines)}


# ------------------------------------------- Guide TV de Telenet : directs et Play Sports
def lire_telenet(aujourdhui):
    """Le guide de Telenet dit si une émission est en direct. Il donne aussi les programmes de Play Sports 1 et 2."""
    chaines = {}
    for c in json.loads(telecharger(URL_CHAINES)):
        nom = re.sub(r"\s*\bHD\s*(?=\d)", " ", propre(c.get("name")))      # « Play Sports HD1 FR »
        if c.get("logicalChannelNumber") and nom:
            chaines[c["id"]] = (re.sub(r"[\s.]+(FR|NL|HD|Vl)$", "", nom, flags=re.I), "FR" if re.search(r"[\s.]FR$|^RT[BL]|^(TF1|TMC|TFX|France|AB|LN24|TV5|Be )", nom) else "NL")
    if len(chaines) < 40:
        raise ValueError(f"seulement {len(chaines)} chaînes trouvées")
    lignes, emissions, retires, vus, rates = [], [], Counter(), set(), 0
    premier = datetime(aujourdhui.year, aujourdhui.month, aujourdhui.day, tzinfo=timezone.utc) - timedelta(hours=6)
    for i in range(JOURS * 4 + 1):      # un fichier par tranche de 6 heures (heure UTC)
        tranche = premier + timedelta(hours=6 * i)
        time.sleep(0.5)
        try:
            entrees = json.loads(telecharger(f"{URL_GUIDE}{tranche:%Y%m%d%H}0000")).get("entries") or []
        except (OSError, ValueError) as e:
            rates += 1
            print(f"Note : tranche {tranche:%d/%m %Hh} non lue ({e})")
            continue
        for entree in entrees:
            canal = entree.get("channelId")
            for e in (entree.get("events") or []) if canal in chaines else []:
                cle = (canal, e.get("startTime"))
                if not cle[1] or not e.get("endTime") or cle in vus:
                    continue
                vus.add(cle)
                direct = bool(e.get("isLive"))
                titre, detail = propre(e.get("title")), propre(e.get("seriesName"))
                sport = trouver_sport(titre, detail) or ("Voetbal" if FOOTBALL.search(titre + " " + detail) else "Andere sport")
                emissions.append((*chaines[canal], e["startTime"] * 1000, e["endTime"] * 1000, sport, direct))
                chaine = PLAYSPORTS.get(chaines[canal])
                if not chaine:
                    continue
                equipes, evenement = bool(e.get("isSportsTeamEvent")), bool(e.get("isSportsSportEvent"))
                if (equipes or AFFICHE.search(detail)) and detail:
                    titre, detail = detail, titre       # l'affiche en grand, la compétition en dessous
                raison = raison_retrait(titre, detail, sport, (e["endTime"] - e["startTime"]) / 60, direct, True, "", equipes, evenement)
                d, f = (datetime.fromtimestamp(e[c], BRUXELLES) for c in ("startTime", "endTime"))
                x = {"d": d.date().isoformat(), "h": d.strftime("%H:%M"), "f": f.strftime("%H:%M"),
                     "s": e["startTime"] * 1000, "e": e["endTime"] * 1000, "sport": sport, "t": titre,
                     "st": "" if detail.lower() == titre.lower() else detail, "live": direct, "z": [chaine]}
                if not raison or not noter_retrait(retires, x, raison, chaine):
                    lignes.append(x)
    if rates > 8 or not emissions:
        raise ValueError(f"{rates} tranches non lues, {len(emissions)} émissions")
    print(f"Telenet : {len(emissions)} émissions, {len(lignes)} matchs ou événements sur Play Sports 1 et 2")
    return {"lignes": lignes, "directs": index_directs(emissions), "retires": retires}


# ------------------------------------------------------------- Calendrier
class LecteurCalendrier(HTMLParser):
    """<h2>Zaterdag 26 december</h2> puis des <li> : sport, match, chaîne."""

    def __init__(self):
        super().__init__()
        self.titre = self.ligne = None
        self.jour, self.lignes = "", []

    def handle_starttag(self, tag, attrs):
        if tag == "h2":
            self.titre = []
        elif tag == "li":
            self.ligne = []

    def handle_endtag(self, tag):
        if tag == "h2" and self.titre is not None:
            self.jour, self.titre = propre("".join(self.titre)), None
        elif tag == "li" and self.ligne is not None:
            if len(self.ligne) >= 3:
                self.lignes.append((self.jour, self.ligne))
            self.ligne = None

    def handle_data(self, data):
        if self.titre is not None:
            self.titre.append(data)
        elif self.ligne is not None and propre(data):
            self.ligne.append(propre(data))


def deviner_annee(jour, mois, aujourdhui):
    options = []
    for annee in (aujourdhui.year - 1, aujourdhui.year, aujourdhui.year + 1):
        try:
            options.append(date(annee, mois, jour))
        except ValueError:
            pass
    return min(options, key=lambda d: abs((d - aujourdhui).days))


def lire_calendrier(page, aujourdhui):
    lecteur = LecteurCalendrier()
    lecteur.feed(page)
    items = []
    for titre, morceaux in lecteur.lignes:
        d = re.search(r"(\d{1,2})\s+([a-z]+)", titre.lower())
        intitule = " ".join(morceaux[1:-1])
        if not d or d.group(2) not in MOIS or "podcast" in intitule.lower():
            continue
        m = re.match(r"(.*?)\s*((?:\d+/)+\d+)$", morceaux[-1])   # « DAZN Pro League 1/2 »
        noms = [f"{m.group(1)} {n}" for n in m.group(2).split("/")] if m else [morceaux[-1]]
        competition, sep, reste = intitule.partition(": ")
        items.append({
            "d": deviner_annee(int(d.group(1)), MOIS[d.group(2)], aujourdhui).isoformat(),
            "sport": trouver_sport(morceaux[0]) or morceaux[0],
            "t": reste if sep else intitule, "st": competition if sep else "", "noms": noms})
    if not items:
        raise ValueError("aucune ligne trouvée : la page a peut-être changé")
    return {"items": items}


def completer(calendrier, guide):
    """Jours après la fin du guide TV : pas d'heure, numéros pris dans la liste des chaînes."""
    resultat = []
    for x in calendrier["items"]:
        if x["d"] <= guide["jusqu_au"]:
            continue
        z = []
        for nom in x["noms"]:
            trouvees = [c for c in guide["chaines"] if c["n"].lower() == nom.lower()]
            z += trouvees or [{"n": nom, "l": langue, "g": groupe(nom), "nr": None} for langue in ("NL", "FR")]
        resultat.append({"d": x["d"], "h": None, "f": None, "s": None, "e": None, "sport": x["sport"],
                         "t": x["t"], "st": x["st"], "live": False, "z": z})
    return sorted(resultat, key=lambda x: x["d"])


# ----------------------------------------------------------------- Écriture
def ancien_programme():
    try:
        texte = SORTIE.read_text(encoding="utf-8").strip()
        return json.loads(texte[len(PREFIXE):].rstrip(";"))
    except (OSError, ValueError):
        return {}


def est_playsports(x):
    return x["z"][0]["n"].startswith("Play Sports")


def retires_lisibles(lu, total):
    """Ce qui n'est pas affiché, pour contrôle : « raison | chaîne | titre » et le nombre de passages."""
    for source in lu.values():
        total.update(source.get("retires", {}) if isinstance(source, dict) else {})
    return dict(total.most_common(400))


def construire(sources, maintenant, ancien):
    lu, etat, erreurs = {}, {}, []
    for nom, fonction in sources.items():
        try:
            lu[nom] = fonction(maintenant.date())
            etat[nom] = {"ok": True, "lu_le": maintenant.isoformat(timespec="minutes")}
        except Exception as e:  # une source en panne ne doit pas vider la page
            if nom == "journal":        # la DH ne sert qu'à confirmer : son absence n'est pas une erreur
                print("Note : DH non lue,", e)
                continue
            erreurs.append(f"{nom} : {e}")
            etat[nom] = {"ok": False, "lu_le": ancien.get("sources", {}).get(nom, {}).get("lu_le")}
    anciens = ancien.get("items", [])
    telenet, retires = lu.get("playsports", {"directs": {}}), Counter()

    def finir(lignes):
        lignes = etiqueter(jumeler(lignes), lambda z: z["g"] == "pickx", telenet["directs"], lu.get("journal", []))
        return regrouper(ecarter(lignes, retires))

    if "guide" in lu:
        lu["guide"]["items"] = finir(lu["guide"]["lignes"])
    guide = lu.get("guide") or {
        "items": [x for x in anciens if x["h"] and not est_playsports(x)],
        "chaines": [c for c in ancien.get("chaines", []) if not c["n"].startswith("Play Sports")],
        "jusqu_au": ancien.get("jusqu_au") or (maintenant.date() - timedelta(days=1)).isoformat()}
    if "calendrier" in lu:
        plus_tard = completer(lu["calendrier"], guide)
    else:
        plus_tard = [x for x in anciens if not x["h"] and x["d"] > guide["jusqu_au"]]
    playsports = finir(telenet["lignes"]) if "playsports" in lu else [x for x in anciens if x["h"] and est_playsports(x)]
    chaines = sorted(guide["chaines"] + list(PLAYSPORTS.values()),
                     key=lambda c: c["nr"])
    aujourdhui, debut = maintenant.date().isoformat(), int(maintenant.timestamp() * 1000)
    items = sorted((x for x in guide["items"] + playsports if x["e"] > debut), key=lambda x: (x["s"], x["z"][0]["nr"]))
    items += [x for x in plus_tard if x["d"] >= aujourdhui]
    return {"sources": etat, "jusqu_au": guide["jusqu_au"], "chaines": chaines, "items": items,
            "regions": {**ancien.get("regions", {}), **guide.get("regions", {})}, "retires": retires_lisibles(lu, retires)}, erreurs


def ecrire(programme):
    SORTIE.write_text(PREFIXE + json.dumps(programme, ensure_ascii=False, separators=(",", ":")) + ";\n",
                      encoding="utf-8")


def main():
    programme, erreurs = construire({
        "guide": lire_guide,
        "playsports": lire_telenet,
        "journal": lire_journal,
        "calendrier": lambda j: lire_calendrier(telecharger(URL_CALENDRIER), j),
    }, datetime.now(BRUXELLES), ancien_programme())
    ecrire(programme)
    print(f"{len(programme['items'])} lignes écrites dans {SORTIE.name}")
    for sport, n in Counter(x["sport"] for x in programme["items"]).most_common():
        print(f"  {n:4} {sport}")
    for e in erreurs:
        print("ERREUR", e, file=sys.stderr)
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
