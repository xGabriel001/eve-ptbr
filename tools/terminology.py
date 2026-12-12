"""Normalize cached Portuguese prose before applying exact manual translations."""
import re


SPELLING = {
    "bónus": "bônus", "blindagems": "blindagens", "corporaçãoões": "corporações",
    "estaçãoões": "estações", "introduçãos": "introduções", "guardiãoes": "guardiões",
    "execuçãos": "execuções", "esquadrãos": "esquadrões", "capitãos": "capitães",
    "ventilaçãos": "ventilações", "autocanhãos": "autocanhões",
}
BEFORE = {
    "o": "a", "os": "as", "um": "uma", "uns": "umas", "do": "da", "dos": "das",
    "no": "na", "nos": "nas", "ao": "à", "aos": "às", "pelo": "pela", "pelos": "pelas",
    "num": "numa", "dois": "duas", "meu": "minha", "meus": "minhas",
    "algum": "alguma", "alguns": "algumas", "nenhum": "nenhuma",
    "seu": "sua", "seus": "suas", "teu": "tua", "teus": "tuas",
}
for stem in "est dest nest ess dess ness aquel daquel naquel".split():
    BEFORE[stem + "e"] = stem + "a"
    BEFORE[stem + "es"] = stem + "as"

ADJECTIVES = {}
for word in (
    "único novo próprio outro nosso vosso mesmo primeiro segundo terceiro último todo "
    "vário pouco muito pequeno poderoso temido esplêndido certo antigo rápido sinistro belo típico "
    "inúmero magnífico maldito médio autorizado equipado destruído inimigo aliado adequado "
    "pilotado mineiro ativo relacionado solitário localizado amarriano mercenário novato "
    "preparado afetado baseado permitido logístico avançado perdido estrangeiro sozinho "
    "recomendado pesado duro selecionado embalado perfeito especializado envolvido favorito "
    "encomendado montado danificado secreto desacoplado explodido destacado projetado "
    "aleatório inválido visado massivo recuperado atracado acoplado abandonado segurado "
    "capturado encontrado escolhido designado desativado seguro bloqueado"
).split():
    if word.endswith("o"):
        for suffix in ("", "s"):
            ADJECTIVES[word + suffix] = word[:-1] + "a" + suffix
DETERMINERS = "|".join(BEFORE)
PREFIXES = "único novo próprio outro nosso vosso mesmo primeiro segundo terceiro último vário pouco muito pequeno poderoso temido esplêndido certo antigo rápido inúmero magnífico maldito sinistro belo típico".split()
PREFIX = "|".join(w + "s?" for w in PREFIXES) + (
    r"|restantes|seguintes|melhor(?:es)?|maior|principal|venerável|formidável|enorme"
    r"|Minmatar|CONCORD|Jovian|Gurista|Ammatar|Upwell|Capsuleer|Zainou|Caldari"
    r"|Dragoon|Drifter|Sansha|\d+"
)
AFTER = {k: v for k, v in ADJECTIVES.items() if k not in ("muito", "todo", "mesmo", "outro")}
WORDS = {**SPELLING, **BEFORE, **ADJECTIVES, "navio": "nave", "navios": "naves"}
PROTECTED = re.compile(r"(<[^<>]*>|\{[^{}]*\}|\[[^\[\]]*\]|https?://[^\s<>]+)")
TYPO = re.compile(r"\b(?:" + "|".join(SPELLING) + r")\b", re.I)
SHIP = re.compile(
    r"\b(?:(?:todos?|um|alguns|dois) (?=os? |dos? |destes? |desses? ))?"
    r"(?:(?:" + DETERMINERS + r") )?(?:(?:meus?|seus?|teus?|dois) )?"
    r"(?:(?:" + PREFIX + r") ){0,2}navios?\b"
    r"(?:[ \t]+(?:(?:foi|foram|está|estão|será|serão|seja|sejam|é|são) +)?"
    r"(?:" + "|".join(AFTER) + r")\b)?", re.I)
WARP = {
    "Warp Mexilhões": "Warp Scramblers",
    "Warp Mexidores": "Warp Scramblers",
    "Warp Força de Mexilhão": "Força de bloqueio de warp",
    "Warp Disruptores e Mexilhões": "Warp Disruptors e Warp Scramblers",
    "está sendo warp mexido": "está com o warp bloqueado",
}


def _replace(match):
    word = match[0]
    result = WORDS.get(word.lower(), word)
    if word.isupper() and len(word) > 1:
        return result.upper()
    return result.capitalize() if word[0].isupper() else result


def normalize(text):
    if "navio" not in text.lower() and "mexi" not in text.lower() and not TYPO.search(text):
        return text
    parts = PROTECTED.split(text)
    for i in range(0, len(parts), 2):
        part = TYPO.sub(_replace, parts[i])
        if "mexi" in part.lower():
            for old, new in WARP.items():
                part = part.replace(old, new)
        if "navio" in part.lower():
            part = SHIP.sub(lambda m: re.sub(r"\w+", _replace, m[0]), part)
        parts[i] = part
    return "".join(parts)
