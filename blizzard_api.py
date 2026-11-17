import base64
import json
import logging
import os
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

logger = logging.getLogger("BlizzardAPI")

class BlizzardClient:
    def __init__(self, client_id: str = "", client_secret: str = "", region: str = "us", namespace: str = "dynamic-forever-us", ruleset_id: int = 2, house_id: int = 110):
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        self.region = region.lower().strip()
        self.namespace = namespace.strip()
        self.ruleset_id = ruleset_id
        self.house_id = house_id
        self.access_token: Optional[str] = None
        self.token_expiry: float = 0
        self.cache_file = os.path.join(os.path.dirname(__file__), "data", "blizzard_cache.json")
        self.config_file = os.path.join(os.path.dirname(__file__), "data", "config.json")
        self.load_config()

    def load_config(self) -> None:
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.client_id = data.get("client_id", self.client_id)
                    self.client_secret = data.get("client_secret", self.client_secret)
                    self.region = data.get("region", self.region)
                    self.namespace = data.get("namespace", self.namespace)
                    self.ruleset_id = int(data.get("ruleset_id", self.ruleset_id))
                    self.house_id = int(data.get("house_id", self.house_id))
            except Exception as e:
                logger.warning(f"Could not load config: {e}")

    def save_config(self, config_data: Dict[str, Any]) -> None:
        if config_data.get("client_id"):
            self.client_id = config_data["client_id"].strip()
        if config_data.get("client_secret"):
            self.client_secret = config_data["client_secret"].strip()
        if config_data.get("region"):
            self.region = config_data["region"].strip().lower()
        if config_data.get("namespace"):
            self.namespace = config_data["namespace"].strip()
        if "ruleset_id" in config_data and config_data["ruleset_id"] is not None:
            try:
                self.ruleset_id = int(config_data["ruleset_id"])
            except ValueError:
                pass
        if "house_id" in config_data and config_data["house_id"] is not None:
            try:
                self.house_id = int(config_data["house_id"])
            except ValueError:
                pass
        
        with open(self.config_file, "w", encoding="utf-8") as f:
            json.dump({
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "region": self.region,
                "namespace": self.namespace,
                "ruleset_id": self.ruleset_id,
                "house_id": self.house_id
            }, f, indent=2)

    def get_rulesets(self) -> List[Dict[str, Any]]:
        return [
            {"id": 2, "name": "Normal (PvE)", "description": "Standard PvE regional ruleset"},
            {"id": 1, "name": "PvP", "description": "Open world PvP ruleset"},
            {"id": 3, "name": "Roleplay (RP)", "description": "Roleplaying PvE ruleset"},
            {"id": 15, "name": "Roleplay PvP (RP-PvP)", "description": "Roleplaying PvP ruleset"}
        ]

    def get_ruleset_houses(self, ruleset_id: Optional[int] = None) -> List[Dict[str, Any]]:
        rid = ruleset_id if ruleset_id is not None else self.ruleset_id
        token = self.get_token()
        base_host = f"https://{self.region}.api.blizzard.com"
        headers = {
            "Authorization": f"Bearer {token}",
            "Battlenet-Namespace": self.namespace
        }
        url = f"{base_host}/data/wow/ruleset/{rid}/auctions/?namespace={self.namespace}&locale=en_US"
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                raw_houses = data.get("auctions", [])
                houses = []
                for h in raw_houses:
                    h_id = h.get("id")
                    h_name = h.get("name", "Auction House")
                    friendly = h_name
                    if h_id == 110:
                        friendly = "Alliance (East / Layer 1)"
                    elif h_id == 111:
                        friendly = "Alliance (West / Layer 2)"
                    elif h_id == 112:
                        friendly = "Alliance (Layer 3)"
                    elif h_id == 113:
                        friendly = "Horde (East / Layer 1)"
                    elif h_id == 114:
                        friendly = "Horde (West / Layer 2)"
                    elif h_id == 115:
                        friendly = "Horde (Layer 3)"
                    elif h_id == 116:
                        friendly = "Blackwater / Neutral (Booty Bay)"
                    elif h_id == 123:
                        friendly = "Alliance (Layer 3 / Alternate)"
                    elif h_id == 124:
                        friendly = "Horde (Layer 3 / Alternate)"

                    houses.append({
                        "id": h_id,
                        "raw_name": h_name,
                        "name": f"{h_name} - {friendly}" if friendly != h_name else h_name,
                        "friendly": friendly
                    })
                return houses
        except Exception as e:
            logger.warning(f"Could not fetch houses for ruleset {rid}: {e}")
            return [
                {"id": 110, "name": "Alliance Auction House - East / Layer 1 (110)", "friendly": "Alliance East (110)"},
                {"id": 111, "name": "Alliance Auction House - West / Layer 2 (111)", "friendly": "Alliance West (111)"},
                {"id": 113, "name": "Horde Auction House - East / Layer 1 (113)", "friendly": "Horde East (113)"},
                {"id": 114, "name": "Horde Auction House - West / Layer 2 (114)", "friendly": "Horde West (114)"},
                {"id": 116, "name": "Blackwater Neutral Auction House (116)", "friendly": "Blackwater (116)"}
            ]


    def get_token(self, force_refresh: bool = False) -> str:
        if not self.client_id or not self.client_secret:
            raise ValueError("Blizzard Client ID and Client Secret are required.")

        now = time.time()
        if not force_refresh and self.access_token and now < self.token_expiry:
            return self.access_token

        auth_url = "https://oauth.battle.net/token"
        credentials = f"{self.client_id}:{self.client_secret}".encode("utf-8")
        basic_auth = base64.b64encode(credentials).decode("utf-8")

        headers = {
            "Authorization": f"Basic {basic_auth}",
            "Content-Type": "application/x-www-form-urlencoded"
        }
        data = urllib.parse.urlencode({"grant_type": "client_credentials"}).encode("utf-8")

        req = urllib.request.Request(auth_url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                self.access_token = result["access_token"]
                self.token_expiry = now + result.get("expires_in", 86000) - 300
                return self.access_token
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Authentication failed: HTTP {e.code} - {err_body}")

    def fetch_auctions_raw(self, ruleset_id: Optional[int] = None, house_id: Optional[int] = None) -> Dict[str, Any]:
        """Fetch both general equipment auctions and trade commodities for WoW Forever."""
        rid = ruleset_id if ruleset_id is not None else self.ruleset_id
        hid = house_id if house_id is not None else self.house_id
        token = self.get_token()
        base_host = f"https://{self.region}.api.blizzard.com"
        headers = {
            "Authorization": f"Bearer {token}",
            "Battlenet-Namespace": self.namespace
        }

        all_auctions = []
        errors = []

        # 1. Fetch Commodities (Cloth, Dust, Essences, Shards, Trade Goods)
        com_url = f"{base_host}/data/wow/ruleset/{rid}/auctions/{hid}/commodities?namespace={self.namespace}&locale=en_US"
        try:
            logger.info(f"Fetching commodities from: {com_url}")
            req = urllib.request.Request(com_url, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                com_aucs = data.get("auctions", [])
                all_auctions.extend(com_aucs)
                logger.info(f"Loaded {len(com_aucs)} commodity listings from House {hid}.")
        except Exception as e:
            logger.warning(f"Could not fetch commodities: {e}")
            errors.append(f"Commodities: {e}")

        # 2. Fetch General Auctions (Armor, Weapons, Bags, Wands, Gear)
        gen_urls = [
            f"{base_host}/data/wow/ruleset/{rid}/auctions/{hid}?namespace={self.namespace}&locale=en_US",
            f"{base_host}/data/wow/connected-realm/{rid}/auctions?namespace={self.namespace}&locale=en_US"
        ]
        for url in gen_urls:
            try:
                logger.info(f"Fetching general auctions from: {url}")
                req = urllib.request.Request(url, headers=headers, method="GET")
                with urllib.request.urlopen(req, timeout=45) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    gen_aucs = data.get("auctions", [])
                    all_auctions.extend(gen_aucs)
                    logger.info(f"Loaded {len(gen_aucs)} general auction listings from House {hid}.")
                    break
            except Exception as e:
                logger.warning(f"Error fetching from {url}: {e}")
                errors.append(str(e))

        if not all_auctions:
            raise RuntimeError(f"Could not fetch auctions from Blizzard API. Errors: {'; '.join(errors)}")

        logger.info(f"Total combined auctions loaded for House {hid}: {len(all_auctions)}")
        return {"auctions": all_auctions}

    def compare_clusters(self, ruleset_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Quickly compares the 4 major faction & server clusters for auto-detection."""
        rid = ruleset_id if ruleset_id is not None else self.ruleset_id
        token = self.get_token()
        base_host = f"https://{self.region}.api.blizzard.com"
        headers = {
            "Authorization": f"Bearer {token}",
            "Battlenet-Namespace": self.namespace
        }

        target_houses = [
            {"id": 111, "name": "Alliance - US West (House 111)", "faction": "Alliance", "layer": "West (Layer 2)"},
            {"id": 110, "name": "Alliance - US East (House 110)", "faction": "Alliance", "layer": "East (Layer 1)"},
            {"id": 114, "name": "Horde - US West (House 114)", "faction": "Horde", "layer": "West (Layer 2)"},
            {"id": 113, "name": "Horde - US East (House 113)", "faction": "Horde", "layer": "East (Layer 1)"},
        ]

        benchmark_items = {
            14342: "mooncloth",
            2589: "linen_cloth",
            4306: "silk_cloth",
            10940: "strange_dust"
        }

        results = []
        for h in target_houses:
            hid = h["id"]
            u = f"{base_host}/data/wow/ruleset/{rid}/auctions/{hid}/commodities?namespace={self.namespace}&locale=en_US"
            row = {
                "house_id": hid,
                "name": h["name"],
                "faction": h["faction"],
                "layer": h["layer"],
                "mooncloth_copper": None,
                "linen_cloth_copper": None,
                "silk_cloth_copper": None,
                "strange_dust_copper": None,
                "total_commodities": 0
            }
            try:
                req = urllib.request.Request(u, headers=headers)
                with urllib.request.urlopen(req, timeout=12) as resp:
                    d = json.loads(resp.read().decode("utf-8"))
                    aucs = d.get("auctions", [])
                    row["total_commodities"] = len(aucs)
                    item_mins: Dict[str, int] = {}
                    for a in aucs:
                        i_id = a.get("item", {}).get("id")
                        if i_id in benchmark_items:
                            key = benchmark_items[i_id]
                            price = a.get("unit_price", 0)
                            if key not in item_mins or price < item_mins[key]:
                                item_mins[key] = price
                    
                    row["mooncloth_copper"] = item_mins.get("mooncloth")
                    row["linen_cloth_copper"] = item_mins.get("linen_cloth")
                    row["silk_cloth_copper"] = item_mins.get("silk_cloth")
                    row["strange_dust_copper"] = item_mins.get("strange_dust")
            except Exception as e:
                logger.warning(f"Cluster compare failed for house {hid}: {e}")
            results.append(row)
        return results

    def process_auctions(self, raw_data: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
        """Processes raw Blizzard auction array into item summary dictionary."""
        auctions = raw_data.get("auctions", [])
        if not auctions and "items" in raw_data:
            auctions = raw_data["items"]

        item_prices: Dict[int, List[int]] = {}
        item_quantities: Dict[int, int] = {}

        for auc in auctions:
            item_id = None
            if "item" in auc and isinstance(auc["item"], dict):
                item_id = auc["item"].get("id")
            elif "item_id" in auc:
                item_id = auc["item_id"]

            if not item_id:
                continue

            # In commodities: unit_price; in general auctions: buyout / quantity
            quantity = auc.get("quantity", 1)
            unit_price = None

            if "unit_price" in auc and auc["unit_price"] > 0:
                unit_price = auc["unit_price"]
            elif "buyout" in auc and auc["buyout"] > 0:
                unit_price = int(auc["buyout"] / max(1, quantity))

            if unit_price and unit_price > 0:
                if item_id not in item_prices:
                    item_prices[item_id] = []
                    item_quantities[item_id] = 0
                item_prices[item_id].extend([unit_price] * min(quantity, 50)) # cap weight
                item_quantities[item_id] += quantity

        summary: Dict[int, Dict[str, Any]] = {}
        for item_id, prices in item_prices.items():
            prices.sort()
            min_price = prices[0]
            med_price = int(statistics.median(prices))
            # 20th percentile conservative market price
            cutoff = max(1, int(len(prices) * 0.2))
            market_price = int(statistics.mean(prices[:cutoff]))

            summary[item_id] = {
                "item_id": item_id,
                "min_buyout": min_price,
                "median_buyout": med_price,
                "market_price": market_price,
                "quantity": item_quantities.get(item_id, 0),
                "samples": len(prices)
            }

        # Cache results locally
        try:
            with open(self.cache_file, "w", encoding="utf-8") as f:
                json.dump({
                    "timestamp": time.time(),
                    "total_items": len(summary),
                    "items": summary
                }, f)
        except Exception as e:
            logger.warning(f"Failed to cache auctions: {e}")

        return summary
