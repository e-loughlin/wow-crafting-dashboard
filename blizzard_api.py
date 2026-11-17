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
    def __init__(self, client_id: str = "", client_secret: str = "", region: str = "us", namespace: str = "dynamic-forever-us", ruleset_id: int = 1, house_id: int = 110):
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
                    self.ruleset_id = data.get("ruleset_id", self.ruleset_id)
                    self.house_id = data.get("house_id", self.house_id)
            except Exception as e:
                logger.warning(f"Could not load config: {e}")

    def save_config(self, config_data: Dict[str, Any]) -> None:
        self.client_id = config_data.get("client_id", self.client_id)
        self.client_secret = config_data.get("client_secret", self.client_secret)
        self.region = config_data.get("region", self.region)
        self.namespace = config_data.get("namespace", self.namespace)
        if "ruleset_id" in config_data:
            self.ruleset_id = int(config_data["ruleset_id"])
        if "house_id" in config_data:
            self.house_id = int(config_data["house_id"])
        
        with open(self.config_file, "w", encoding="utf-8") as f:
            json.dump({
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "region": self.region,
                "namespace": self.namespace,
                "ruleset_id": self.ruleset_id,
                "house_id": self.house_id
            }, f, indent=2)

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

    def fetch_auctions_raw(self) -> Dict[str, Any]:
        """Fetch auction data for WoW Forever ruleset/house or standard realm."""
        token = self.get_token()
        base_host = f"https://{self.region}.api.blizzard.com"
        headers = {
            "Authorization": f"Bearer {token}",
            "Battlenet-Namespace": self.namespace
        }

        # Try ruleset endpoint first
        candidate_urls = [
            f"{base_host}/data/wow/ruleset/{self.ruleset_id}/auctions/{self.house_id}?namespace={self.namespace}&locale=en_US",
            f"{base_host}/data/wow/ruleset/{self.ruleset_id}/auctions/?namespace={self.namespace}&locale=en_US",
            f"{base_host}/data/wow/connected-realm/{self.ruleset_id}/auctions?namespace={self.namespace}&locale=en_US",
            f"{base_host}/data/wow/auctions/commodities?namespace={self.namespace}&locale=en_US"
        ]

        last_error = None
        for url in candidate_urls:
            try:
                logger.info(f"Attempting auction fetch from: {url}")
                req = urllib.request.Request(url, headers=headers, method="GET")
                with urllib.request.urlopen(req, timeout=45) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    # If this is the ruleset auction index returning house references, follow first house
                    if "auctions" in data and isinstance(data["auctions"], dict) and "href" in data["auctions"]:
                        house_href = data["auctions"]["href"]
                        req_house = urllib.request.Request(house_href, headers=headers, method="GET")
                        with urllib.request.urlopen(req_house, timeout=45) as house_resp:
                            return json.loads(house_resp.read().decode("utf-8"))
                    return data
            except urllib.error.HTTPError as e:
                err_text = e.read().decode("utf-8", errors="ignore")
                last_error = f"HTTP {e.code} on {url}: {err_text}"
                logger.warning(last_error)
            except Exception as e:
                last_error = str(e)
                logger.warning(f"Error fetching from {url}: {e}")

        raise RuntimeError(f"Could not fetch auctions from Blizzard API. Last error: {last_error}")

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
