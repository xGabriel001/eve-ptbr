import zipfile
import json
import os
import re
import collections

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SDE = os.path.join(BASE, "sde", "sde.zip")
OUT = os.path.join(BASE, "work")
os.makedirs(OUT, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

z = zipfile.ZipFile(SDE)

def iter_jsonl(name):
    with z.open(name) as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)

def en_name(obj):
    n = obj.get("name")
    if isinstance(n, dict):
        return n.get("en")
    if isinstance(n, str):
        return n
    return None

# category map
categories = {o["_key"]: en_name(o) for o in iter_jsonl("categories.jsonl")}
groups = {o["_key"]: o for o in iter_jsonl("groups.jsonl")}
group_cat = {gid: g.get("categoryID") for gid, g in groups.items()}

# Categories of types whose English names should be kept.
PROTECT_CATEGORIES = {
    4, 6, 7, 8, 9, 16, 17, 18, 20, 22, 23, 24, 25, 30, 32, 34, 35,
    39, 40, 41, 42, 43, 46, 49, 63, 65, 66, 87, 91, 2100, 2118, 2143, 350001,
}

# Generic single words that are also type names but should still be translated
# when they occur as ordinary words in a sentence.
GENERIC_STOP = {
    "shield", "armor", "hull", "capacitor", "warp", "jump", "drive", "engine",
    "reactor", "sensor", "sensors", "mining", "cargo", "container", "station",
    "structure", "module", "drone", "fighter", "skill", "blueprint", "test",
    "system", "planet", "moon", "sun", "star", "asteroid", "belt", "gate",
    "wormhole", "anomaly", "signature", "scan", "probe", "relic", "data",
    "site", "agent", "mission", "market", "contract", "corporation", "alliance",
    "fleet", "wing", "squad", "implant", "clone", "skin", "plex", "isk", "lp",
    "npc", "pvp", "pve", "dps", "tank", "logistics", "command", "destroyer",
    "cruiser", "frigate", "battleship", "industrial", "hauler", "freighter",
    "carrier", "dreadnought", "titan", "supercarrier", "corvette", "shuttle",
    "navy", "army", "state", "empire", "federation", "republic", "nation",
    "tribe", "faction", "race", "bloodline", "ancestry", "school", "region",
    "constellation", "beacon", "relay", "cargo", "wreck", "debris", "cloud",
    "gas", "ore", "ice", "rock", "metal", "mineral", "alloy", "compound",
    "shield", "energy", "power", "defense", "defence", "attack", "damage",
    "speed", "range", "rate", "capacity", "volume", "mass", "radius",
}

def good_type_name(name):
    if not name or not isinstance(name, str):
        return False
    if name.startswith("#"):
        return False
    if len(name) < 2:
        return False
    if "{" in name or "}" in name or "<" in name or ">" in name:
        return False
    if name.strip().lower() in GENERIC_STOP:
        return False
    return True

glossary = collections.OrderedDict()
counts = {}

# Types
type_names = set()
for o in iter_jsonl("types.jsonl"):
    if not o.get("published"):
        continue
    gid = o.get("groupID")
    if group_cat.get(gid) not in PROTECT_CATEGORIES:
        continue
    n = en_name(o)
    if good_type_name(n):
        type_names.add(n)
glossary["types"] = sorted(type_names)
counts["types"] = len(type_names)

def simple_names(filename, key_name="name", filter_fn=None):
    out = set()
    for o in iter_jsonl(filename):
        n = en_name(o)
        if n and (filter_fn is None or filter_fn(n)):
            out.add(n)
    return sorted(out)

glossary["solar_systems"] = simple_names("mapSolarSystems.jsonl")
glossary["regions"] = simple_names("mapRegions.jsonl")
glossary["constellations"] = simple_names("mapConstellations.jsonl")
glossary["factions"] = simple_names("factions.jsonl")
glossary["npc_corporations"] = simple_names("npcCorporations.jsonl")
glossary["npc_characters"] = simple_names("npcCharacters.jsonl")
glossary["races"] = simple_names("races.jsonl")
glossary["bloodlines"] = simple_names("bloodlines.jsonl")
glossary["ancestries"] = simple_names("ancestries.jsonl")
glossary["schools"] = simple_names("schools.jsonl")
glossary["dungeons"] = simple_names("dungeons.jsonl")
glossary["landmarks"] = simple_names("landmarks.jsonl")


def strip_site_prefixes(names):
    out = set(names)
    for n in names:
        for prefix in ("POI: ", "POI - ", "POI "):
            if n.startswith(prefix):
                rest = n[len(prefix):].strip()
                if rest:
                    out.add(rest)
    return sorted(out)


def add_plural_variants(names):
    out = set(names)
    for n in names:
        if " " in n and n[-1].isalpha() and not n.endswith(("s", "S")):
            out.add(n + "s")
    return sorted(out)


for key in ("dungeons", "landmarks", "factions", "npc_corporations"):
    glossary[key] = add_plural_variants(strip_site_prefixes(glossary[key]))

skin_names = set()
for o in iter_jsonl("skins.jsonl"):
    n = o.get("internalName")
    if n and isinstance(n, str) and len(n) >= 3 and not n.startswith("#"):
        skin_names.add(n)
glossary["skins"] = sorted(skin_names)
counts["skins"] = len(skin_names)

# Extra proper-name parts so short references like "Kaalakiota" or "Sobaseki"
# are kept in English even when the full name is not present.
GENERIC_WORDS = set("""
Corporation Corp Company Holdings Holding Industries Industry Enterprise Enterprises
Group Navy Army State Empire Federation Republic Union Alliance Bureau Agency Institute
University School Academy Bank Mining Trading Trade Market Markets Logistics Security
Forces Force Command Division Fleet Wing Station Structure Structures Systems System
Technologies Technology Tech Dynamics Labs Laboratory Laboratories Research Development
Manufacturing Production Services Service Solutions Network Consortium Cartel Syndicate
Legion Nation Ministry Department Office Council Assembly Parliament Church Temple Order
Brotherhood Sisters Society Collective Directorate Marines Police Customs Tribe Clan
Family House Royal Imperial Armada Squadron Unit Units Defense Defence Guard Guards
Intelligence Administration Authority Commission Committee Association League Coalition
Confederacy Combine Conglomerate Capital Partners Partnership Ventures Investments Finance
Financial Exchange Shipping Transport Transportation Freight Supply Supplies Resources
Resource Materials Material Fabrication Engineering Communications Communication Data
Information Analytics Innovation Science Sciences Facility Facilities Plant Plants Refinery
Refineries Foundry Foundries Mines Ore Metals Metal Steel Iron Gold Silver Crystal Crystals
Chemicals Chemical Pharmaceutical Pharmaceuticals Biotech Genetics Medical Health Care
Foods Food Agriculture Farming Fisheries Forestry Energy Power Electric Electrical
Electronics Robotics Automation Aerospace Space Astronautics Orbital Shipyards Shipyard
Dockyards Dockyard Construction Builders Build Design Propulsion Drive Drives Engines
Engine Reactors Reactor Fusion Plasma Ion Laser Lasers Weapons Weapon Arms Armaments
Munitions Ammunition Shield Armor Hull Aegis Guardian Guardians Protectors Protection Safe
Safety Rescue Relief Aid Charity Faith Spirit Light Dark Star Stars Sun Sunrise Sunset
Dawn Dusk Night Day Horizon Sky Heaven Hell Angel Angels Demon Demons Blood Raven Ravens
Wolf Wolves Fox Falcon Hawk Eagle Dragon Serpent Snake Spider Scorpion Widow Reaper Ghost
Phantom Specter Spectre Wraith Shadow Shadows Storm Thunder Lightning Frost Ice Fire Flame
Inferno Ember Ash Dust Sand Stone Rock Mountain River Sea Ocean Wave Tide Wind Cloud Rain
Snow Fog Mist Void Abyss Chaos Order Balance Harmony Discord Truth Hope Despair Dream
Dreams Nightmare Vision Prophecy Oracle Fate Destiny Fortune Luck Glory Honor Honour Valor
Courage Fear Rage Wrath Pride Greed Envy Sloth Lust Gluttony War Peace Victory Defeat
Triumph Ruin Salvation Damnation Redemption Genesis Exodus Revelation Ascension Transcendence
Eternity Infinity Nova Supernova Pulsar Quasar Nebula Galaxy Universe Cosmos Eden Paradise
Utopia Dystopia New Old First Last Final Beginning End Alpha Omega Beta Gamma Delta Epsilon
Zeta Eta Theta Iota Kappa Lambda Mu Nu Xi Omicron Pi Rho Sigma Tau Upsilon Phi Chi Psi
Prime Secondary Tertiary Major Minor Greater Lesser High Low Upper Lower Inner Outer
Central Eastern Western Northern Southern North South East West Grand Great Little Big
Small Royal Imperial National International Universal Global Local Regional Federal Public
Private Free Independent United Allied Main Primary Supreme
""".split())

parts = set()
for cat in ("npc_corporations", "factions", "races", "bloodlines", "ancestries", "schools", "dungeons", "skins"):
    for name in glossary[cat]:
        for word in re.findall(r"[A-Za-z][A-Za-z'\-]{2,}", name):
            w = word.strip("'-")
            if not w or len(w) < 4:
                continue
            if not w[0].isupper():
                continue
            if w in GENERIC_WORDS:
                continue
            parts.add(w)
            if w.endswith("'s") and len(w) > 5:
                stem = w[:-2]
                if stem not in GENERIC_WORDS:
                    parts.add(stem)

for name in glossary["npc_characters"]:
    for word in re.findall(r"[A-Za-z][A-Za-z'\-]{2,}", name):
        w = word.strip("'-")
        if len(w) >= 4 and w[0].isupper() and w not in GENERIC_WORDS:
            parts.add(w)
            if w.endswith("'s") and len(w) > 5:
                parts.add(w[:-2])

# Well-known EVE proper nouns / abbreviations that should never be translated.
parts.update([
    "Kaalakiota", "Wiyrkomi", "Ishukone", "Sukuuvestaa", "Nugoeihuvi", "Hyasyoda",
    "Lai Dai", "CBD", "Topa", "Perkone", "Quafe", "Aura", "Thera", "Jita", "Amarr",
    "Dodixie", "Rens", "Hek", "Perimeter", "CONCORD", "EDENCOM", "ORE", "InterBus",
    "Guristas", "Serpentis", "Sansha", "Triglavian", "Mordu", "Thukker", "Ammatar",
    "Khanid", "Intaki", "Syndicate", "Deepwater", "Quafe", "EVE", "New Eden",
    "Aura", "The Society", "Sisters of EVE", "Angel Cartel", "Blood Raider",
    "Rogue Drones", "Equilibrium of Mankind", "Khanid Kingdom", "Ammatar Mandate",
])
glossary["proper_parts"] = sorted(parts)
counts["proper_parts"] = len(parts)

for k, v in glossary.items():
    if k not in counts:
        counts[k] = len(v)
print("COUNTS:")
for k, v in counts.items():
    print("  %-20s %d" % (k, v))
print("TOTAL:", sum(counts.values()))

# Show suspicious short/common entries
all_names = set()
for v in glossary.values():
    all_names.update(v)
short = sorted(n for n in all_names if len(n) <= 5)
print("\nSHORT NAMES (<=5 chars), first 200:")
print(", ".join(short[:200]))
print("total short:", len(short))

with open(os.path.join(OUT, "glossary.json"), "w", encoding="utf-8") as f:
    json.dump(glossary, f, ensure_ascii=False, indent=0)
print("\nsaved", os.path.join(OUT, "glossary.json"))
