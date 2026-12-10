# Grocery Tracker for Home Assistant

<img src="custom_components/grocery_tracker/brand/logo.png" alt="Grocery Tracker" width="420">

A custom integration that shows your Grocery Tracker app in Home Assistant: this week's basket total, the cheapest store for your list, your tracked items and each store's collection status. It only reads from the app. It never changes anything in it.

It needs **Grocery Tracker app 0.17.0 or later**.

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

## Options
**⋮ → Configure** sets how often Home Assistant reads the app: 1 to 60 minutes, default 5. Prices change a few times a week, so there is rarely a reason to go faster.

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
- **Reporting a bug.** Open **⋮ → Download diagnostics** on the integration and attach it. The token and address are removed.

## Developing
```
pip install -r requirements_test.txt
pytest
```
The tests use a snapshot of real output from the app (`tests/fixtures/app_snapshot.json`).

Images in `brand/` are the Grocery Tracker icon. They are shown in Home Assistant 2026.3 and later, and ignored by older versions.

## Licence
Apache-2.0. See [LICENSE](LICENSE).
