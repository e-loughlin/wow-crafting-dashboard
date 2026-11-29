import json
import re
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

VENDOR_ZONES = {
    "Qia": "Everlook, Winterspring",
    "Alexandra Bolero": "Stormwind City",
    "Brienna Starglow": "Feathermoon Stronghold, Feralas",
    "Lorelae Wintersong": "Nighthaven, Moonglade",
    "Darnall": "Moonglade",
    "Gorhak": "Orgrimmar",
    "Mishta": "Cenarion Hold, Silithus",
    "Dalria": "Astranaar, Ashenvale",
    "Keena": "Hammerfall, Arathi Highlands",
    "Kithas": "Kargath, Badlands",
    "Tilli Thistlefuzz": "Auberdine, Darkshore",
    "Vaean": "Southshore, Hillsbrad",
    "Valdaron": "Lakeshire, Redridge",
    "Stitch Pinwizzle": "Gadgetzan, Tanaris",
    "Super-Seller 680": "Desolace",
    "Dani'ill": "Bloodhoof Village, Mulgore",
    "Elynna": "Darnassus",
    "Sheri Zipstitch": "Undercity",
    "Danielle Zipstitch": "Duskwood",
    "Cowardly Crosby": "Booty Bay, Stranglethorn",
    "Outfitter Eric": "Ironforge",
    "Kania": "Cenarion Hold, Silithus",
    "Meilosh": "Timbermaw Hold, Felwood",
    "Lokhtos Darkbargainer": "Blackrock Depths",
    "Quartermaster Miranda Breechlock": "Light's Hope Chapel, EPL",
    "Shen'dralar Provisioner": "Dire Maul",
    "Wenna Silkbeard": "Wetlands",
    "Zixil": "Hillsbrad Foothills",
    "Mythrin'dir": "Darnassus",
    "Narkk": "Booty Bay",
    "Aisarra Nightmeadow": "Auberdine, Darkshore",
    "Archmage Alvareaux": "Dalaran / Hillsbrad",
    "Micha Yance": "Hillsbrad Foothills",
    "Sutara Plainstalker": "Thunder Bluff",
    "Vayn Moongaze": "The Crossroads, Barrens",
    "Pexmit": "Tavern in Silithus",
    "Rin'wosho": "Zandalar Tribe, Stranglethorn",
}

def clean_source(src: str) -> str:
    if not src or src.strip() == "" or src.strip() == "Trainer":
        return "Trainer (Major Cities)"
    src = src.strip()
    
    if src.startswith("Vendor:"):
        vendor_part = src[7:].strip()
        # Clean any '+1', etc.
        v_name = re.split(r'[\+\|•]', vendor_part)[0].strip()
        for k, zone in VENDOR_ZONES.items():
            if k.lower() in v_name.lower():
                return f"Vendor: {k} ({zone})"
        return f"Vendor: {v_name}"
    
    if src.startswith("Drop:"):
        # e.g. Drop: Bloodfeather Fury
        mob = src[5:].strip()
        mob = re.split(r'[\+\|•]', mob)[0].strip()
        return f"Drop: {mob}"
        
    if "Favor" in src:
        return f"Rep / Favor ({src})"
        
    if src.lower() == "world drop":
        return "World Drop"
        
    return src

def enrich_recipes():
    # 1. Tailoring
    tailor_raw_path = DATA_DIR / "stillsixty_tailoring_raw.json"
    tailor_path = DATA_DIR / "recipes_tailoring.json"
    
    raw_tailor = {}
    if tailor_raw_path.exists():
        with open(tailor_raw_path, "r", encoding="utf-8") as f:
            for item in json.load(f):
                raw_tailor[item["name"]] = item.get("source")
                
    with open(tailor_path, "r", encoding="utf-8") as f:
        tailor_recipes = json.load(f)
        
    for r in tailor_recipes:
        raw_s = raw_tailor.get(r["name"])
        r["source"] = clean_source(raw_s)
        
    with open(tailor_path, "w", encoding="utf-8") as f:
        json.dump(tailor_recipes, f, indent=2, ensure_ascii=False)
    print(f"Enriched {len(tailor_recipes)} tailoring recipes with source data.")

    # 2. Enchanting
    enchant_raw_path = DATA_DIR / "stillsixty_enchanting_raw.json"
    enchant_path = DATA_DIR / "recipes_enchanting.json"
    
    raw_enchant = {}
    if enchant_raw_path.exists():
        with open(enchant_raw_path, "r", encoding="utf-8") as f:
            for item in json.load(f):
                raw_enchant[item["name"]] = item.get("source")
                
    with open(enchant_path, "r", encoding="utf-8") as f:
        enchant_recipes = json.load(f)
        
    for r in enchant_recipes:
        raw_s = raw_enchant.get(r["name"])
        if not raw_s and r["name"] == "Enchant Bracer - Minor Health":
            raw_s = "Trainer"
        r["source"] = clean_source(raw_s)
        
    with open(enchant_path, "w", encoding="utf-8") as f:
        json.dump(enchant_recipes, f, indent=2, ensure_ascii=False)
    print(f"Enriched {len(enchant_recipes)} enchanting recipes with source data.")

if __name__ == "__main__":
    enrich_recipes()
