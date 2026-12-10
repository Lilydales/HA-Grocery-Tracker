# Changelog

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
