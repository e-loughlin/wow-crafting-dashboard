# WoW Forever — Tailoring & Enchanting Optimization Dashboard

A dedicated, safe, and automated strategy engine designed for **World of Warcraft: Forever** and Classic Era. It bridges the Auction House marketplace with craft-to-disenchant mathematics to maximize your gold while leveling both Tailoring and Enchanting (1–300).

---

## 🌟 Key Features

1. **Dual-Profession Policy Optimizer (1–300):**
   - Input your current Tailoring & Enchanting levels (e.g. 1 → 150, or full 1 → 300).
   - Dynamically selects optimal tailoring items to craft.
   - Calculates the exact yield of disenchanting green/blue crafts into Strange Dust, Magic Essences, Soul Dust, Vision Dust, Dream Dust, Illusion Dust, and Shards.
   - Funnels those tailored materials directly into leveling Enchanting at **zero extra reagent cost**, plus crafts high-value wands (Lesser & Greater Magic Wand) to sell on the Auction House for net profit.

2. **Disenchant Shuffle Arbitrage Matrix:**
   - Evaluates every craftable green in Vanilla/Forever.
   - Computes **Expected Disenchant Value (EDV)** using accurate item level (iLvl) probability tables.
   - Interactive batch calculator: simulate crafting and disenchanting bulk stacks (e.g., 100x Reinforced Linen Boots or Azure Silk Cloaks).

3. **Official Blizzard Battle.net API Integration (100% Safe):**
   - Connects directly to Blizzard's official REST API (`develop.battle.net`).
   - Supports `dynamic-forever-us` and `dynamic-forever-eu` ruleset auction queries.
   - 100% compliant with Blizzard Terms of Service (runs outside the game client, zero botting or memory hooking).
   - In-game addon fallback: Paste or drop your `Auctionator.lua` or `TradeSkillMaster.lua` SavedVariables file.

4. **Live Price Master Table & Sensitivity Analysis:**
   - Pre-loaded with realistic WoW Forever market values.
   - Edit any price in real time (in copper, silver, or gold) to instantly see how market shifts affect your profit margin.

---

## 🚀 Quick Start

### 1. Launch the Server
From the root directory or `apps/wow-crafting-dashboard`:
```powershell
python apps/wow-crafting-dashboard/server.py 8000
```
Or double-click `apps/wow-crafting-dashboard/run.bat`.

### 2. Open the Web Dashboard
Open your web browser and navigate to:
```
http://localhost:8000
```

---

## 🔑 Setting up the Blizzard Battle.net API

1. Visit [Blizzard Developer Portal](https://develop.battle.net/) and log in with your Battle.net account.
2. Go to **API Access** $\rightarrow$ **Create Client**.
3. Name your client (e.g., `WoW-Forever-Crafting`) and submit.
4. Copy your **Client ID** and **Client Secret**.
5. In the web dashboard under **Market Prices & Blizzard API**, paste them in and click **Save Configuration** & **Sync Live Auctions Now**.
