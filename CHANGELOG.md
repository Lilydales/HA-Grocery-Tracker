# Changelog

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
