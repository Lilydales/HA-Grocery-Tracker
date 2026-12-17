# Grocery Tracker for Home Assistant

<img src="custom_components/grocery_tracker/brand/logo.png" alt="Grocery Tracker" width="420">

A custom integration that shows your Grocery Tracker app in Home Assistant: this week's basket total, the cheapest store for your list, your tracked items and each store's collection status. It only reads from the app. It never changes anything in it.

From 0.2.0 it also brings a **dashboard card**. From 0.3.1 each tracked item is a quiet row of photos with their prices, so you see at a glance what is cheapest and where, and rest the mouse on a photo to see what it is (see [Dashboard card](#dashboard-card)).

It needs **Grocery Tracker app 0.17.0 or later**. The dashboard card works with app 0.38.0 or later, and shows every store's cheapest product with its photo from app **0.39.0**: an older app sends only its 25 cheapest matches, so a store whose products are all dearer than those shows a price but no photo. How much each product's price moved since last week (the ▲ and ▼ on a photo) needs app **0.39.1**. An app that is too old to answer the card says so on the card.

## Install

**HACS (custom repository)**
1. HACS → ⋮ → **Custom repositories** → add `https://github.com/Lilydales/HA-Grocery-Tracker`, type **Integration**.
2. Download **Grocery Tracker**, then restart Home Assistant.

**Manual**
1. Copy `custom_components/grocery_tracker` into your Home Assistant `config/custom_components/` folder.
2. Restart Home Assistant.

## Set up
1. In the Grocery Tracker app open **Settings → Home Assistant API**. Make sure **API is on**, then press **Copy token**.
2. In Home Assistant: **Settings → Devices & services → Add integration → Grocery Tracker**.
3. Keep the default address if the app runs as a local Home Assistant app (`http://local-grocery-tracker:8099`). If it runs somewhere else, use its address, for example `http://192.168.1.20:8099`. Paste the token.

Home Assistant checks both before saving, and tells you if the app can't be reached, the API is off or the token is wrong.

If you later make a new token in the app, Home Assistant asks for the new one. You can also use **⋮ → Reconfigure** to change the address or token. Entities keep their names, areas and history either way.

## What you get

**Grocery Tracker device**

| Entity | Shows |
|---|---|
| Basket total (cheapest) | The list's total with each item bought where it is cheapest, in AUD. Attributes list each store's own total and how many items it prices. Unknown when nothing on the list has a price this week. |
| Basket savings from splitting | What splitting the shop saves over the cheapest single store. Unknown when no single store prices everything. |
| Cheapest single store | The cheapest store that prices every item on your list. |
| Tracked items / on special / below target / not seen this week | Counts from your tracking list. |
| *one sensor per tracked item* | The lowest price this week. Attributes: cheapest store, target price, quantity, price change since last week, and each store's price. Unknown when nothing matched. |
| Alerts | Errors plus warnings. The alert list is an attribute. |
| Problem | On when the app reports an error. |
| Collecting prices | On while any store is collecting. |

**One device per store** (named *Grocery Tracker - Coles* and so on): Status, Products this week, Last collected and Next scheduled start.

Tracked items and stores appear when you add them in the app, and are removed from Home Assistant after they have been gone for two updates in a row. A tracked item's name follows its label in the app.

## Dashboard card

The integration adds a card called **Grocery Tracker** to the dashboard card picker (**Edit dashboard → Add card → Grocery Tracker**). It shows:

- **a section for each thing you track**, in the order of the app's Tracking page. Tracking by keyword means a name such as *mix* matches many products, so a section is the name and **how many products match** ("mix · 21 matches"), and under it a row of those products. If you set a target price and an item is under it, that is said next to the name; nothing else is.
- **the cheapest products at each store** (every profile of one website is one store), when none of your tracked items are on this week's lists, or when you ask for it.

**A photo, and its price on it.** Nothing else sits under a photo, so a row stays quiet and a lot of products fit. Rest the mouse on a photo to see its **name, the store and the was-price**. On the photo itself:

- the **price** is at the bottom left (a green price and outline mark the cheapest in the row);
- **how much more** another product costs than the cheapest ("+$1.40") is at the bottom right, in red;
- **how its price moved since last week** is at the top left: "▼ $0.15" in green when it got cheaper, "▲ $0.49" in red when it got dearer, and nothing when it did not change (this needs app 0.39.1; an older app sends no last week's price, so there is nothing to show).

**Which products are in a row.** By default the cheapest product at **every store** (so you can compare them), then the next cheapest, up to eight (`matches`), in price order. A keyword with 21 matches in three stores is a row of eight, not three. The last tile counts the rest ("+13 more in the app") and opens the app when its address is set. `match_mode` can be `stores` (one for each store only) or `cheapest` (the cheapest overall).

**How big a photo is** is `tile_size` (small, medium or large). A wider card shows **more** photos across, not bigger ones.

You swipe a row sideways (with arrows on a computer) or lay the products out as a grid, and there is an **Open Grocery Tracker** button that goes to the app. A product read from a catalogue page by the app's AI reader shows only its part of the page picture. A tap on a product opens its page at the store.

**It needs no setup beyond the integration.** Home Assistant loads the card for every dashboard by itself. After updating, restart Home Assistant and reload your browser page (a hard refresh, Ctrl+F5, if the card does not appear in the picker). If the card is still missing, add it by hand: **Settings → Dashboards → ⋮ → Resources → Add resource**, address `/grocery_tracker_static/grocery-tracker-card.js`, type **JavaScript module**. The log says "The Grocery Tracker card could not be registered" when Home Assistant refused to load it by itself.

**Settings** (all of them are in the card's editor, or in YAML):

```yaml
type: custom:grocery-tracker-card
view: auto            # auto = tracked items, else the cheapest at each store | tracked | stores
match_mode: mixed     # mixed = the cheapest at each store, then the next cheapest | stores = one for each store | cheapest = the cheapest overall
matches: 8            # most products shown for each tracked item (1 to 20)
max_items: 10         # most tracked items shown (1 to 30), in the order of the app's Tracking page
per: 6                # products in each store (1 to 12), for the stores view
layout: scroll        # scroll = a row to swipe | grid
tile_size: medium     # small | medium | large: how big a photo is (a wider card shows more of them, not bigger ones)
captions: none        # none = photos and prices only (the name shows on hover) | names = the product name under each photo
show_store: true      # the store in what shows when you rest the mouse on a photo
show_photos: true
show_header: true     # the title and the summary line
title: ""             # empty uses "Your tracked items" or "The cheapest at each store"
app_link: /local_grocery_tracker   # a path on Home Assistant, or a web address. Empty: no button
app_label: Open Grocery Tracker
refresh_minutes: 30
entry_id: ""          # only if you have set up more than one Grocery Tracker
```

Settings of 0.3.0 and earlier still work. `columns` (how many across) is no longer used: the number across now follows the width of the card and `tile_size`. `show_history` is no longer used either, because the card no longer draws a price graph. `captions: auto` is the same as `none`. `match_mode: stores`, if you set it, stays as it was; a card that never set it now starts as `mixed`.

`app_link` is where the button goes. Open the app from Home Assistant's sidebar and copy the address after your Home Assistant's address (for example `/local_grocery_tracker` or `/hassio/ingress/local_grocery_tracker`) into it. A path stays inside Home Assistant; a web address opens in a new tab.

**How it works.** A card in your browser cannot reach the app (its address only exists inside Home Assistant) and should not hold the app's token. So the card asks the integration, over Home Assistant's own signed-in connection, with the websocket command `grocery_tracker/dashboard`; the integration asks the app with the token it already has: your tracking list once (and one call for each store in the stores view). The answer is kept for 60 seconds, so several cards share one request to the app. The command can also ask for the price history of each tracked item (`history: true`), which the card no longer does. Nothing from the app is ever drawn as HTML: names, stores and notes are shown as text, and a picture or link is only used when it is a plain https address.

## Options
**⋮ → Configure** sets how often Home Assistant reads the app: 1 to 60 minutes, default 5. Prices change a few times a week, so there is rarely a reason to go faster. (The dashboard card has its own refresh time, 30 minutes to start with.)

## Examples

Tell me when a tracked item drops below its target:

```yaml
automation:
  - alias: "Grocery item below target"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.grocery_tracker_tracked_below_target
        above: 0
    actions:
      - action: notify.notify
        data:
          title: "Grocery price"
          message: "{{ states('sensor.grocery_tracker_tracked_below_target') }} tracked item(s) are at or below your target."
```

Tell me when the app has a problem:

```yaml
automation:
  - alias: "Grocery Tracker problem"
    triggers:
      - trigger: state
        entity_id: binary_sensor.grocery_tracker_problem
        to: "on"
        for: "00:10:00"
    actions:
      - action: notify.notify
        data:
          title: "Grocery Tracker"
          message: >-
            {% for a in state_attr('binary_sensor.grocery_tracker_problem', 'alerts') %}{{ a.title }}. {% endfor %}
```

Entity IDs follow your device and entity names, so check yours under **Settings → Devices & services → Grocery Tracker**.

## Troubleshooting
- **Cannot connect.** Open the address in a browser from the same network with `/api/v1/ping` on the end. It should show `{"ok": true, ...}`. If the app runs as a local Home Assistant app and the name doesn't resolve, use the Hostname shown on the app's page in Home Assistant.
- **API is switched off.** Turn **API is on** back on in the app's Settings.
- **Token refused.** Copy it again from the app's Settings. A new token makes the old one stop working.
- **Numbers look old.** The app only changes when it has collected new prices. Check the store's *Last collected* sensor.
- **The card says "Update the Grocery Tracker integration".** The card file is newer than the integration Home Assistant is running. Restart Home Assistant after updating.
- **The card is not in the picker.** Reload the browser page with Ctrl+F5, then see the manual resource step above.
- **The card shows no photos.** The photo is the store's own picture, loaded by your browser. Check that **Show photos** is on and that the store's pictures open when you tap the product.
- **A tracked item shows a price but no photo for one store.** The app you run is older than 0.39.0 and that store's cheapest product is not among the 25 cheapest matches it sends. Update the app.
- **There is no ▲ or ▼ on any photo.** Either no price changed since last week, or the app is older than 0.39.1 and does not send last week's price. Update the app.
- **The photos are too big or too small.** Change **Size of a photo** in the card's editor (`tile_size`).
- **I cannot see a product's name.** Rest the mouse on its photo. A touch screen has no hover: turn **Text under each photo** on (`captions: names`), or tap the photo to open the product.
- **Reporting a bug.** Open **⋮ → Download diagnostics** on the integration and attach it. The token and address are removed.

## Developing
```
pip install -r requirements_test.txt
pytest
```
The tests use a snapshot of real output from the app (`tests/fixtures/app_snapshot.json`).

The card is one plain JavaScript file, `custom_components/grocery_tracker/frontend/grocery-tracker-card.js`, with no build step. Its browser tests need Playwright and a Chromium, so they only run when asked, and without Home Assistant's pytest plugin (its cleanup check cannot share a thread with Playwright):
```
GT_CARD_TESTS=1 pytest tests/card -p no:homeassistant --noconftest
```

Images in `brand/` are the Grocery Tracker icon. They are shown in Home Assistant 2026.3 and later, and ignored by older versions.

## Licence
Apache-2.0. See [LICENSE](LICENSE).
