import json
import os
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOSS = os.path.join(BASE, "work", "glossary.json")
OUT = os.path.join(BASE, "work", "common_parts.json")
WORDS = os.path.join(BASE, "work", "google-10000-english.txt")
URL = ("https://raw.githubusercontent.com/first20hours/"
       "google-10000-english/master/google-10000-english-no-swears.txt")

if not os.path.exists(WORDS):
    print("downloading wordlist...")
    with urllib.request.urlopen(URL, timeout=60) as r:
        data = r.read().decode("utf-8")
    with open(WORDS, "w", encoding="utf-8") as f:
        f.write(data)
    print("saved", WORDS, len(data), "bytes")
else:
    print("wordlist already present")

common = set(w.strip().lower() for w in open(WORDS, encoding="utf-8") if w.strip())
print("common words:", len(common))

glossary = json.load(open(GLOSS, encoding="utf-8"))
parts = glossary.get("proper_parts", [])
print("proper_parts:", len(parts))

excluded = sorted(p for p in parts if " " not in p and p.lower() in common)
kept = sorted(p for p in parts if " " not in p and p.lower() not in common)

print("excluded single-word parts:", len(excluded))
print("examples excluded:", excluded[:40])
print()
print("sample kept:", kept[:40])

# Sanity checks for known entities.
for w in ("Amarr", "Jita", "Kaalakiota", "Caldari", "Guristas", "Mordu",
          "Capsuleer", "CONCORD", "EDENCOM", "Khanid", "Intaki"):
    status = "EXCLUDED" if w in excluded else ("kept" if w in parts else "not-a-part")
    print("%-12s %s" % (w, status))

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(excluded, f, ensure_ascii=False, indent=0)
print()
print("saved", OUT)
