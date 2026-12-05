import json
import os
import math
from typing import Any, Dict, List, Optional, Tuple, Set

class CraftingEngine:
    def __init__(self, data_dir: Optional[str] = None):
        if not data_dir:
            data_dir = os.path.join(os.path.dirname(__file__), "data")
        self.data_dir = data_dir
        
        self.tailoring_recipes: List[Dict[str, Any]] = []
        self.enchanting_recipes: List[Dict[str, Any]] = []
        self.disenchant_tables: Dict[str, Any] = {}
        self.prices: Dict[str, Dict[str, Any]] = {}
        
        self.load_all_data()

    def load_all_data(self) -> None:
        tailor_path = os.path.join(self.data_dir, "recipes_tailoring.json")
        enchant_path = os.path.join(self.data_dir, "recipes_enchanting.json")
        de_path = os.path.join(self.data_dir, "disenchant_tables.json")
        price_path = os.path.join(self.data_dir, "default_prices.json")
        custom_price_path = os.path.join(self.data_dir, "custom_prices.json")

        if os.path.exists(tailor_path):
            with open(tailor_path, "r", encoding="utf-8") as f:
                self.tailoring_recipes = json.load(f)

        if os.path.exists(enchant_path):
            with open(enchant_path, "r", encoding="utf-8") as f:
                self.enchanting_recipes = json.load(f)

        if os.path.exists(de_path):
            with open(de_path, "r", encoding="utf-8") as f:
                self.disenchant_tables = json.load(f)

        if os.path.exists(price_path):
            with open(price_path, "r", encoding="utf-8") as f:
                pdata = json.load(f)
                self.prices = pdata.get("items", {})

        # Overlay custom user overrides or blizzard synced prices
        if os.path.exists(custom_price_path):
            try:
                with open(custom_price_path, "r", encoding="utf-8") as f:
                    custom = json.load(f)
                    for k, v in custom.items():
                        if k in self.prices:
                            self.prices[k]["price"] = v.get("price", self.prices[k]["price"])
                            if "quantity" in v:
                                self.prices[k]["quantity"] = v["quantity"]
                        else:
                            self.prices[k] = v
            except Exception:
                pass

    @staticmethod
    def format_money_simple(copper: int) -> str:
        if copper <= 0:
            return "0c"
        g = copper // 10000
        s = (copper % 10000) // 100
        c = copper % 100
        parts = []
        if g > 0: parts.append(f"{g}g")
        if s > 0 or g > 0: parts.append(f"{s}s")
        if c > 0 or not parts: parts.append(f"{c}c")
        return " ".join(parts)

    def get_price(self, item_name: str) -> int:
        """Returns price in copper for a given item name."""
        if item_name in self.prices:
            return self.prices[item_name].get("price", 0)
        return 0

    def is_vendor(self, item_name: str) -> bool:
        """Returns True if the item is known to be purchased from trade vendors."""
        if item_name in self.prices:
            return bool(self.prices[item_name].get("is_vendor", False))
        vendor_keywords = ["Thread", "Dye", "Wood", "Vial", "Flint", "Salt", "Rod"]
        return any(kw in item_name for kw in vendor_keywords)

    @staticmethod
    def _consolidate_plan_steps(steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not steps:
            return []
        import copy
        consolidated = []
        curr = copy.deepcopy(steps[0])
        for s in steps[1:]:
            if s["recipe_name"] == curr["recipe_name"] and s.get("action") == curr.get("action"):
                curr["to_skill"] = s["to_skill"]
                curr["crafts"] += s["crafts"]
                curr["total_copper"] = curr.get("total_copper", 0) + s.get("total_copper", 0)
                if "extra_copper" in curr:
                    curr["extra_copper"] += s.get("extra_copper", 0)
                if "ah_revenue" in curr:
                    curr["ah_revenue"] += s.get("ah_revenue", 0)

                # Merge bought_from_vendor_or_ah
                cloth_to_bolt = {
                    "Linen Cloth": ("Bolt of Linen Cloth", 2),
                    "Wool Cloth": ("Bolt of Woolen Cloth", 3),
                    "Silk Cloth": ("Bolt of Silk Cloth", 4),
                    "Mageweave Cloth": ("Bolt of Mageweave", 5),
                    "Runecloth": ("Bolt of Runecloth", 5)
                }
                b_map = {b["item"]: b for b in curr.get("bought_from_vendor_or_ah", [])}
                for b in s.get("bought_from_vendor_or_ah", []):
                    it = b["item"]
                    if it in b_map:
                        b_map[it]["count"] += b["count"]
                        b_map[it]["cost"] += b["cost"]
                    else:
                        b_map[it] = copy.deepcopy(b)
                for it, b_entry in b_map.items():
                    if it in cloth_to_bolt:
                        b_name, mult = cloth_to_bolt[it]
                        b_count = b_entry["count"] // mult
                        b_entry["note"] = f"Crafts {b_count}x {b_name}"
                curr["bought_from_vendor_or_ah"] = list(b_map.values())

                # Merge consumed_from_inventory
                c_map = {c["item"]: c for c in curr.get("consumed_from_inventory", [])}
                for c in s.get("consumed_from_inventory", []):
                    it = c["item"]
                    if it in c_map:
                        c_map[it]["count"] += c["count"]
                    else:
                        c_map[it] = copy.deepcopy(c)
                curr["consumed_from_inventory"] = list(c_map.values())

                # Merge consumed_from_pool
                p_map = {p["item"]: p for p in curr.get("consumed_from_pool", [])}
                for p in s.get("consumed_from_pool", []):
                    it = p["item"]
                    if it in p_map:
                        p_map[it]["count"] = round(p_map[it]["count"] + p["count"], 1)
                    else:
                        p_map[it] = copy.deepcopy(p)
                curr["consumed_from_pool"] = list(p_map.values())

                # Merge financials
                curr["estimated_earnings"] = curr.get("estimated_earnings", 0) + s.get("estimated_earnings", 0)
                stage_cost = curr.get("total_copper", curr.get("extra_copper", 0))
                curr["net_copper"] = curr["estimated_earnings"] - stage_cost

                # Merge vendor baseline
                curr["tot_vendor"] = curr.get("tot_vendor", 0) + s.get("tot_vendor", 0)

                # Update notes and descriptions with merged counts
                e_type = curr.get("earnings_type", "")
                if e_type == "AH Sale":
                    curr["earnings_desc"] = f"Sell on AH for ~{CraftingEngine.format_money_simple(curr['estimated_earnings'])}"
                elif e_type == "Vendor Sale":
                    curr["earnings_desc"] = f"Vendor all {curr['crafts']}x for {CraftingEngine.format_money_simple(curr['estimated_earnings'])}"
                elif e_type == "Disenchant Value":
                    edv_tot = curr["estimated_earnings"]
                    tot_v = curr.get("tot_vendor", 0)
                    v_diff = edv_tot - tot_v
                    if tot_v > 0 and v_diff > 0:
                        curr["earnings_desc"] = f"Disenchant all {curr['crafts']}x for ~{CraftingEngine.format_money_simple(edv_tot)} in mats (vs Vendor: {CraftingEngine.format_money_simple(tot_v)}, +{CraftingEngine.format_money_simple(v_diff)} gain)"
                    else:
                        curr["earnings_desc"] = f"Disenchant all {curr['crafts']}x for ~{CraftingEngine.format_money_simple(edv_tot)} in enchanting materials"
                elif e_type == "Reagent Stash":
                    curr["earnings_desc"] = f"Stashed {curr['crafts']}x in bags for upcoming recipes"
                else:
                    curr["earnings_desc"] = curr.get("earnings_desc", "")

                if curr.get("action") == "Stash in Bags (Crafted Reagent)":
                    curr["note"] = f"Kept {curr['crafts']}x in bags for upcoming recipes"
                elif curr.get("action") == "Disenchant for Mats":
                    curr["note"] = f"Disenchant all {curr['crafts']}x for enchanting materials"
            else:
                consolidated.append(curr)
                curr = copy.deepcopy(s)
        consolidated.append(curr)
        return consolidated

    def set_price(self, item_name: str, price_copper: int) -> None:
        if item_name in self.prices:
            self.prices[item_name]["price"] = price_copper
        else:
            self.prices[item_name] = {"price": price_copper, "category": "Custom"}
        
        custom_price_path = os.path.join(self.data_dir, "custom_prices.json")
        with open(custom_price_path, "w", encoding="utf-8") as f:
            json.dump(self.prices, f, indent=2)

    def apply_blizzard_prices(self, blizz_summary: Dict[Any, Dict[str, Any]]) -> Dict[str, Any]:
        """Updates internal prices from Blizzard API item summary and returns detailed report."""
        updated_list = []
        vendor_list = []
        unlisted_list = []

        # Support both int and string keys for reliable lookup
        summary_map = {}
        for k, v in blizz_summary.items():
            try:
                summary_map[int(k)] = v
            except Exception:
                pass
            summary_map[str(k)] = v

        for name, item_data in self.prices.items():
            iid = item_data.get("id")
            old_price = item_data.get("price", 0)

            if item_data.get("is_vendor", False):
                vendor_list.append({
                    "name": name,
                    "id": iid,
                    "price": old_price,
                    "category": item_data.get("category", "Vendor Reagent"),
                    "note": "Fixed NPC merchant price"
                })
                continue

            if iid and (iid in summary_map):
                blizz_info = summary_map[iid]
                new_price = blizz_info.get("market_price") or blizz_info.get("min_buyout")
                if new_price and new_price > 0:
                    item_data["price"] = new_price
                    item_data["quantity"] = blizz_info.get("quantity", 0)
                    updated_list.append({
                        "name": name,
                        "id": iid,
                        "old_price": old_price,
                        "new_price": new_price,
                        "min_buyout": blizz_info.get("min_buyout", new_price),
                        "median_buyout": blizz_info.get("median_buyout", new_price),
                        "quantity": blizz_info.get("quantity", 0),
                        "category": item_data.get("category", "Market Item")
                    })
            else:
                unlisted_list.append({
                    "name": name,
                    "id": iid,
                    "current_price": old_price,
                    "category": item_data.get("category", "General"),
                    "note": "No active AH listings right now"
                })

        custom_price_path = os.path.join(self.data_dir, "custom_prices.json")
        with open(custom_price_path, "w", encoding="utf-8") as f:
            json.dump(self.prices, f, indent=2)

        return {
            "updated_count": len(updated_list),
            "updated_items": updated_list,
            "vendor_items": vendor_list,
            "unlisted_items": unlisted_list
        }

    def is_disenchantable(self, recipe: Dict[str, Any]) -> bool:
        """
        Returns True ONLY if a crafted item can actually be disenchanted in WoW Classic:
        - Must be Uncommon (green), Rare (blue), or Epic (purple)
        - Must have an item level > 0
        - Must be equippable armor/weapon gear (NOT Trade Goods, Bags, Shirts, Camps, etc.)
        - Must not be a cooldown reagent (e.g. Mooncloth)
        """
        if recipe.get("quality") not in ["uncommon", "rare", "epic"]:
            return False
        if recipe.get("ilvl", 0) <= 0:
            return False
        if recipe.get("is_cooldown") or recipe.get("cooldown_seconds", 0) > 0:
            return False
        non_de_slots = {"trade goods", "bag", "bags", "shirt", "shirts", "camp", "other", "consumable", "reagent", "general", ""}
        slot = (recipe.get("slot") or "").strip().lower()
        if slot in non_de_slots:
            return False
        return True

    def calculate_disenchant_value(self, ilvl: int, quality: str = "uncommon", item_type: str = "armor") -> Dict[str, Any]:
        """Calculates Expected Disenchant Value (EDV) and yields breakdown for an item."""
        if quality not in ["uncommon", "rare"] or ilvl <= 0:
            return {"edv": 0, "breakdown": []}

        table_key = f"{quality}_{item_type}"
        table = self.disenchant_tables.get(table_key, self.disenchant_tables.get("uncommon_armor", []))

        matching_tier = None
        for tier in table:
            if tier["min_ilvl"] <= ilvl <= tier["max_ilvl"]:
                matching_tier = tier
                break

        if not matching_tier:
            if ilvl < 5:
                matching_tier = table[0]
            else:
                matching_tier = table[-1]

        total_edv = 0.0
        breakdown = []

        for yield_rule in matching_tier.get("yields", []):
            reagent_name = yield_rule["item"]
            chance = yield_rule["chance"]
            avg_count = yield_rule["avg_count"]
            reagent_price = self.get_price(reagent_name)
            
            exp_count = chance * avg_count
            exp_val = exp_count * reagent_price
            total_edv += exp_val

            breakdown.append({
                "item": reagent_name,
                "chance": chance,
                "avg_count": avg_count,
                "expected_units": round(exp_count, 3),
                "unit_price": reagent_price,
                "expected_copper": int(exp_val)
            })

        return {
            "edv": int(total_edv),
            "breakdown": breakdown
        }

    def calculate_craft_cost(self, recipe: Dict[str, Any]) -> Tuple[int, List[Dict[str, Any]]]:
        """Calculates total craft cost in copper, expanding bolts to raw cloth if cheaper."""
        total_cost = 0
        reagents_breakdown = []

        BOLT_TO_CLOTH_MAP = {
            "Bolt of Linen Cloth": ("Linen Cloth", 2),
            "Bolt of Woolen Cloth": ("Wool Cloth", 3),
            "Bolt of Silk Cloth": ("Silk Cloth", 4),
            "Bolt of Mageweave": ("Mageweave Cloth", 5),
            "Bolt of Runecloth": ("Runecloth", 5),
        }

        for r in recipe.get("reagents", []):
            item_name = r["item"]
            count = r["count"]
            unit_price = self.get_price(item_name)
            
            # Special check: If reagent is a Bolt of Cloth, compare direct bolt price vs crafting from raw cloth
            if item_name in BOLT_TO_CLOTH_MAP:
                cloth_name, cloth_mult = BOLT_TO_CLOTH_MAP[item_name]
                cloth_price = self.get_price(cloth_name)
                raw_craft_price = cloth_price * cloth_mult
                if 0 < raw_craft_price < unit_price or unit_price == 0:
                    unit_price = raw_craft_price

            is_v = self.is_vendor(item_name)
            cost = count * unit_price
            total_cost += cost
            reagents_breakdown.append({
                "item": item_name,
                "count": count,
                "unit_price": unit_price,
                "total_copper": cost,
                "is_vendor": is_v,
                "source": "Vendor" if is_v else ("Crafted / AH" if item_name in BOLT_TO_CLOTH_MAP else "AH / Farm")
            })

        return total_cost, reagents_breakdown

    def calculate_enchant_cost(self, recipe: Dict[str, Any]) -> Tuple[int, List[Dict[str, Any]]]:
        """Calculates total craft cost in copper and reagent breakdown for an enchanting recipe."""
        total_cost = 0
        reagents_breakdown = []
        for r in recipe.get("reagents", []):
            item_name = r["item"]
            count = r["count"]
            unit_price = self.get_price(item_name)
            cost = count * unit_price
            total_cost += cost
            is_v = self.is_vendor(item_name)
            reagents_breakdown.append({
                "item": item_name,
                "count": count,
                "unit_price": unit_price,
                "total_copper": cost,
                "is_vendor": is_v,
                "source": "Vendor" if is_v else "AH / Disenchant"
            })
        return total_cost, reagents_breakdown

    def get_stage_alternatives(
        self,
        profession: str,
        from_skill: int,
        to_skill: int,
        current_recipe_name: str,
        excluded_recipes: Optional[Set[str]] = None,
        ah_cut: float = 0.05
    ) -> List[Dict[str, Any]]:
        """
        Finds all viable alternative recipes covering the given skill range [from_skill, to_skill],
        along with unit craft cost, source, crafts needed, and estimated net return.
        """
        excluded = excluded_recipes or set()
        pool = self.tailoring_recipes if profession.lower() == "tailoring" else self.enchanting_recipes
        alternatives = []

        for r in pool:
            r_name = r["name"]
            req = r.get("skill_req", 0)
            grey = r.get("grey", req + 30)
            if not (req <= from_skill < grey):
                continue
            if r.get("is_cooldown") or r.get("cooldown_seconds", 0) > 0 or r_name == "Mooncloth":
                continue
            prob_start = self.get_skillup_probability(r, from_skill)
            if prob_start <= 0.0:
                continue

            # Unit craft cost and reagents
            if profession.lower() == "tailoring":
                u_cost, r_breakdown = self.calculate_craft_cost(r)
                is_wand = False
            else:
                u_cost, r_breakdown = self.calculate_enchant_cost(r)
                is_wand = r.get("type") == "Crafted Item"

            capped_target = min(to_skill, grey)
            crafts_needed = self.calculate_crafts_for_range(r, from_skill, capped_target)
            total_craft_cost = u_cost * crafts_needed

            is_bolt = r_name.startswith("Bolt of ")
            is_green = self.is_disenchantable(r)
            cand_liq = self.get_liquidity_profile(r_name, r)

            if is_bolt:
                action = "Stash Reagents"
                est_salvage = self.get_price(r_name) * crafts_needed
                earnings_desc = "Stash in bags for upcoming recipes"
            elif is_green and profession.lower() == "tailoring":
                de_val = self.calculate_disenchant_value(r.get("ilvl", 0), r.get("quality", "common"), "armor")["edv"]
                v_unit = r.get("vendor_price", 0)
                if de_val > v_unit:
                    action = "Disenchant for Mats"
                    est_salvage = de_val * crafts_needed
                    earnings_desc = f"Disenchant for ~{self.format_money_simple(est_salvage)} in mats"
                elif v_unit > 0:
                    action = "Vendor"
                    est_salvage = v_unit * crafts_needed
                    earnings_desc = f"Vendor for {self.format_money_simple(est_salvage)} (Beats Disenchant)"
                else:
                    action = "Keep / Use"
                    est_salvage = 0
                    earnings_desc = "Personal gear / craft use"
            elif is_wand:
                action = "Sell Wand on AH"
                wand_unit = int(self.get_price(r_name) * (1.0 - ah_cut))
                est_salvage = wand_unit * crafts_needed
                earnings_desc = f"Sell on AH for ~{self.format_money_simple(est_salvage)}"
            elif cand_liq.get("can_rely_on_ah", False):
                action = "Sell on AH"
                ah_unit = int(self.get_price(r_name) * (1.0 - ah_cut))
                est_salvage = ah_unit * crafts_needed
                earnings_desc = f"Sell on AH for ~{self.format_money_simple(est_salvage)}"
            else:
                v_unit = r.get("vendor_price", 0)
                if v_unit > 0:
                    action = "Vendor"
                    est_salvage = v_unit * crafts_needed
                    earnings_desc = f"Vendor for {self.format_money_simple(est_salvage)}"
                else:
                    action = "Keep / Training"
                    est_salvage = 0
                    earnings_desc = "Personal gear / craft use"

            net_copper = est_salvage - total_craft_cost

            if from_skill < r.get("yellow", from_skill + 10):
                color = "orange"
            elif from_skill < r.get("green", from_skill + 10):
                color = "yellow"
            else:
                color = "green"

            alternatives.append({
                "recipe_name": r_name,
                "is_current": (r_name == current_recipe_name),
                "is_excluded": (r_name in excluded),
                "source": r.get("source", "Trainer (Major Cities)"),
                "quality": r.get("quality", "common"),
                "color": color,
                "skill_req": req,
                "orange": r.get("orange", req),
                "yellow": r.get("yellow", req + 10),
                "green": r.get("green", req + 20),
                "grey": grey,
                "greys_early": (grey < to_skill),
                "unit_craft_cost": u_cost,
                "reagents_per_craft": r_breakdown,
                "crafts_needed": crafts_needed,
                "total_cost": total_craft_cost,
                "action": action,
                "estimated_earnings": est_salvage,
                "earnings_desc": earnings_desc,
                "net_copper": net_copper,
                "prob_start": round(prob_start, 2)
            })

        alternatives.sort(key=lambda a: (
            not a["is_current"],
            a["is_excluded"],
            a["greys_early"],
            -a["net_copper"]
        ))
        return alternatives


    def get_liquidity_profile(self, item_name: str, recipe: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Calculates dynamic market liquidity from live Blizzard AH listing volumes and item characteristics:
        - Commodities (Cloth, Dust, Essences, Shards, Bolts): Liquid by design, consumed in bulk.
        - Bags & Wands: Persistent high alt/leveler demand. Liquid if active listings exist.
        - Crafted Armor (Belts, Robes, Boots, etc.): High risk of stale inventory.
          * Common/White: Virtually zero player AH demand. Realistic exit is 100% Vendor.
          * Uncommon/Green: Disenchant into liquid enchanting reagents, bypassing armor AH stagnation.
        """
        p_info = self.prices.get(item_name, {})
        qty = p_info.get("quantity", 0)
        is_vendor = p_info.get("is_vendor", False)

        slot = recipe.get("slot", "") if recipe else ""
        quality = recipe.get("quality", "common") if recipe else "common"
        recipe_type = recipe.get("type", "") if recipe else ""

        is_bag = slot.lower() in ["bag", "bags"] or "bag" in item_name.lower() or "pack" in item_name.lower() or "pouch" in item_name.lower()
        is_wand = (recipe_type == "Crafted Item" and "Wand" in item_name) or ("Wand" in item_name and slot == "Ranged")
        is_reagent = (
            slot.lower() == "trade goods"
            or item_name.startswith("Bolt of ")
            or ("cloth" in item_name.lower() and not is_bag and slot.lower() in ["", "trade goods"])
            or "Dust" in item_name
            or "Essence" in item_name
            or "Shard" in item_name
            or "Leather" in item_name
            or "Dye" in item_name
            or "Thread" in item_name
        )

        if is_vendor:
            return {
                "score": 100,
                "tier": "Vendor Guaranteed",
                "badge": "⚡ Vendor Fixed",
                "active_quantity": qty,
                "is_liquid_ah": False,
                "recommended_exit": "Vendor",
                "can_rely_on_ah": False
            }

        if is_reagent:
            tier = "High Liquidity" if qty >= 20 else ("Moderate Liquidity" if qty > 0 else "Low Liquidity")
            return {
                "score": 95 if qty >= 20 else 75,
                "tier": tier,
                "badge": f"⚡ High ({qty:,} active)" if qty >= 20 else (f"🌊 Moderate ({qty} active)" if qty > 0 else "⚠️ 0 Active"),
                "active_quantity": qty,
                "is_liquid_ah": qty > 0,
                "recommended_exit": "Sell on AH" if qty > 0 else "Stash in Bags",
                "can_rely_on_ah": qty > 0
            }

        if is_bag or is_wand:
            if qty >= 5:
                return {
                    "score": 90,
                    "tier": "High Liquidity",
                    "badge": f"⚡ High ({qty:,} active)",
                    "active_quantity": qty,
                    "is_liquid_ah": True,
                    "recommended_exit": "Sell on AH",
                    "can_rely_on_ah": True
                }
            elif qty > 0:
                return {
                    "score": 70,
                    "tier": "Moderate Liquidity",
                    "badge": f"🌊 Moderate ({qty} active)",
                    "active_quantity": qty,
                    "is_liquid_ah": True,
                    "recommended_exit": "Sell on AH",
                    "can_rely_on_ah": True
                }
            else:
                return {
                    "score": 40,
                    "tier": "Low Liquidity",
                    "badge": "⚠️ 0 Active Listings",
                    "active_quantity": 0,
                    "is_liquid_ah": False,
                    "recommended_exit": "Keep / Equip" if is_bag else "Vendor",
                    "can_rely_on_ah": False
                }

        # Crafted Armor / Wearable Gear (Belts, Robes, Boots, etc.)
        if quality == "common":
            return {
                "score": 15,
                "tier": "Illiquid (White Gear)",
                "badge": "🏷️ Vendor Only (White Gear)",
                "active_quantity": qty,
                "is_liquid_ah": False,
                "recommended_exit": "Vendor",
                "can_rely_on_ah": False
            }

        if quality in ["uncommon", "rare"]:
            if qty >= 20:
                return {
                    "score": 60,
                    "tier": "Moderate Liquidity",
                    "badge": f"🌊 Moderate ({qty} active)",
                    "active_quantity": qty,
                    "is_liquid_ah": True,
                    "recommended_exit": "Sell on AH",
                    "can_rely_on_ah": True
                }
            else:
                return {
                    "score": 30,
                    "tier": "Low AH Velocity",
                    "badge": f"🔮 Disenchant Safe ({qty} active AH)",
                    "active_quantity": qty,
                    "is_liquid_ah": False,
                    "recommended_exit": "Disenchant",
                    "can_rely_on_ah": False
                }

        return {
            "score": 50,
            "tier": "Standard",
            "badge": f"{qty} active",
            "active_quantity": qty,
            "is_liquid_ah": qty > 0,
            "recommended_exit": "Vendor",
            "can_rely_on_ah": False
        }

    def get_disenchant_shuffles(self, max_skill: int = 300) -> List[Dict[str, Any]]:
        """Finds all Tailoring recipes that can be disenchanted and calculates profitability."""
        shuffles = []

        for recipe in self.tailoring_recipes:
            if not self.is_disenchantable(recipe):
                continue
            if recipe.get("skill_req", 0) > max_skill:
                continue

            craft_cost, reagents = self.calculate_craft_cost(recipe)
            de_data = self.calculate_disenchant_value(recipe["ilvl"], recipe["quality"], "armor")
            edv = de_data["edv"]

            profit = edv - craft_cost
            roi = (profit / max(1, craft_cost)) * 100.0 if craft_cost > 0 else 0.0

            ah_price = self.get_price(recipe["name"])
            vendor_price = recipe.get("vendor_price", 0)
            deposit_24h = max(1, int(vendor_price * 0.30)) if vendor_price > 0 else 0

            best_action = "Disenchant"
            best_val = edv
            if ah_price * 0.95 > best_val:
                best_action = "Sell on AH"
                best_val = int(ah_price * 0.95)
            if vendor_price > best_val:
                best_action = "Vendor"
                best_val = vendor_price

            shuffles.append({
                "recipe_id": recipe["id"],
                "name": recipe["name"],
                "skill_req": recipe["skill_req"],
                "quality": recipe["quality"],
                "ilvl": recipe["ilvl"],
                "craft_cost": craft_cost,
                "edv": edv,
                "net_profit": profit,
                "roi_pct": round(roi, 1),
                "reagents": reagents,
                "de_breakdown": de_data["breakdown"],
                "ah_price": ah_price,
                "quantity": self.prices.get(recipe["name"], {}).get("quantity", 0),
                "vendor_price": vendor_price,
                "deposit_24h": deposit_24h,
                "best_action": best_action
            })

        shuffles.sort(key=lambda x: x["net_profit"], reverse=True)
        return shuffles

    def get_crafting_catalog(self, ah_cut: float = 0.05) -> List[Dict[str, Any]]:
        """
        Returns full economics for every recipe across Tailoring and Enchanting:
        - Cost to create (price to make)
        - Cost to buy on AH (lowest buyout)
        - Expected Disenchant Value (EDV)
        - Vendor sell price
        - Net profit / benefit to create then sell on AH
        - Net savings to craft vs. buy
        - Reagents needed with individual item prices
        """
        catalog = []
        all_recipes = [("Tailoring", r) for r in self.tailoring_recipes] + [("Enchanting", r) for r in self.enchanting_recipes]

        for prof, recipe in all_recipes:
            craft_cost, reagents = self.calculate_craft_cost(recipe)
            ah_buyout = self.get_price(recipe["name"])
            vendor_price = recipe.get("vendor_price", 0)
            deposit_12h = max(1, int(vendor_price * 0.15)) if vendor_price > 0 else 0
            deposit_24h = max(1, int(vendor_price * 0.30)) if vendor_price > 0 else 0
            deposit_48h = max(1, int(vendor_price * 0.60)) if vendor_price > 0 else 0

            is_green = self.is_disenchantable(recipe)
            de_data = self.calculate_disenchant_value(recipe.get("ilvl", 0), recipe.get("quality", "common"), "armor") if is_green else {"edv": 0, "breakdown": []}
            edv = de_data.get("edv", 0)

            net_ah_profit = int((ah_buyout * (1.0 - ah_cut)) - craft_cost) if ah_buyout > 0 else -craft_cost
            net_de_profit = int(edv - craft_cost) if edv > 0 else 0
            craft_vs_buy_savings = int(ah_buyout - craft_cost) if ah_buyout > 0 else 0

            liq = self.get_liquidity_profile(recipe["name"], recipe)

            # Determine best strategy recommendation
            recommendation = "Craft For Skill"
            if recipe.get("is_cooldown"):
                recommendation = f"Craft on Cooldown ({recipe.get('cooldown_desc', '4-day CD')})"
            elif net_ah_profit > 0 and net_ah_profit >= net_de_profit:
                if liq["can_rely_on_ah"]:
                    recommendation = "Craft & Sell on AH"
                elif is_green and net_de_profit > 0:
                    recommendation = "Low AH Velocity (Disenchant)"
                else:
                    recommendation = "Low AH Velocity (Vendor / Use)"
            elif net_de_profit > 0 and net_de_profit > net_ah_profit:
                recommendation = "Craft & Disenchant"
            elif ah_buyout > 0 and craft_cost < ah_buyout:
                recommendation = "Craft to Save Gold"
            elif ah_buyout > 0 and craft_cost > ah_buyout:
                recommendation = "Cheaper on AH (Buy)"

            roi_pct = round((net_ah_profit / max(1, craft_cost)) * 100.0, 1) if ah_buyout > 0 and craft_cost > 0 else 0.0

            catalog.append({
                "recipe_id": recipe.get("id"),
                "name": recipe["name"],
                "profession": prof,
                "skill_req": recipe["skill_req"],
                "orange": recipe.get("orange", recipe["skill_req"]),
                "yellow": recipe.get("yellow", recipe["skill_req"] + 15),
                "green": recipe.get("green", recipe["skill_req"] + 25),
                "grey": recipe.get("grey", recipe["skill_req"] + 35),
                "quality": recipe.get("quality", "common"),
                "slot": recipe.get("slot", recipe.get("type", "General")),
                "ilvl": recipe.get("ilvl", 0),
                "is_cooldown": recipe.get("is_cooldown", False),
                "cooldown_desc": recipe.get("cooldown_desc", ""),
                "reagents": reagents,
                "craft_cost": craft_cost,
                "ah_buyout": ah_buyout,
                "ah_quantity": self.prices.get(recipe["name"], {}).get("quantity", 0),
                "vendor_price": vendor_price,
                "deposit_12h": deposit_12h,
                "deposit_24h": deposit_24h,
                "deposit_48h": deposit_48h,
                "edv": edv,
                "de_breakdown": de_data.get("breakdown", []),
                "net_ah_profit": net_ah_profit,
                "net_de_profit": net_de_profit,
                "craft_vs_buy_savings": craft_vs_buy_savings,
                "roi_pct": roi_pct,
                "recommendation": recommendation,
                "liquidity": liq
            })

        catalog.sort(key=lambda x: max(x["net_ah_profit"], x["net_de_profit"]), reverse=True)
        return catalog

    def get_skillup_probability(self, recipe: Dict[str, Any], current_skill: int) -> float:
        """
        Returns the authentic World of Warcraft Classic skill-up probability (0.0 to 1.0):
        - Below orange: 0.0 (cannot craft / no skillup)
        - Orange (orange to yellow): 1.0 (100% guaranteed skill-up)
        - Yellow / Green (yellow to grey): (grey - current_skill) / (grey - yellow)
        - Grey (>= grey): 0.0 (trivial, 0% chance)
        """
        orange = recipe.get("orange", recipe.get("skill_req", 1))
        yellow = recipe.get("yellow", orange + 15)
        grey = recipe.get("grey", yellow + 30)

        if current_skill < orange or current_skill >= grey:
            return 0.0
        if current_skill < yellow:
            return 1.0  # Orange: 100% guaranteed skill-up
        
        # Authentic Classic WoW formula for Yellow & Green:
        return max(0.0, min(1.0, (grey - current_skill) / max(1, grey - yellow)))

    def calculate_crafts_for_range(self, recipe: Dict[str, Any], from_skill: int, to_skill: int) -> int:
        """
        Calculates total expected crafts required to progress from from_skill to to_skill.
        Sums 1 / p(s) point-by-point, capturing real-world probability decay as skill rises.
        """
        if to_skill <= from_skill:
            return 0
        total_crafts = 0.0
        for s in range(from_skill, to_skill):
            prob = self.get_skillup_probability(recipe, s)
            if prob <= 0.0:
                return 999999
            total_crafts += 1.0 / prob
        return int(math.ceil(total_crafts))

    def optimize_dual_leveling(
        self,
        tailor_start: int = 1,
        tailor_target: int = 300,
        enchant_start: int = 1,
        enchant_target: int = 300,
        policy: str = "balanced_profit",
        ah_cut: float = 0.05,
        excluded_recipes: Optional[List[str]] = None,
        recipe_overrides: Optional[Dict[str, str]] = None
    ) -> Dict[str, Any]:
        """
        Solves the dual-profession path with authentic WoW skill-up probabilities:
        1. Selects Tailoring craft progression strictly respecting orange/yellow/green/grey limits.
        2. Disenchants crafted greens into Enchanting dust/essence/shards.
        3. Uses those materials to power Enchanting progression strictly respecting grey limits.
        4. Calculates excess mats to sell or deficits to buy.
        """
        excluded_recipes_set = set(excluded_recipes or [])
        recipe_overrides = recipe_overrides or {}

        tailor_plan = []
        current_tailor = tailor_start
        total_tailor_cost = 0
        total_tailor_sales_revenue = 0
        tailored_greens = []
        shopping_tailoring: Dict[str, int] = {}

        # Intermediate crafted reagents inventory (Bolts, etc.)
        bolt_to_cloth = {
            "Bolt of Linen Cloth": ("Linen Cloth", 2, 70),
            "Bolt of Woolen Cloth": ("Wool Cloth", 3, 50),
            "Bolt of Silk Cloth": ("Silk Cloth", 4, 100),
            "Bolt of Mageweave": ("Mageweave Cloth", 5, 60),
            "Bolt of Runecloth": ("Runecloth", 5, 80)
        }
        reagent_inventory: Dict[str, int] = {}
        total_reagents_crafted: Dict[str, int] = {}
        total_reagents_consumed: Dict[str, int] = {}

        # 1. Tailoring Path Planner with Accrual & Intermediate Inventory
        while current_tailor < tailor_target:
            override_name = (
                recipe_overrides.get(f"tailor:{current_tailor}") or 
                recipe_overrides.get(str(current_tailor))
            )

            candidates = [
                r for r in self.tailoring_recipes
                if (r["name"] not in excluded_recipes_set or r["name"] == override_name)
                and not r.get("is_cooldown")
                and r.get("cooldown_seconds", 0) == 0
                and r["name"] != "Mooncloth"
                and r["skill_req"] <= current_tailor < r.get("grey", r["skill_req"] + 30)
            ]
            if not candidates:
                break

            scored_candidates = []
            orange_candidates = [
                r for r in candidates
                if self.get_skillup_probability(r, current_tailor) >= 1.0
            ]
            has_orange = len(orange_candidates) > 0
            has_orange_or_yellow = any(self.get_skillup_probability(r, current_tailor) >= 0.40 for r in candidates)

            for r in candidates:
                prob = self.get_skillup_probability(r, current_tailor)
                if prob <= 0.0 or current_tailor >= r.get("grey", 0):
                    continue

                # Strict Classic Rule: Never level on Green if Orange or Yellow recipes exist (unless explicitly overridden)!
                if prob < 0.40 and has_orange_or_yellow and r["name"] != override_name:
                    continue

                # Calculate marginal out-of-pocket cost per craft using current inventory
                marginal_cost = 0
                for rg in r.get("reagents", []):
                    rg_name = rg["item"]
                    rg_count = rg["count"]
                    avail = reagent_inventory.get(rg_name, 0)
                    from_inv = min(avail, rg_count)
                    deficit = rg_count - from_inv
                    if deficit > 0:
                        if rg_name in bolt_to_cloth:
                            raw_cloth, mult, _ = bolt_to_cloth[rg_name]
                            marginal_cost += (deficit * mult) * self.get_price(raw_cloth)
                        else:
                            marginal_cost += deficit * self.get_price(rg_name)

                is_green = self.is_disenchantable(r)
                edv = self.calculate_disenchant_value(r.get("ilvl", 0), r.get("quality", "common"), "armor")["edv"] if is_green else 0
                ah_val = int(self.get_price(r["name"]) * (1.0 - ah_cut))
                vendor_val = r.get("vendor_price", 0)

                is_bolt = r["name"] in bolt_to_cloth
                cand_liq = self.get_liquidity_profile(r["name"], r)

                # Realistic salvage value based on dynamic Blizzard AH liquidity:
                if is_bolt:
                    salvage_val = self.get_price(r["name"])
                elif cand_liq["can_rely_on_ah"]:
                    salvage_val = max(ah_val, edv, vendor_val)
                elif is_green:
                    salvage_val = max(edv, vendor_val)
                else:
                    salvage_val = vendor_val

                net_cost = marginal_cost - salvage_val

                expected_crafts_per_point = 1.0 / prob
                eff_cost_per_point = net_cost * expected_crafts_per_point

                # Intelligent upfront bolt crafting bonus:
                if is_bolt and prob >= 0.40:
                    target = bolt_to_cloth[r["name"]][2]
                    cur_b = reagent_inventory.get(r["name"], 0)
                    if cur_b < target:
                        eff_cost_per_point -= 4000
                    else:
                        eff_cost_per_point -= 1500

                # Strict Orange Priority: If guaranteed orange gear recipes exist, heavily penalize yellow gear RNG
                if has_orange and prob < 1.0 and not is_bolt:
                    eff_cost_per_point += 50000

                # Preference bonus for disenchantable greens to fuel Enchanting
                if policy in ["balanced_profit", "self_sustaining"] and is_green and prob >= 0.50:
                    eff_cost_per_point -= 300

                # Heavily penalize leveling recipes that require rare mob drops/gems/pearls/elixirs instead of standard cloth + vendor reagents:
                rare_mats = [
                    "Mooncloth", "Morrowgrain", "Purple Lotus", "Golden Sansam", "Mountain Silversage", "Black Lotus",
                    "Dreamfoil", "Icecap", "Spider's Silk", "Ironweb Spider Silk", "Iridescent Pearl", "Shadowgem", "Jade", 
                    "Fire Oil", "Elixir of Lesser Agility", "Golden Pearl", "Black Pearl", 
                    "Elixir of Wisdom", "Elemental Earth", "Elemental Fire", "Heart of Fire", 
                    "Globe of Water", "Breath of Wind", "Ichor of Undeath", "Ghost Dye", "Small Lustrous Pearl",
                    "Essence of Fire", "Essence of Water", "Essence of Earth", "Essence of Air", "Essence of Undeath", "Living Essence",
                    "Core of Earth", "Heart of the Wild", "Bloodvine"
                ]
                if any(rg.get("item") in rare_mats for rg in r.get("reagents", [])):
                    eff_cost_per_point += 100000

                scored_candidates.append({
                    "recipe": r,
                    "marginal_cost": marginal_cost,
                    "salvage_val": salvage_val,
                    "edv": edv,
                    "eff_cost_per_point": eff_cost_per_point,
                    "is_green": is_green,
                    "is_bolt": is_bolt,
                    "prob": prob
                })

            if not scored_candidates:
                break

            scored_candidates.sort(key=lambda x: x["eff_cost_per_point"])
            best = None
            if override_name:
                for sc in scored_candidates:
                    if sc["recipe"]["name"] == override_name:
                        best = sc
                        break
            if not best:
                best = scored_candidates[0]
            recipe = best["recipe"]

            # Advance by skill step up to next color threshold or next trainer unlock
            if current_tailor < recipe.get("yellow", current_tailor + 10):
                limit = recipe["yellow"]
            elif current_tailor < recipe.get("green", current_tailor + 10):
                limit = recipe["green"]
            else:
                limit = recipe.get("grey", current_tailor + 10)

            # Never overshoot when a new recipe becomes trainable at the profession trainer
            for cand in self.tailoring_recipes:
                req = cand.get("skill_req", 0)
                if current_tailor < req < limit:
                    limit = req

            max_points = min(tailor_target - current_tailor, 10)
            points_to_do = min(max_points, limit - current_tailor)
            points_to_do = min(points_to_do, recipe.get("grey", 300) - current_tailor)
            points_to_do = max(1, points_to_do)

            crafts_needed = self.calculate_crafts_for_range(recipe, current_tailor, current_tailor + points_to_do)
            
            step_out_of_pocket = 0
            consumed_this_step = []
            bought_this_step = []

            for rg in recipe.get("reagents", []):
                rg_name = rg["item"]
                tot_needed = rg["count"] * crafts_needed
                avail = reagent_inventory.get(rg_name, 0)
                from_inv = min(avail, tot_needed)
                deficit = tot_needed - from_inv

                if from_inv > 0:
                    reagent_inventory[rg_name] = avail - from_inv
                    total_reagents_consumed[rg_name] = total_reagents_consumed.get(rg_name, 0) + from_inv
                    consumed_this_step.append({"item": rg_name, "count": from_inv})

                if deficit > 0:
                    if rg_name in bolt_to_cloth:
                        raw_cloth, mult, _ = bolt_to_cloth[rg_name]
                        cloth_count = deficit * mult
                        shopping_tailoring[raw_cloth] = shopping_tailoring.get(raw_cloth, 0) + cloth_count
                        u_price = self.get_price(raw_cloth)
                        cost_def = cloth_count * u_price
                        step_out_of_pocket += cost_def
                        is_v = self.is_vendor(raw_cloth)
                        bought_this_step.append({
                            "item": raw_cloth,
                            "count": cloth_count,
                            "unit_cost": u_price,
                            "cost": cost_def,
                            "is_vendor": is_v,
                            "source": "Vendor" if is_v else "AH / Farm",
                            "note": f"Crafts {deficit}x {rg_name}"
                        })
                    else:
                        shopping_tailoring[rg_name] = shopping_tailoring.get(rg_name, 0) + deficit
                        u_price = self.get_price(rg_name)
                        cost_def = deficit * u_price
                        step_out_of_pocket += cost_def
                        is_v = self.is_vendor(rg_name)
                        bought_this_step.append({
                            "item": rg_name,
                            "count": deficit,
                            "unit_cost": u_price,
                            "cost": cost_def,
                            "is_vendor": is_v,
                            "source": "Vendor" if is_v else "AH / Farm",
                            "note": ""
                        })

            total_tailor_cost += step_out_of_pocket

            # Check if this recipe produces intermediate reagents (bolts)
            is_bolt = recipe["name"] in bolt_to_cloth
            item_ah_price = self.get_price(recipe["name"])
            vendor_unit = recipe.get("vendor_price", 0)
            liq = self.get_liquidity_profile(recipe["name"], recipe)
            est_earnings = 0
            earnings_type = "None"
            earnings_desc = ""

            if is_bolt:
                units_produced = crafts_needed * recipe.get("yield_count", 1)
                reagent_inventory[recipe["name"]] = reagent_inventory.get(recipe["name"], 0) + units_produced
                total_reagents_crafted[recipe["name"]] = total_reagents_crafted.get(recipe["name"], 0) + units_produced
                action_type = "Stash in Bags (Crafted Reagent)"
                stashed_val = units_produced * item_ah_price
                est_earnings = 0
                earnings_type = "Reagent Stash"
                earnings_desc = f"Stashed {units_produced}x in bags (Material value: ~{self.format_money_simple(stashed_val)})"
                note = f"Kept {units_produced}x in bags for upcoming recipes"
            elif liq["can_rely_on_ah"] and item_ah_price * (1.0 - ah_cut) > max(vendor_unit, best["edv"]) and not best["is_green"]:
                unit_ah_net = int(item_ah_price * (1.0 - ah_cut))
                tot_ah = unit_ah_net * crafts_needed
                est_earnings = tot_ah
                total_tailor_sales_revenue += tot_ah
                earnings_type = "AH Sale"
                action_type = "Sell on AH"
                earnings_desc = f"Sell on AH for ~{self.format_money_simple(tot_ah)} (apx ~{self.format_money_simple(unit_ah_net)} ea net &bull; {liq['badge']})"
                note = f"Sell on AH for ~{self.format_money_simple(unit_ah_net)} each ({liq['badge']})"
            elif best["is_green"] and best["edv"] > vendor_unit:
                tailored_greens.append({
                    "name": recipe["name"],
                    "ilvl": recipe.get("ilvl", 15),
                    "quality": recipe.get("quality", "uncommon"),
                    "count": crafts_needed
                })
                action_type = "Disenchant for Mats"
                edv_tot = crafts_needed * best["edv"]
                tot_v = vendor_unit * crafts_needed
                est_earnings = edv_tot
                earnings_type = "Disenchant Value"
                v_diff = edv_tot - tot_v
                if tot_v > 0 and v_diff > 0:
                    earnings_desc = f"Disenchant all {crafts_needed}x for ~{self.format_money_simple(edv_tot)} in mats (vs Vendor: {self.format_money_simple(tot_v)}, +{self.format_money_simple(v_diff)} gain &bull; 0 AH Risk)"
                else:
                    earnings_desc = f"Disenchant all {crafts_needed}x for ~{self.format_money_simple(edv_tot)} in enchanting materials (0 AH Risk)"
                note = f"Disenchant all {crafts_needed}x for enchanting materials (0 AH Risk)"
            else:
                action_type = "Vendor" if vendor_unit > 0 else "Keep / Use"
                tot_v = vendor_unit * crafts_needed
                est_earnings = tot_v
                total_tailor_sales_revenue += tot_v
                earnings_type = "Vendor Sale" if vendor_unit > 0 else "Keep / Use"
                if best["is_green"] and vendor_unit >= best["edv"] and best["edv"] > 0:
                    earnings_desc = f"Vendor for {self.format_money_simple(tot_v)} (Vendor beats Disenchant by +{self.format_money_simple(tot_v - best['edv']*crafts_needed)} &bull; {liq['badge']})"
                    note = f"Vendor for {self.format_money_simple(tot_v)} (Beats Disenchant by +{self.format_money_simple(tot_v - best['edv']*crafts_needed)})"
                elif vendor_unit > 0:
                    earnings_desc = f"Vendor for {self.format_money_simple(tot_v)} (Guaranteed instant cash &bull; {liq['badge']})"
                    note = f"Vendor for {self.format_money_simple(tot_v)} (Guaranteed instant cash)"
                else:
                    earnings_desc = "Personal gear / craft use"
                    note = ""
            net_copper = est_earnings - step_out_of_pocket
            u_cost, reagents_per_craft = self.calculate_craft_cost(recipe)

            tailor_plan.append({
                "from_skill": current_tailor,
                "to_skill": current_tailor + points_to_do,
                "recipe_name": recipe["name"],
                "source": recipe.get("source", "Trainer (Major Cities)"),
                "unit_craft_cost": u_cost,
                "reagents_per_craft": reagents_per_craft,
                "crafts": crafts_needed,
                "item_quality": recipe.get("quality", "common"),
                "total_copper": step_out_of_pocket,
                "estimated_earnings": est_earnings,
                "earnings_type": earnings_type,
                "earnings_desc": earnings_desc,
                "net_copper": net_copper,
                "action": action_type,
                "note": note,
                "consumed_from_inventory": consumed_this_step,
                "bought_from_vendor_or_ah": bought_this_step,
                "edv_each": best["edv"],
                "vendor_unit": vendor_unit,
                "tot_vendor": vendor_unit * crafts_needed
            })

            current_tailor += points_to_do

        # 2. Simulate Disenchant Pool
        enchanting_mat_pool: Dict[str, float] = {}
        for tg in tailored_greens:
            de_res = self.calculate_disenchant_value(tg["ilvl"], tg["quality"], "armor")
            for yld in de_res["breakdown"]:
                item_name = yld["item"]
                expected_units = yld["expected_units"] * tg["count"]
                enchanting_mat_pool[item_name] = enchanting_mat_pool.get(item_name, 0.0) + expected_units

        # 3. Enchanting Path Planner
        enchant_plan = []
        current_enchant = enchant_start
        total_enchant_extra_cost = 0
        total_wand_ah_revenue = 0
        shopping_enchanting: Dict[str, int] = {}

        while current_enchant < enchant_target:
            override_name_e = (
                recipe_overrides.get(f"enchant:{current_enchant}") or 
                recipe_overrides.get(str(current_enchant))
            )

            candidates = [
                r for r in self.enchanting_recipes
                if (r["name"] not in excluded_recipes_set or r["name"] == override_name_e)
                and r["skill_req"] <= current_enchant < r.get("grey", r["skill_req"] + 30)
            ]
            if not candidates:
                break

            scored_enchants = []
            orange_candidates_e = [
                r for r in candidates
                if self.get_skillup_probability(r, current_enchant) >= 1.0
            ]
            has_orange_e = len(orange_candidates_e) > 0
            has_orange_or_yellow_e = any(self.get_skillup_probability(r, current_enchant) >= 0.40 for r in candidates)

            for r in candidates:
                prob = self.get_skillup_probability(r, current_enchant)
                if prob <= 0.0 or current_enchant >= r.get("grey", 0):
                    continue

                # Strict Classic Rule: Never level on Green if Orange or Yellow recipes exist (unless explicitly overridden)!
                if prob < 0.40 and has_orange_or_yellow_e and r["name"] != override_name_e:
                    continue

                r_cost = 0
                is_wand = r.get("type") == "Crafted Item"
                ah_sale = int(self.get_price(r["name"]) * (1.0 - ah_cut)) if is_wand else 0

                for rg in r.get("reagents", []):
                    rg_name = rg["item"]
                    rg_count = rg["count"]
                    avail = enchanting_mat_pool.get(rg_name, 0)
                    if avail >= rg_count:
                        pass
                    else:
                        r_cost += rg_count * self.get_price(rg_name)

                net_r_cost = r_cost - ah_sale
                eff_cost_pt = net_r_cost / prob

                if is_wand:
                    eff_cost_pt -= 500  # Bonus preference for lucrative wands/staves

                # Strict Orange Priority: If guaranteed orange enchants exist, heavily penalize yellow RNG
                if has_orange_e and prob < 1.0:
                    eff_cost_pt += 50000

                scored_enchants.append({
                    "recipe": r,
                    "cost": r_cost,
                    "net_cost": net_r_cost,
                    "ah_sale": ah_sale,
                    "eff_cost_pt": eff_cost_pt,
                    "prob": prob,
                    "is_wand": is_wand
                })

            if not scored_enchants:
                break

            scored_enchants.sort(key=lambda x: x["eff_cost_pt"])
            best_e = None
            if override_name_e:
                for se in scored_enchants:
                    if se["recipe"]["name"] == override_name_e:
                        best_e = se
                        break
            if not best_e:
                best_e = scored_enchants[0]
            recipe_e = best_e["recipe"]

            if current_enchant < recipe_e.get("yellow", current_enchant + 10):
                limit_e = recipe_e["yellow"]
            elif current_enchant < recipe_e.get("green", current_enchant + 10):
                limit_e = recipe_e["green"]
            else:
                limit_e = recipe_e.get("grey", current_enchant + 10)

            # Never overshoot when a new enchant becomes trainable at the trainer
            for cand in self.enchanting_recipes:
                req = cand.get("skill_req", 0)
                if current_enchant < req < limit_e:
                    limit_e = req

            max_pts = min(enchant_target - current_enchant, 10)
            pts_to_do = min(max_pts, limit_e - current_enchant)
            # HARD CAP: Can NEVER skill up past grey!
            pts_to_do = min(pts_to_do, recipe_e.get("grey", 300) - current_enchant)
            pts_to_do = max(1, pts_to_do)

            crafts_needed_e = self.calculate_crafts_for_range(recipe_e, current_enchant, current_enchant + pts_to_do)

            # Deduct used materials from pool or add to shopping list
            step_extra_cost = 0
            consumed_from_pool_e = []
            bought_this_step_e = []
            for rg in recipe_e.get("reagents", []):
                rg_name = rg["item"]
                needed_units = rg["count"] * crafts_needed_e
                avail = enchanting_mat_pool.get(rg_name, 0.0)
                if avail >= needed_units:
                    enchanting_mat_pool[rg_name] -= needed_units
                    consumed_from_pool_e.append({"item": rg_name, "count": needed_units})
                else:
                    if avail > 0:
                        consumed_from_pool_e.append({"item": rg_name, "count": round(avail, 1)})
                        needed_units -= avail
                        enchanting_mat_pool[rg_name] = 0.0
                    deficit_int = int(math.ceil(needed_units))
                    shopping_enchanting[rg_name] = shopping_enchanting.get(rg_name, 0) + deficit_int
                    u_price = self.get_price(rg_name)
                    cost_def = deficit_int * u_price
                    step_extra_cost += cost_def
                    is_v = self.is_vendor(rg_name)
                    bought_this_step_e.append({
                        "item": rg_name,
                        "count": deficit_int,
                        "unit_cost": u_price,
                        "cost": cost_def,
                        "is_vendor": is_v,
                        "source": "Vendor" if is_v else "AH / Farm"
                    })

            total_enchant_extra_cost += step_extra_cost

            est_earnings_e = 0
            earnings_type_e = "Self-Enchant"
            earnings_desc_e = "Applied to own gear (skill-up training)"

            if best_e["is_wand"]:
                wand_rev = best_e["ah_sale"] * crafts_needed_e
                total_wand_ah_revenue += wand_rev
                est_earnings_e = wand_rev
                earnings_type_e = "AH Sale"
                earnings_desc_e = f"Sell on AH for ~{self.format_money_simple(wand_rev)} (apx ~{self.format_money_simple(best_e['ah_sale'])} ea net)"

            net_e = est_earnings_e - step_extra_cost
            u_cost_e, reagents_per_craft_e = self.calculate_enchant_cost(recipe_e)

            enchant_plan.append({
                "from_skill": current_enchant,
                "to_skill": current_enchant + pts_to_do,
                "recipe_name": recipe_e["name"],
                "source": recipe_e.get("source", "Trainer (Major Cities)"),
                "unit_craft_cost": u_cost_e,
                "reagents_per_craft": reagents_per_craft_e,
                "crafts": crafts_needed_e,
                "action": "Sell Wand on AH" if best_e["is_wand"] else "Skill-up Training",
                "is_wand": best_e["is_wand"],
                "extra_copper": step_extra_cost,
                "total_copper": step_extra_cost,
                "estimated_earnings": est_earnings_e,
                "earnings_type": earnings_type_e,
                "earnings_desc": earnings_desc_e,
                "net_copper": net_e,
                "ah_revenue": (best_e["ah_sale"] * crafts_needed_e) if best_e["is_wand"] else 0,
                "consumed_from_pool": consumed_from_pool_e,
                "bought_from_vendor_or_ah": bought_this_step_e
            })

            current_enchant += pts_to_do

        # 4. Sell Remaining Excess Enchanting Mats
        excess_mats_revenue = 0
        surplus_mats = []
        for mat_name, count in enchanting_mat_pool.items():
            if count >= 1.0:
                int_count = int(math.floor(count))
                mat_price = self.get_price(mat_name)
                rev = int(int_count * mat_price * (1.0 - ah_cut))
                excess_mats_revenue += rev
                surplus_mats.append({
                    "item": mat_name,
                    "count": int_count,
                    "unit_price": mat_price,
                    "total_revenue": rev
                })

        # 5. Track Intermediate Reagents Accrued & Reused (Bolts)
        accrued_intermediates = []
        surplus_bolt_revenue = 0
        for b_name in bolt_to_cloth:
            cr = total_reagents_crafted.get(b_name, 0)
            co = total_reagents_consumed.get(b_name, 0)
            surplus = reagent_inventory.get(b_name, 0)
            s_val = surplus * int(self.get_price(b_name) * (1.0 - ah_cut)) if surplus > 0 else 0
            surplus_bolt_revenue += s_val
            if surplus > 0:
                surplus_mats.append({
                    "item": b_name,
                    "count": surplus,
                    "unit_price": self.get_price(b_name),
                    "total_revenue": s_val
                })
            if cr > 0 or co > 0:
                accrued_intermediates.append({
                    "item": b_name,
                    "crafted": cr,
                    "reused": co,
                    "surplus": surplus,
                    "surplus_value": s_val
                })

        # Financial Summary
        total_expenses = total_tailor_cost + total_enchant_extra_cost
        total_revenue = total_wand_ah_revenue + excess_mats_revenue + surplus_bolt_revenue + total_tailor_sales_revenue
        net_profit_loss = total_revenue - total_expenses

        # Consolidate consecutive steps of identical recipes into cohesive stages
        tailor_plan = self._consolidate_plan_steps(tailor_plan)
        enchant_plan = self._consolidate_plan_steps(enchant_plan)

        # Attach viable alternative recipes to each consolidated stage
        for st in tailor_plan:
            st["alternatives"] = self.get_stage_alternatives(
                profession="Tailoring",
                from_skill=st["from_skill"],
                to_skill=st["to_skill"],
                current_recipe_name=st["recipe_name"],
                excluded_recipes=excluded_recipes_set,
                ah_cut=ah_cut
            )

        for st in enchant_plan:
            st["alternatives"] = self.get_stage_alternatives(
                profession="Enchanting",
                from_skill=st["from_skill"],
                to_skill=st["to_skill"],
                current_recipe_name=st["recipe_name"],
                excluded_recipes=excluded_recipes_set,
                ah_cut=ah_cut
            )

        # 6. Build Combined Master Shopping List (Tailoring + Enchanting totaled)
        all_mat_names = set(shopping_tailoring.keys()) | set(shopping_enchanting.keys())
        shopping_combined = []
        ah_total_cost = 0
        vendor_total_cost = 0
        total_mat_units = 0

        for mat_name in all_mat_names:
            t_qty = int(shopping_tailoring.get(mat_name, 0))
            e_qty = int(shopping_enchanting.get(mat_name, 0))
            tot_qty = t_qty + e_qty
            if tot_qty <= 0:
                continue
            u_price = self.get_price(mat_name)
            tot_cost = tot_qty * u_price
            is_v = self.is_vendor(mat_name)
            if is_v:
                vendor_total_cost += tot_cost
            else:
                ah_total_cost += tot_cost
            total_mat_units += tot_qty

            if t_qty > 0 and e_qty > 0:
                prof_label = "Both"
            elif t_qty > 0:
                prof_label = "Tailoring"
            else:
                prof_label = "Enchanting"

            shopping_combined.append({
                "item": mat_name,
                "tailoring_qty": t_qty,
                "enchanting_qty": e_qty,
                "total_qty": tot_qty,
                "profession": prof_label,
                "unit_price": u_price,
                "total_cost": tot_cost,
                "is_vendor": is_v,
                "source": "Vendor" if is_v else "AH / Farm"
            })

        shopping_combined.sort(key=lambda x: (-x["total_cost"], x["item"]))
        shopping_totals = {
            "unique_items": len(shopping_combined),
            "total_units": total_mat_units,
            "ah_cost": ah_total_cost,
            "vendor_cost": vendor_total_cost,
            "tailoring_cost": total_tailor_cost,
            "enchanting_cost": total_enchant_extra_cost,
            "grand_total_cost": ah_total_cost + vendor_total_cost
        }

        return {
            "tailor_range": [tailor_start, tailor_target],
            "enchant_range": [enchant_start, enchant_target],
            "tailor_plan": tailor_plan,
            "enchant_plan": enchant_plan,
            "tailored_greens": tailored_greens,
            "surplus_mats": surplus_mats,
            "accrued_intermediates": accrued_intermediates,
            "shopping_tailoring": shopping_tailoring,
            "shopping_enchanting": shopping_enchanting,
            "shopping_combined": shopping_combined,
            "shopping_totals": shopping_totals,
            "finances": {
                "tailor_crafting_cost": total_tailor_cost,
                "enchanting_deficit_cost": total_enchant_extra_cost,
                "total_investment": total_expenses,
                "tailor_sales_revenue": total_tailor_sales_revenue,
                "wand_ah_revenue": total_wand_ah_revenue,
                "surplus_mats_revenue": excess_mats_revenue + surplus_bolt_revenue,
                "total_revenue": total_revenue,
                "net_profit_loss": net_profit_loss,
                "is_profitable": net_profit_loss > 0
            }
        }
