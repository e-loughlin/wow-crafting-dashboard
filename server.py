import json
import logging
import os
import sys
import urllib.parse
from http.server import HTTPServer, SimpleHTTPRequestHandler
from typing import Any, Dict

from blizzard_api import BlizzardClient
from engine import CraftingEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("WoWDashboardServer")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "web")
DATA_DIR = os.path.join(BASE_DIR, "data")

engine = CraftingEngine(DATA_DIR)
blizzard_client = BlizzardClient()

class DashboardRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=WEB_DIR, **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/"):
            self.handle_api_get(path, urllib.parse.parse_qs(parsed.query))
        else:
            super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/"):
            content_length = int(self.headers.get("Content-Length", 0))
            post_body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
            try:
                payload = json.loads(post_body) if post_body.strip() else {}
            except Exception:
                payload = {}
            self.handle_api_post(path, payload)
        else:
            self.send_error(404, "Not Found")

    def send_json(self, data: Any, status: int = 200):
        body = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)


    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def handle_api_get(self, path: str, query: Dict[str, Any]):
        if path == "/api/status":
            self.send_json({
                "status": "online",
                "tailoring_recipes_count": len(engine.tailoring_recipes),
                "enchanting_recipes_count": len(engine.enchanting_recipes),
                "tracked_items_count": len(engine.prices),
                "blizzard_configured": bool(blizzard_client.client_id and blizzard_client.client_secret)
            })
        elif path == "/api/config":
            self.send_json({
                "client_id": blizzard_client.client_id,
                "has_secret": bool(blizzard_client.client_secret),
                "region": blizzard_client.region,
                "namespace": blizzard_client.namespace,
                "ruleset_id": blizzard_client.ruleset_id,
                "house_id": blizzard_client.house_id
            })
        elif path == "/api/prices":
            self.send_json({
                "items": engine.prices
            })
        elif path == "/api/shuffles":
            max_skill = int(query.get("max_skill", [300])[0])
            shuffles = engine.get_disenchant_shuffles(max_skill=max_skill)
            self.send_json({
                "count": len(shuffles),
                "shuffles": shuffles
            })
        elif path == "/api/catalog":
            ah_cut = float(query.get("ah_cut", [0.05])[0])
            catalog = engine.get_crafting_catalog(ah_cut=ah_cut)
            self.send_json({
                "count": len(catalog),
                "items": catalog
            })
        elif path == "/api/blizzard/rulesets":
            self.send_json({
                "rulesets": blizzard_client.get_rulesets()
            })
        elif path == "/api/blizzard/houses":
            raw_rid = query.get("ruleset_id", [None])[0]
            ruleset_id = None
            if raw_rid:
                try:
                    ruleset_id = int(raw_rid)
                except ValueError:
                    ruleset_id = None
            houses = blizzard_client.get_ruleset_houses(ruleset_id)
            self.send_json({
                "ruleset_id": ruleset_id or blizzard_client.ruleset_id,
                "houses": houses
            })
        elif path == "/api/blizzard/compare-clusters":
            raw_rid = query.get("ruleset_id", [None])[0]
            ruleset_id = None
            if raw_rid:
                try:
                    ruleset_id = int(raw_rid)
                except ValueError:
                    ruleset_id = None
            comparison = blizzard_client.compare_clusters(ruleset_id)
            self.send_json({
                "ruleset_id": ruleset_id or blizzard_client.ruleset_id,
                "clusters": comparison
            })
        else:
            self.send_json({"error": "Endpoint not found"}, status=404)

    def handle_api_post(self, path: str, payload: Dict[str, Any]):
        if path == "/api/config":
            blizzard_client.save_config(payload)
            self.send_json({"success": True, "message": "Configuration saved"})
        elif path == "/api/blizzard/sync":
            try:
                if payload:
                    blizzard_client.save_config(payload)
                ruleset_id = int(payload.get("ruleset_id") or blizzard_client.ruleset_id)
                house_id = int(payload.get("house_id") or blizzard_client.house_id)
                logger.info(f"Executing sync for ruleset {ruleset_id}, house {house_id}")
                raw_auctions = blizzard_client.fetch_auctions_raw(ruleset_id=ruleset_id, house_id=house_id)
                summary = blizzard_client.process_auctions(raw_auctions)
                sync_report = engine.apply_blizzard_prices(summary)
                self.send_json({
                    "success": True,
                    "ruleset_id": ruleset_id,
                    "house_id": house_id,
                    "updated_count": sync_report["updated_count"],
                    "updated_items_count": sync_report["updated_count"],
                    "updated_items": sync_report["updated_items"],
                    "vendor_items": sync_report["vendor_items"],
                    "unlisted_items": sync_report["unlisted_items"],
                    "total_ah_items": len(summary),
                    "message": f"Successfully synced with Blizzard API! Updated {sync_report['updated_count']} market prices with live commodities and auctions."
                })
            except Exception as e:
                logger.error(f"Blizzard sync failed: {e}", exc_info=True)
                self.send_json({
                    "success": False,
                    "error": str(e),
                    "message": f"Blizzard API sync failed: {str(e)}"
                }, status=500)
        elif path == "/api/prices/update":
            item_name = payload.get("item")
            price_copper = payload.get("price")
            if item_name and price_copper is not None:
                engine.set_price(item_name, int(price_copper))
                self.send_json({"success": True, "item": item_name, "price": price_copper})
            else:
                self.send_json({"error": "Missing item or price"}, status=400)
        elif path == "/api/prices/reset":
            custom_price_path = os.path.join(DATA_DIR, "custom_prices.json")
            if os.path.exists(custom_price_path):
                os.remove(custom_price_path)
            engine.load_all_data()
            self.send_json({"success": True, "message": "Prices reset to default dataset."})
        elif path == "/api/optimize":
            tailor_start = int(payload.get("tailor_start", 1))
            tailor_target = int(payload.get("tailor_target", 300))
            enchant_start = int(payload.get("enchant_start", 1))
            enchant_target = int(payload.get("enchant_target", 300))
            policy = payload.get("policy", "balanced_profit")
            ah_cut = float(payload.get("ah_cut", 0.05))
            excluded_recipes = payload.get("excluded_recipes", [])
            recipe_overrides = payload.get("recipe_overrides", {})

            result = engine.optimize_dual_leveling(
                tailor_start=tailor_start,
                tailor_target=tailor_target,
                enchant_start=enchant_start,
                enchant_target=enchant_target,
                policy=policy,
                ah_cut=ah_cut,
                excluded_recipes=excluded_recipes,
                recipe_overrides=recipe_overrides
            )
            self.send_json(result)
        elif path == "/api/upload_lua":
            text_content = payload.get("content", "")
            # Simple regex parser to extract item price associations from Auctionator / TSM SavedVariables
            import re
            extracted = 0
            for line in text_content.splitlines():
                # Matches patterns like ["Item Name"] = 1234 or [itemId] = 1234
                m = re.search(r'\["([^"]+)"\]\s*=\s*(\d+)', line)
                if m:
                    iname, price_val = m.group(1), int(m.group(2))
                    if iname in engine.prices:
                        engine.set_price(iname, price_val)
                        extracted += 1
            self.send_json({"success": True, "extracted_items": extracted})
        else:
            self.send_json({"error": "Endpoint not found"}, status=404)

def run_server(port: int = 8000):
    server_address = ("127.0.0.1", port)
    httpd = HTTPServer(server_address, DashboardRequestHandler)
    print(f"===============================================================")
    print(f" WoW Forever Tailoring & Enchanting Optimization Dashboard")
    print(f" Running at: http://127.0.0.1:{port}")
    print(f"===============================================================")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
        httpd.server_close()

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    run_server(port)
