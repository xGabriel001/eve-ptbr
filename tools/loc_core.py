import json
import re
import os
import bisect
import ahocorasick

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOSSARY_PATH = os.path.join(BASE, "work", "glossary.json")
PIPELINE_VERSION = "1"

# ---------------------------------------------------------------------------
# Markup / code patterns that must never be translated
# ---------------------------------------------------------------------------

TAG_RE = re.compile(r"</?[A-Za-z][^<>]*>")
PLACEHOLDER_RE = re.compile(r"\{[^{}]*\}")
FORMAT_RE = re.compile(r"%%|%[0-9.]*\$?[sdif]")
BRACKET_RE = re.compile(r"\[/?[a-z][a-z0-9_]*(?:=[^\]]*)?\]", re.IGNORECASE)
URL_RE = re.compile(r"https?://[^\s<>]+")
CODE_RE = re.compile(r"\b[A-Z0-9]{2,}(?:-[A-Z0-9]+)+\b")

# Common English words that are also fragments of proper names. They must be
# translated when they appear on their own (e.g. "Open the Market window"),
# but full proper names containing them (e.g. "Amarr Open Complex") are still
# protected as a whole.
STOPWORDS = frozenset("""
a an the and or but if then else when while of to in on at by for with from as
is are was were be been being am do does did have has had will would can could
shall should may might must not no yes all any both each few more most other
some such only own same so than too very just now this that these those it its
he she they them we you your our their his her my me us who whom whose which
what where why how
open opens opened opening close closes closed closing start starts started
starting stop stops stopped stopping end ends ended ending begin begins began
begun beginning finish finishes finished finishing select selects selected
selecting enter enters entered entering exit exits exited exiting cancel apply
accept decline save load delete remove add edit create make use used using show
hide display enable disable enabled disabled active inactive online offline
ready available unavailable valid invalid true false on off up down left right
top bottom next previous back forward first last final new old free full empty
high low medium small large big little short long fast slow good bad best worst
main primary secondary major minor greater lesser prime inner outer upper lower
central eastern western northern southern north south east west grand great
royal imperial national international universal global local regional federal
public private independent united allied
ship ships item items station stations structure structures system systems
module modules skill skills market markets contract contracts wallet fleet
alliance corporation corp drone drones fighter fighters weapon weapons shield
shields armor armour hull capacitor cargo container wreck gate stargate
wormhole anomaly signature probe relic data site agent mission plex isk lp
npc pvp pve dps tank logistics command state empire federation republic nation
tribe faction race bloodline ancestry school region constellation planet moon
sun star asteroid belt cloud gas ore ice rock metal mineral alloy compound
energy power defense defence attack damage speed range rate capacity volume
mass radius time day days hour hours minute minutes second seconds week weeks
month months year years today tomorrow yesterday
one two three four five six seven eight nine ten zero none null unknown
undefined default custom standard basic advanced elite expert rookie veteran
window windows menu menus button buttons tab tabs panel page pages list lists
option options setting settings config configuration info information details
detail description name names type types value values amount total level
levels rank status mode size class group category section entry entries action
actions event events message messages error errors warning note notes help
about done retry continue resume pause play view search filter sort order
price quantity balance credit debit buy sell trade offer bid ask
current selected available required optional maximum minimum average percent
left right center centre middle side top bottom front rear
damage resist resistance bonus penalty effect duration cooldown activation
aggressive passive hostile neutral friendly idle busy engaged warping docked undocked
throne emperor empress king queen prince princess lord lady duke duchess
baron baroness heir dynasty purity serenity faith church temple order kingdom
mandate cartel syndicate
""".split())

# ---------------------------------------------------------------------------
# Terms: either keep in English or map directly to a pt-BR term.
# Each entry is (compiled regex, target function). The target function gets the
# match and returns the replacement text.
# ---------------------------------------------------------------------------

def _keep(m):
    return m.group(0)


def _standing(m):
    plural = bool(m.group(1))
    word = "Reputações" if plural else "Reputação"
    if m.group(0)[:1].islower():
        word = word[:1].lower() + word[1:]
    if m.group(0).isupper():
        word = word.upper()
    return word


KEEP_TERMS = [
    r"SKIN", r"PLEX", r"ISK", r"LP", r"MWD", r"AB", r"DPS", r"NPC", r"PvP", r"PvE",
    r"CONCORD", r"EDENCOM", r"ORE", r"ESS", r"POS", r"T1", r"T2", r"T3",
    r"EVE", r"Aura", r"New Eden", r"Warp", r"Fitting", r"Blueprint", r"Killmail",
    r"Cyno", r"Fighter", r"Fighters", r"SKINs", r"Status",
]
KEEP_REGEXES = []
for term in KEEP_TERMS:
    flags = re.IGNORECASE if any(c.islower() for c in term) else 0
    KEEP_REGEXES.append((re.compile(r"(?<![A-Za-zÀ-ÿ])" + re.escape(term) + r"(?![A-Za-zÀ-ÿ])", flags), _keep))

MAP_TERMS = [
    (re.compile(r"(?<![A-Za-zÀ-ÿ])standing(s)?(?![A-Za-zÀ-ÿ])", re.IGNORECASE), _standing),
    (re.compile(r"(?<![A-Za-zÀ-ÿ])security status(?![A-Za-zÀ-ÿ])", re.IGNORECASE),
     lambda m: ("Status de segurança" if m.group(0)[:1].isupper() else "status de segurança")),
    (re.compile(r"(?<![A-Za-zÀ-ÿ])overview(?![A-Za-zÀ-ÿ])", re.IGNORECASE),
     lambda m: ("Visão geral" if m.group(0)[:1].isupper() else "visão geral")),
]
TERM_REGEXES = KEEP_REGEXES + MAP_TERMS

# ---------------------------------------------------------------------------
# pt-BR post-processing (applied to Portuguese output before restoring tokens)
# ---------------------------------------------------------------------------

PTBR_REPLACEMENTS = [
    (r"desactiva(r|ção|do|da|dos|das)", lambda m: "desativa" + m.group(1)),
    (r"activ(a|o|os|as|ar|ação|ado|ada|ados|adas)", lambda m: "ativ" + m.group(1)),
    (r"actual(mente)?", lambda m: "atual" + (m.group(1) or "")),
    (r"actualiza(r|ção|do|da)", lambda m: "atualiza" + m.group(1)),
    (r"objectiv(o|os|a|as)", lambda m: "objetiv" + m.group(1)),
    (r"object(o|os|a|as)", lambda m: "objet" + m.group(1)),
    (r"acç(ão|ões)", lambda m: "aç" + m.group(1)),
    (r"direcç(ão|ões)", lambda m: "direç" + m.group(1)),
    (r"direct(or|ores|ora|oras)", lambda m: "diret" + m.group(1)),
    (r"direct(amente|o|os|a|as)", lambda m: "diret" + m.group(1)),
    (r"selecç(ão|ões)", lambda m: "seleç" + m.group(1)),
    (r"colect(ivo|iva|ivos|ivas|âneo|ânea|âneos|âneas|e|es|ar|ação|ado|ada|ados|adas)",
     lambda m: "colet" + m.group(1)),
    (r"actividade(s)?", lambda m: "atividade" + (m.group(1) or "")),
    (r"efectiv(o|os|a|as|amente)?", lambda m: "efetiv" + (m.group(1) or "")),
    (r"facto(s)?", lambda m: "fato" + (m.group(1) or "")),
    (r"registo(s)?", lambda m: "registro" + (m.group(1) or "")),
    (r"planeamento(s)?", lambda m: "planejamento" + (m.group(1) or "")),
    (r"sítio(s)?", lambda m: "site" + (m.group(1) or "")),
    (r"digitalização", lambda m: "escaneamento"),
    (r"digitalizações", lambda m: "escaneamentos"),
    (r"digitalizar", lambda m: "escanear"),
    (r"digitalizado(s)?", lambda m: "escaneado" + (m.group(1) or "")),
    (r"digitalizada(s)?", lambda m: "escaneada" + (m.group(1) or "")),
    (r"digitalizando", lambda m: "escaneando"),
    (r"digitaliza", lambda m: "escaneia"),
    (r"secç(ão|ões)", lambda m: "seç" + m.group(1)),
    (r"colecç(ão|ões)", lambda m: "coleç" + m.group(1)),
    (r"protecç(ão|ões)", lambda m: "proteç" + m.group(1)),
    (r"detecç(ão|ões)", lambda m: "detecç" + m.group(1)),
    (r"excepç(ão|ões)", lambda m: "exceç" + m.group(1)),
    (r"optimiz(a|ar|ação|ado|ada)", lambda m: "otimiz" + m.group(1)),
    (r"contact(o|os|a|as)", lambda m: "contat" + m.group(1)),
    (r"control(o|os)", lambda m: "control" + ("e" if m.group(1) == "o" else "es")),
    (r"equipa(s)?", lambda m: "equipe" + (m.group(1) or "")),
    (r"utilizador(es)?", lambda m: "usuário" + ("s" if m.group(1) else "")),
    (r"ecrã(s)?", lambda m: "tela" + (m.group(1) or "")),
    (r"ficheiro(s)?", lambda m: "arquivo" + (m.group(1) or "")),
    (r"palavra-passe", lambda m: "senha"),
    (r"telemóvel", lambda m: "celular"),
    (r"autocarro(s)?", lambda m: "ônibus"),
    (r"comboio(s)?", lambda m: "trem" + ("s" if m.group(1) else "")),
    (r"carruagem(ns)?", lambda m: "vagão" + ("ões" if m.group(1) else "")),
    (r"frigorífico(s)?", lambda m: "geladeira" + (m.group(1) or "")),
    (r"gelado(s)?", lambda m: "sorvete" + ("s" if m.group(1) else "")),
    (r"sumo(s)?", lambda m: "suco" + ("s" if m.group(1) else "")),
    (r"pequeno-almoço", lambda m: "café da manhã"),
    (r"casa de banho", lambda m: "banheiro"),
    (r"rapariga(s)?", lambda m: "garota" + (m.group(1) or "")),
    (r"rapaz(es)?", lambda m: "garoto" + ("s" if m.group(1) else "")),
    (r"miúd(o|os|a|as)", lambda m: {"o": "garoto", "os": "garotos", "a": "garota", "as": "garotas"}[m.group(1)]),
    (r"fixe(s)?", lambda m: "legal"),
    (r"stock", lambda m: "estoque"),
    (r"portagem(ns)?", lambda m: "pedágio" + ("s" if m.group(1) else "")),
    (r"ementa(s)?", lambda m: "cardápio" + (m.group(1) or "")),
    (r"empregado de mesa", lambda m: "garçom"),
    (r"duche(s)?", lambda m: "chuveiro" + (m.group(1) or "")),
    (r"eléctrico(s)?", lambda m: "bonde" + ("s" if m.group(1) else "")),
    (r"armadura(s)?", lambda m: "blindagem" + ("s" if m.group(1) else "")),
    (r"afterburner(s)?", lambda m: "pós-combustor" + ("es" if m.group(1) else "")),
    (r"stargate(s)?", lambda m: "portal estelar" + ("es" if m.group(1) else "")),
    (r"station(s)?", lambda m: "estação" + ("ões" if m.group(1) else "")),
    (r"structure(s)?", lambda m: "estrutura" + (m.group(1) or "")),
    (r"module(s)?", lambda m: "módulo" + ("s" if m.group(1) else "")),
    (r"shield(s)?", lambda m: "escudo" + ("s" if m.group(1) else "")),
    (r"armor(s)?", lambda m: "blindagem" + ("ns" if m.group(1) else "")),
    (r"hull(s)?", lambda m: "casco" + ("s" if m.group(1) else "")),
    (r"fleet(s)?", lambda m: "frota" + ("s" if m.group(1) else "")),
    (r"alliance(s)?", lambda m: "aliança" + ("s" if m.group(1) else "")),
    (r"corporation(s)?", lambda m: "corporação" + ("ões" if m.group(1) else "")),
    (r"market(s)?", lambda m: "mercado" + ("s" if m.group(1) else "")),
    (r"contract(s)?", lambda m: "contrato" + ("s" if m.group(1) else "")),
    (r"wallet(s)?", lambda m: "carteira" + ("s" if m.group(1) else "")),
    (r"skill(s)?", lambda m: "habilidade" + ("s" if m.group(1) else "")),
    (r"implant(s)?", lambda m: "implante" + ("s" if m.group(1) else "")),
    (r"wormhole(s)?", lambda m: "buraco de minhoca" + ("s" if m.group(1) else "")),
    (r"anomal(y|ies)", lambda m: "anomalia" if m.group(1) == "y" else "anomalias"),
    (r"signature(s)?", lambda m: "assinatura" + ("s" if m.group(1) else "")),
    (r"probe(s)?", lambda m: "sonda" + ("s" if m.group(1) else "")),
    (r"bounty|bounties", lambda m: "recompensa" if m.group(0).lower() == "bounty" else "recompensas"),
    (r"undock", lambda m: "desacoplar"),
    (r"dock", lambda m: "acoplar"),
    (r"logistics", lambda m: "logística"),
    (r"command", lambda m: "comando"),
]

# European Portuguese "a + infinitive" progressive -> Brazilian gerund.
_GERUNDS = {
    "verificar": "verificando",
    "carregar": "carregando",
    "processar": "processando",
    "ligar": "conectando",
    "desligar": "desconectando",
    "criar": "criando",
    "atualizar": "atualizando",
    "instalar": "instalando",
    "transferir": "transferindo",
    "procurar": "procurando",
    "sincronizar": "sincronizando",
    "validar": "validando",
    "abrir": "abrindo",
    "fechar": "fechando",
    "iniciar": "iniciando",
    "terminar": "terminando",
    "entrar": "entrando",
    "sair": "saindo",
    "aguardar": "aguardando",
    "calibrar": "calibrando",
    "calcular": "calculando",
    "pesquisar": "pesquisando",
    "analisar": "analisando",
    "reparar": "reparando",
    "recarregar": "recarregando",
    "completar": "completando",
}
for _inf, _ger in _GERUNDS.items():
    PTBR_REPLACEMENTS.append((r"a " + _inf, lambda m, g=_ger: g))
PTBR_COMPILED = [(re.compile(r"(?<![A-Za-zÀ-ÿ])" + p + r"(?![A-Za-zÀ-ÿ])", re.IGNORECASE), r) for p, r in PTBR_REPLACEMENTS]


def _apply_case(src, dst):
    if src.isupper():
        return dst.upper()
    if src[:1].isupper():
        return dst[:1].upper() + dst[1:]
    return dst


def apply_ptbr(text):
    for pattern, repl in PTBR_COMPILED:
        def _sub(m):
            try:
                return _apply_case(m.group(0), repl(m))
            except Exception:
                return m.group(0)
        text = pattern.sub(_sub, text)
    return text


# ---------------------------------------------------------------------------
# Glossary / automaton
# ---------------------------------------------------------------------------

def load_names():
    with open(GLOSSARY_PATH, "r", encoding="utf-8") as f:
        glossary = json.load(f)
    common_parts = set()
    common_path = os.path.join(BASE, "work", "common_parts.json")
    if os.path.exists(common_path):
        with open(common_path, "r", encoding="utf-8") as f:
            common_parts = set(json.load(f))
    names = set()
    for key, arr in glossary.items():
        for n in arr:
            if not isinstance(n, str):
                continue
            n = n.strip()
            if not (2 <= len(n) <= 120):
                continue
            if not any(c.isalpha() for c in n):
                continue
            # A single common word is too ambiguous to protect globally.
            if " " not in n and n.lower() in STOPWORDS:
                continue
            # Fragments that are ordinary English words (Here, Captain, Sure)
            # must be translated; real entities remain protected through their
            # own categories (types, factions, systems...).
            if key == "proper_parts" and n in common_parts:
                continue
            names.add(n)
    return sorted(names)


def build_automaton(names):
    A = ahocorasick.Automaton()
    for n in names:
        A.add_word(n, n)
    A.make_automaton()
    return A


def _boundary_ok(text, start, end):
    if start > 0:
        c = text[start - 1]
        if c.isalnum() or c == "_":
            return False
    if end < len(text):
        c = text[end]
        if c.isalnum() or c == "_":
            return False
    return True


def _overlaps(spans, s, e):
    i = bisect.bisect_left([x[0] for x in spans], s) if spans else 0
    for j in (i - 1, i):
        if 0 <= j < len(spans):
            ss, ee = spans[j][0], spans[j][1]
            if s < ee and e > ss:
                return True
    return False


class TokenValue(str):
    """Restored value for a markup token. Remembers whether the token was
    glued to the surrounding text, so the temporary separating spaces added
    before translation can be removed exactly afterwards."""

    __slots__ = ("tight_before", "tight_after")


def find_names(text, automaton, occupied=None):
    """Return (start, end, name) for non-overlapping proper-name matches.
    Includes an English possessive suffix in the span, but reports only the
    name itself so the restoration keeps the name in English."""
    matches = []
    for end, name in automaton.iter(text):
        start = end - len(name) + 1
        if start < 0:
            continue
        if not _boundary_ok(text, start, end + 1):
            continue
        matches.append((start, end + 1, len(name), name))
    matches.sort(key=lambda x: (x[0], -x[2]))
    selected = []
    last_end = -1
    for s, e, ln, name in matches:
        if s < last_end:
            continue
        if occupied is not None and _overlaps(occupied, s, e):
            continue
        e2 = e
        if text[e:e + 2] in ("'s", "’s"):
            e2 = e + 2
        selected.append((s, e2, name))
        last_end = e2
    return selected


def protect(text, automaton, token_prefix="x", use_names=True, use_terms=True):
    prefix = token_prefix
    while ("<" + prefix) in text:
        prefix += "x"

    spans = []  # (start, end, kind, replacement)
    occupied = []  # (start, end) of fixed markup spans

    def add_markup(regex):
        for m in regex.finditer(text):
            s, e = m.span()
            if e > s:
                occupied.append((s, e))
                spans.append((s, e, "markup", m.group(0)))

    add_markup(TAG_RE)
    add_markup(PLACEHOLDER_RE)
    add_markup(FORMAT_RE)
    add_markup(BRACKET_RE)
    add_markup(URL_RE)
    add_markup(CODE_RE)
    occupied.sort()

    # proper names
    if use_names:
        for s, e, name in find_names(text, automaton, occupied):
            occupied.append((s, e))
            spans.append((s, e, "name", name))
        occupied.sort()

    # terms (only outside markup/names)
    term_spans = []
    if use_terms:
        for regex, fn in TERM_REGEXES:
            for m in regex.finditer(text):
                s, e = m.span()
                if not _boundary_ok(text, s, e):
                    continue
                if _overlaps(occupied, s, e):
                    continue
                term_spans.append((s, e, len(m.group(0)), fn(m)))
    term_spans.sort(key=lambda x: (x[0], -x[2]))
    last_end = -1
    for s, e, ln, repl in term_spans:
        if s < last_end:
            continue
        # avoid overlap with previously selected term spans and markup/names
        if any(s < ee and e > ss for ss, ee, *_ in spans):
            continue
        spans.append((s, e, "term", repl))
        last_end = e

    if not spans:
        return text, {}

    spans.sort(key=lambda x: x[0])
    token_map = {}
    out = []
    pos = 0
    idx = 0
    for s, e, kind, repl in spans:
        if s < pos:
            continue
        tok = "<%s%d>" % (prefix, idx)
        idx += 1
        piece = tok
        if kind == "markup":
            val = TokenValue(repl)
            val.tight_before = s > 0 and not text[s - 1].isspace()
            val.tight_after = e < len(text) and not text[e].isspace()
            if val.tight_before:
                piece = " " + piece
            if val.tight_after:
                piece = piece + " "
            token_map[tok] = val
        else:
            token_map[tok] = repl
        out.append(text[pos:s])
        out.append(piece)
        pos = e
    out.append(text[pos:])
    return "".join(out), token_map


def restore(translated, token_map):
    missing = [tok for tok in token_map if tok not in translated]
    restored = translated
    for tok, original in sorted(token_map.items(), key=lambda kv: -len(kv[0])):
        if isinstance(original, TokenValue):
            if getattr(original, "tight_before", False):
                restored = re.sub(r"[ \t]*" + re.escape(tok), tok, restored)
            if getattr(original, "tight_after", False):
                restored = re.sub(re.escape(tok) + r"[ \t]*", tok, restored)
        restored = restored.replace(tok, original)
    return restored, missing


def looks_like_code(text):
    s = text.strip()
    if not s:
        return True
    if re.fullmatch(r"[0-9.,:;%/\\\-+_=#*()\[\]{}<>|&@$'\"!\s]+", s):
        return True
    # Acronyms / all-caps tokens (EVE, ISK, PLEX, CONCORD, T1, II...)
    if s.isupper() and re.search(r"[A-Z]", s):
        return True
    # Compact identifiers containing digits (AD001, A1B2, 3rd...)
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9\-_./]*", s) and re.search(r"\d", s):
        return True
    return False


def has_translatable_text(protected):
    # Remove tokens and check whether any letters remain.
    stripped = re.sub(r"<[^<>]*>", "", protected)
    return bool(re.search(r"[A-Za-zÀ-ÿ]{2,}", stripped))


# ---------------------------------------------------------------------------
# Translation with chunking (texts are already protected)
# ---------------------------------------------------------------------------

def split_protected(text, max_len=800):
    units = re.split(r"(\s+)", text)
    chunks = []
    cur = ""
    for u in units:
        if not u:
            continue
        if len(cur) + len(u) <= max_len:
            cur += u
            continue
        if cur:
            chunks.append(cur)
        while len(u) > max_len:
            chunks.append(u[:max_len])
            u = u[max_len:]
        cur = u
    if cur:
        chunks.append(cur)
    return chunks or [text]


MAX_SOURCE_LEN = 5000
TOKEN_RE = re.compile(r"<x+\d+>")


def _find_split(text, mid):
    """Find a whitespace split point near mid, preferring sentence breaks."""
    lo = max(1, mid - 220)
    hi = min(len(text) - 1, mid + 220)
    best = None
    for i in range(lo, hi):
        if text[i] == " ":
            score = abs(i - mid)
            if text[i - 1] in ".!?;\n":
                score -= 1000
            if best is None or score < best[0]:
                best = (score, i)
    if best is not None:
        return best[1]
    for d in range(1, max(2, len(text) // 2)):
        for i in (mid - d, mid + d):
            if 0 < i < len(text) and text[i] == " ":
                return i
    return mid


def _safe_split(text, cut):
    for m in TOKEN_RE.finditer(text):
        if m.start() < cut < m.end():
            return m.end()
    return cut


def _split_segments(chunk, token_map):
    """Split on paragraph boundaries (<br> tokens and real newlines)."""
    cuts = set()
    for m in TOKEN_RE.finditer(chunk):
        orig = token_map.get(m.group(0), "")
        if orig.lower().startswith("<br"):
            cuts.add(m.start())
    for i, ch in enumerate(chunk):
        if ch == "\n":
            cuts.add(i)
    cuts = sorted(c for c in cuts if 0 < c < len(chunk))
    if not cuts:
        return [chunk]
    parts = []
    last = 0
    for c in cuts:
        if c > last:
            parts.append(chunk[last:c])
            last = c
    if last < len(chunk):
        parts.append(chunk[last:])
    return parts


def _translate_segments(chunk, token_map, translator_fn):
    """Translate paragraph segments independently. A segment whose tokens are
    dropped is kept in English instead of failing the whole text."""
    parts = _split_segments(chunk, token_map)
    if len(parts) <= 1:
        return None, None
    outs = []
    partial = False
    for part in parts:
        core = part.strip()
        if not core or not has_translatable_text(part):
            outs.append(part)
            continue
        lead_len = len(part) - len(part.lstrip())
        trail_len = len(part) - len(part.rstrip())
        lead = part[:lead_len]
        trail = part[len(part) - trail_len:] if trail_len else ""
        try:
            out = translator_fn(core)
        except Exception:
            outs.append(part)
            partial = True
            continue
        if not out.strip():
            outs.append(part)
            partial = True
            continue
        toks = [t for t in token_map if t in part]
        missing = [t for t in toks if t not in out]
        if missing:
            outs.append(part)
            partial = True
        else:
            outs.append(lead + out + trail)
    joined = "".join(outs)
    toks = [t for t in token_map if t in chunk]
    missing = [t for t in toks if t not in joined]
    if missing:
        return None, "missing tokens after segment split: %s" % ",".join(missing[:5])
    return joined, ("partial: kept some segments in English" if partial else None)


def _translate_chunk(chunk, token_map, translator_fn, depth=0):
    """Translate one protected chunk, retrying by paragraph/long-sentence
    splits if Argos drops a token."""
    core = chunk.strip()
    if not core:
        return chunk, None
    lead_len = len(chunk) - len(chunk.lstrip())
    trail_len = len(chunk) - len(chunk.rstrip())
    lead = chunk[:lead_len]
    trail = chunk[len(chunk) - trail_len:] if trail_len else ""
    try:
        out = translator_fn(core)
    except Exception as e:
        return None, "exception: %r" % (e,)
    if core and not out.strip():
        return None, "empty translation"
    tokens_in_chunk = [t for t in token_map if t in chunk]
    missing = [t for t in tokens_in_chunk if t not in out]
    if not missing:
        return lead + out + trail, None

    # Argos often drops a placeholder at the very start of a sentence.
    # Prefixing the text with ". " keeps the placeholder and the prefix is
    # removed afterwards.
    if not core.startswith((".", "!", "?", ",", ";", ":")):
        try:
            out2 = translator_fn(". " + core)
        except Exception:
            out2 = None
        if out2 and out2.startswith(". "):
            cand = out2[2:]
            if cand.strip() and all(t in cand for t in tokens_in_chunk):
                return lead + cand + trail, None

    seg_out, seg_note = _translate_segments(chunk, token_map, translator_fn)
    if seg_out is not None:
        return seg_out, seg_note

    if depth < 4 and len(core) > 180:
        cut = _safe_split(core, _find_split(core, len(core) // 2))
        if 0 < cut < len(core):
            left, left_note = _translate_chunk(core[:cut], token_map, translator_fn, depth + 1)
            right, right_note = _translate_chunk(core[cut:], token_map, translator_fn, depth + 1)
            if left is not None and right is not None:
                notes = [n for n in (left_note, right_note) if n]
                return lead + left + right + trail, ("; ".join(notes) if notes else None)
            err = left_note or right_note or "missing tokens after split"
            return None, err
    return None, "missing tokens: %s" % ",".join(missing[:5])


def _translate_protected(text, automaton, translator_fn, max_len, use_names, use_terms=True):
    protected, token_map = protect(
        text, automaton, use_names=use_names, use_terms=use_terms
    )
    if not has_translatable_text(protected):
        return text, "skipped", None

    chunks = split_protected(protected, max_len)
    outs = []
    notes = []
    for chunk in chunks:
        out, note = _translate_chunk(chunk, token_map, translator_fn)
        if out is None:
            return text, "failed", note
        if note:
            notes.append(note)
        outs.append(out)

    joined = "".join(outs)
    joined = apply_ptbr(joined)
    restored, missing = restore(joined, token_map)
    if missing:
        return text, "failed", "missing tokens after join: %s" % ",".join(missing[:5])
    if len(protected) > 120 and len(joined) < 0.25 * len(protected):
        return text, "failed", "suspiciously short translation"
    return restored, "ok", ("; ".join(notes) if notes else None)


def _names_preserved(text, translated, automaton):
    for s, e, name in find_names(text, automaton):
        if not any(c.isupper() for c in name):
            continue
        if name not in translated:
            return False, name
    return True, None


def _terms_preserved(text, translated):
    """Case-sensitive acronyms/keep-terms must appear unchanged."""
    for rx, _fn in KEEP_REGEXES:
        if rx.flags & re.IGNORECASE:
            continue
        for m in rx.finditer(text):
            if m.group(0) not in translated:
                return False, m.group(0)
    return True, None


def translate_with_tokens(text, automaton, translator_fn, max_len=800):
    """Translate one text. Returns (result, status, reason).
    status: ok | skipped | failed
    On failure the original English text is returned, per user requirement.
    """
    if not text or not text.strip():
        return text, "skipped", None
    if len(text) > MAX_SOURCE_LEN:
        return text, "skipped", "too long (%d chars)" % len(text)
    if "do not translate" in text.lower():
        return text, "skipped", "do not translate marker"
    if looks_like_code(text):
        return text, "skipped", None

    result, status, reason = _translate_protected(
        text, automaton, translator_fn, max_len, use_names=True
    )
    if status != "failed":
        return result, status, reason

    first_reason = reason
    # Fallback 1: translate without name placeholders and accept only if every
    # proper name is still present verbatim. Rescues sentences where Argos
    # drops a name used attributively ("Serpentis guards").
    result2, status2, reason2 = _translate_protected(
        text, automaton, translator_fn, max_len, use_names=False
    )
    if status2 == "ok":
        ok, missing_name = _names_preserved(text, result2, automaton)
        if ok:
            note = "fallback without name protection"
            if reason2:
                note += "; " + reason2
            return result2, "ok", note

    # Fallback 2: also let Argos handle keep-terms, verifying names and
    # case-sensitive acronyms afterwards.
    result3, status3, reason3 = _translate_protected(
        text, automaton, translator_fn, max_len, use_names=False, use_terms=False
    )
    if status3 == "ok":
        ok, missing_name = _names_preserved(text, result3, automaton)
        if not ok:
            return text, "failed", "%s; fallback lost name %r" % (first_reason, missing_name)
        ok2, missing_term = _terms_preserved(text, result3)
        if not ok2:
            return text, "failed", "%s; fallback lost term %r" % (first_reason, missing_term)
        note = "fallback without name/term protection"
        if reason3:
            note += "; " + reason3
        return result3, "ok", note
    return text, "failed", first_reason
