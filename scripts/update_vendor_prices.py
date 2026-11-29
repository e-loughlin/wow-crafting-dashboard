import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

def update_tailoring_vendor_prices():
    tailor_raw_path = DATA_DIR / "stillsixty_tailoring_raw.json"
    tailor_path = DATA_DIR / "recipes_tailoring.json"

    with open(tailor_raw_path, "r", encoding="utf-8") as f:
        raw_tailor = json.load(f)
    raw_map = {r["name"]: r.get("made") for r in raw_tailor if r.get("made")}

    with open(tailor_path, "r", encoding="utf-8") as f:
        recipes = json.load(f)

    updated_count = 0
    for r in recipes:
        item_id = raw_map.get(r["name"])
        if not item_id:
            continue

        url = f"https://www.wowhead.com/classic/item={item_id}&xml"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            content = urllib.request.urlopen(req, timeout=5).read()
            root = ET.fromstring(content)
            item = root.find("item")
            if item is None:
                continue

            # Sell price from jsonEquip or json
            je = item.find("jsonEquip")
            je_text = je.text if je is not None else ""
            m_sp = re.search(r'"sellprice":(\d+)', je_text)
            
            # Also check json tag if not in jsonEquip
            if not m_sp:
                j_tag = item.find("json")
                j_text = j_tag.text if j_tag is not None else ""
                m_sp = re.search(r'"sellprice":(\d+)', j_text)

            sellprice = int(m_sp.group(1)) if m_sp else 0

            # Level (iLvl)
            lvl_el = item.find("level")
            ilvl = int(lvl_el.text) if lvl_el is not None else r.get("ilvl", 0)

            old_sp = r.get("vendor_price", 0)
            old_ilvl = r.get("ilvl", 0)

            if sellprice > 0:
                r["vendor_price"] = sellprice
            if ilvl > 0:
                r["ilvl"] = ilvl

            if sellprice != old_sp or ilvl != old_ilvl:
                updated_count += 1
                print(f"[Updated] {r['name']} (ID {item_id}): vendor_price {old_sp} -> {r['vendor_price']}c, ilvl {old_ilvl} -> {r['ilvl']}")

            time.sleep(0.05) # Be gentle to Wowhead
        except Exception as e:
            print(f"[Error] {r['name']} (ID {item_id}): {e}")

    with open(tailor_path, "w", encoding="utf-8") as f:
        json.dump(recipes, f, indent=2, ensure_ascii=False)

    print(f"\nCompleted: {updated_count}/{len(recipes)} recipes updated with authentic Wowhead Classic data.")

if __name__ == "__main__":
    update_tailoring_vendor_prices()
