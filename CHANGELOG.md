# Changelog

## 0.3.1
The card is quieter: a photo with its price on it, and the name when you rest the mouse on it. Works with app 0.38.0 or later. App **0.39.0** gives every store its photo, and app **0.39.1** adds the ▲ and ▼ on a photo (see below).

- **A row of products, not one for each store.** A keyword like "mix" has 21 matches in three stores, so a row of "the cheapest at each store" was three photos. A row is now the cheapest at **every** store (so they compare), then the next cheapest, up to eight, in price order. The new setting `match_mode: mixed` is the default; `stores` (one for each store) and `cheapest` (the cheapest overall) are still there. `matches` now goes up to 20.
- **Nothing under a photo.** The store and the product name are gone from under the photo. Rest the mouse on a photo to see its name, the store and the was-price (a touch screen has no hover: turn on `captions: names`, or tap the photo to open the product). **The price is at the bottom left** of the photo, and **how much more than the cheapest** ("+$1.40", in red) is **on the photo at the bottom right**, not outside it. On a small photo the two wrap instead of overflowing.
- **How each product's price moved since last week**, on the photo at the top left: "▼ $0.15" (green) or "▲ $0.49" (red). Nothing is shown when it did not change. It needs app 0.39.1, which sends last week's price of the same product (`prev_price`); an older app sends none, and nothing is shown.
- **No header chips and no graph.** "Down $0.15 from $1.65", "On special", "Same as last week" and the small price graph are gone from the top of a section, and so is "3 on special" in the summary. A section is its name and "21 matches". "Under your target" stays, and is only shown when it is true. The card no longer asks the app for any price history.
- **Photos no longer get bigger on a wide card.** A new setting, `tile_size` (small, medium, large), says how big a photo is; a wider card shows **more** of them across (a wide dashboard shows eight, not three huge ones). `columns` is no longer used and is ignored. `show_history` is ignored too, and `captions: auto` means `none`.
- The websocket command `grocery_tracker/dashboard` takes `mode: mixed` and `matches` up to 20, and no longer fetches the price history unless it is asked for (`history: true`; its default is now `false`). A card of 0.3.0 that asks for history still gets it. The tracked products carry `prev` and `moved`.
- Text from a web page is still only ever drawn as text, and a picture or link only when it is a plain https address.

## 0.3.0
The card shows what you track the way the app's Tracking page does. Works with app 0.38.0 or later; app **0.39.0** adds the one thing an older app cannot do (see the first point).

- **A section for each tracked item**, instead of one product for each. A keyword such as "mouthwash" matches many products, so one tile for it said little. Each section has the item's name and how many products match it, **what changed since last week** ("Down $0.15 from $1.65", "Up $0.49 from $3.00", "Same as last week", "New this week"), "On special" and "Under your target", and a **small price history** (the lowest price in each of the last weeks). Items come in the order of the Tracking page.
- **A row of products to compare, not a list.** By default each row is the cheapest product at each store: a photo with its price on it, the cheapest outlined in green, and under each its store and how much more it costs ("+$1.40"). The last tile counts the rest ("+18 more in the app") and opens the app. A row scrolls sideways, with arrows over the photos, or lays out as a grid. App 0.39.0 sends the cheapest product of every store for each item; an older app sends only its 25 cheapest matches, so a store whose products are all dearer shows a price and no photo.
- **New settings** (all in the card's editor): `matches` (most products for each item), `match_mode` (`stores` or `cheapest`), `max_items`, `captions` (`auto`, `names` or `none`), `show_history`. The card now starts at four across. Cards made with 0.2.0 settings still work.
- **The history costs the app little.** The integration asks for it for the items it shows, four at a time, and a history it cannot read is left out without stopping the card. `history: false` skips it. The websocket command `grocery_tracker/dashboard` takes the new options (`matches`, `mode`, `items`, `history`).
- **Text from a web page is still only ever drawn as text**, and a picture or link only when it is a plain https address. The card's tests now run with Home Assistant's pytest plugin switched off (`pytest tests/card -p no:homeassistant --noconftest`): its cleanup check cannot share a thread with Playwright.

## 0.2.0
Adds a dashboard card. The sensors work with the same app versions as before; the card was written against app 0.38.0, and says so on the card if the app is too old to answer it. The integration now depends on `frontend`, `http` and `websocket_api`, which Home Assistant always has.

- **A dashboard card, "Grocery Tracker".** It is in the card picker with a visual editor. It shows your tracked items (each as its cheapest match, with photo, price, store, and whether it is on special, under your target or has dropped), or the cheapest products at each store, as a row to swipe or a grid, with a button that opens the app. A product read from a catalogue page shows only its part of the page picture.
- **No setup for the card.** The integration serves the card file and has Home Assistant load it for every dashboard. If your Home Assistant refuses, the log says so and the file can be added by hand as a resource.
- **One websocket command, `grocery_tracker/dashboard`**, answers the card. The browser cannot reach the app and should not hold its token, so the integration asks the app. The answer is kept for 60 seconds so several cards share one request.
- The client reads two more things from the app: the tracking list with photos and links (`/tracked`, not the short form the sensors use) and each store's cheapest products (`/products`).
- Nothing from the app is drawn as HTML on the card. A picture or a link is used only when it is a plain https address.

## 0.1.0
First release. Works with Grocery Tracker app 0.17.0 or later (it needs the `/api/v1/basket` endpoint).

- Set-up from the Home Assistant UI: app address and API token, both checked before they are saved.
- Re-authentication when the token is regenerated in the app, and Reconfigure for a changed address or token.
- Basket sensors: total with each item at its cheapest store, savings from splitting the shop, cheapest single store.
- Tracking sensors: items tracked, on special, below target, not seen this week, plus one price sensor per tracked item.
- A device per store with status, products this week, last collected and next scheduled start.
- Problem and Collecting binary sensors, and an alerts count with the alert list as an attribute.
- Tracked items and stores appear and disappear as they change in the app, with no restart.
- Diagnostics with the token and address removed.
- Brand icon and logo, with a dark-mode logo.
