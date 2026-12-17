"""The dashboard card in a real browser. It runs the real card file against a stand-in for Home Assistant's page (harness.html) and a stand-in `hass` whose callWS answers
with what the integration's dashboard module really builds, so a mismatch between the two sides shows up here.

These need Playwright and a Chromium, so they only run when asked, and without Home Assistant's pytest plugin (its cleanup check cannot share a thread with Playwright):

    GT_CARD_TESTS=1 pytest tests/card -p no:homeassistant --noconftest        (GT_CHROMIUM=/path/to/chrome if it is not found by itself)"""
from __future__ import annotations

import functools
import glob
import http.server
import io
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

import pytest

from custom_components.grocery_tracker import dashboard

pytestmark = pytest.mark.skipif(os.environ.get("GT_CARD_TESTS") != "1", reason="browser tests only run with GT_CARD_TESTS=1")

try:
    import pytest_socket  # noqa: F401  (the Home Assistant test plugin switches sockets off, and the page below is served from a socket on this machine)
    NEEDS_SOCKETS = True
except ImportError:
    NEEDS_SOCKETS = False

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
SHOTS = Path(os.environ.get("GT_SHOTS", "/tmp"))
NOW = datetime(2026, 12, 16, 22, 40, tzinfo=timezone.utc)
PAGE = "https://img.example/page.png"
BROKEN = "https://img.example/broken.png"


def chromium():
    for pattern in (os.environ.get("GT_CHROMIUM", ""), "/opt/pw-browsers/chromium-*/chrome-linux64/chrome"):
        found = sorted(glob.glob(pattern)) if pattern else []
        if found:
            return found[-1]
    return None


def png(kind):
    """A product picture (a coloured shape on white), or the 'page picture' of a catalogue: 200 by 400, blue, with a red patch at x 250-500 and y 500-750 of 1000."""
    from PIL import Image, ImageDraw

    if kind == "page":
        image = Image.new("RGB", (200, 400), (0, 0, 255))
        ImageDraw.Draw(image).rectangle((50, 200, 99, 299), fill=(255, 0, 0))
    else:
        hue = sum(map(ord, kind))
        image = Image.new("RGB", (240, 240), (255, 255, 255))
        ImageDraw.Draw(image).rounded_rectangle((50, 25, 190, 215), 18, fill=((hue * 37) % 200 + 40, (hue * 91) % 180 + 50, (hue * 53) % 200 + 40))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def row(name, price, store="coles", store_name="Coles", **extra):
    slug = name.lower().replace(" ", "-")
    base = {"store": store, "store_name": store_name, "id": slug, "name": name, "price": price, "was_price": None, "on_special": False, "available": None,
            "url": f"https://shop.example/p/{slug}", "image": f"https://img.example/p/{slug}.png"}
    return {**base, **extra}


def item(label, best, count, matches=None, **extra):
    """A tracked item as the app's /tracked gives it: its cheapest product at each store (store_best), the cheapest matches overall, and how many products match."""
    base = {"id": label, "label": label, "seen": bool(best), "matches": matches if matches is not None else best, "store_best": best, "match_count": count, "by_store": [],
            "on_special": False, "below_target": False, "target_price": None, "lowest_price": best[0]["price"] if best else None, "price_change": None, "last_week_lowest": None,
            "new_this_week": False}
    return {**base, **extra}


def tracked_payload():
    """The three things on the user's Tracking page: mix (21 matches, in three stores), mouthwash and toothpaste."""
    mix_best = [row("Smoky BBQ Wrap Seasoning 40g", 1.5, "coles", "Coles", prev_price=1.65, on_special=True, was_price=3.0), row("Taco Mix 35g", 2.9, "w", "Woolworths - CAT", prev_price=2.9),
                row("Fajita Mix 1kg", 5.99, "a", "Aldi", prev_price=5.5)]
    mix_more = [row(f"Coles Seasoning {n}", price) for n, price in enumerate((1.7, 1.9, 2.3, 2.6), 1)]
    mouthwash_best = [row("Listerine Freshburst 100ml", 2.99, "cw", "Chemist Warehouse - Mouth Wash", prev_price=2.99, on_special=True), row("Colgate Plax 250ml", 4.0, "coles", "Coles", prev_price=3.5)]
    mouthwash_more = [row(f"Chemist Rinse {n}", price, "cw", "Chemist Warehouse - Mouth Wash") for n, price in enumerate((3.0, 3.1), 1)]
    return {"tracked": [
        item("mix", mix_best, 21, matches=sorted(mix_best[:1] + mix_more + mix_best[1:], key=lambda r: r["price"]), on_special=True),
        item("mouthwash -60ml", mouthwash_best, 52, matches=sorted(mouthwash_best + mouthwash_more, key=lambda r: r["price"]), on_special=True),
        item("toothpaste", [row("Colgate Whitening 40g", 3.49, "cwt", "Chemist Warehouse - Toothpaste", prev_price=3.0), row("Oral-B Pro Health 110g", 3.5, "coles", "Coles", prev_price=3.5)], 33),
        item("caviar", [], 0),
    ]}


STORES = [{"key": "coles", "name": "Coles", "site": "coles.com.au", "products": 120}, {"key": "w1", "name": "Woolworths - CAT", "site": "woolworths.com.au", "products": 80},
          {"key": "a1", "name": "Aldi", "site": "aldi.com.au", "products": 30}]


def tracked_answer(**options):
    return dashboard.build("tracked", tracked_payload(), {}, STORES, 6, NOW, **options)


def stores_answer(per=6):
    products = {
        "coles": [row(f"Coles Item {n}", 1 + n / 4) for n in range(10)],
        "w1": [row(f"Woolies Item {n}", 1.5 + n / 4, "w1", "Woolworths - CAT") for n in range(10)]
              + [row("Catalogue Chocolate Gift Box", 4.5, "w1", "Woolworths - CAT", image=PAGE, image_box=[500, 250, 750, 500], read_by="ai", catalogue_page=12, url=PAGE)],
        "a1": [row(f"Aldi Item {n}", 1 + n / 5, "a1", "Aldi") for n in range(3)],
    }
    return dashboard.build("stores", None, products, STORES, per, NOW)


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright

    path = chromium()
    if not path:
        pytest.skip("no Chromium found (set GT_CHROMIUM)")
    with sync_playwright() as pw:
        found = pw.chromium.launch(executable_path=path)
        yield found
        found.close()


@pytest.fixture
def site(request):
    """The repo served over http: a page opened from a file may not change its own address, which the card's button does."""
    if NEEDS_SOCKETS:
        request.getfixturevalue("socket_enabled")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/tests/card/harness.html"
    server.shutdown()


@pytest.fixture
def page(browser, site):
    context = browser.new_context(viewport={"width": 1500, "height": 1000})
    page = context.new_page()
    page.errors = []
    page.on("pageerror", lambda error: page.errors.append(str(error)))
    page.on("console", lambda message: page.errors.append(message.text) if message.type == "error" and "Failed to load resource" not in message.text else None)

    def serve(route):
        url = route.request.url
        if url == BROKEN:
            return route.abort()
        route.fulfill(status=200, content_type="image/png", body=png("page" if url == PAGE else url.rsplit("/", 1)[-1]))

    page.route("https://img.example/**", serve)
    page.goto(site)
    yield page
    context.close()


MOUNT = """async ([config, payload, error, width, delay, light]) => {
  window.__calls = []; window.__resolvers = [];
  document.body.classList.toggle('light', !!light);
  document.getElementById('stage').style.width = width + 'px';
  const el = document.createElement('grocery-tracker-card');
  el.setConfig(config);
  window.__hass = { locale: { language: 'en-AU' }, callWS: (message) => { window.__calls.push(message);
      if (payload === 'manual') return new Promise((resolve, reject) => window.__resolvers.push({ resolve, reject }));
      return new Promise((resolve, reject) => setTimeout(() => (error ? reject(error) : resolve(payload)), delay)); } };
  el.hass = window.__hass;
  document.getElementById('stage').replaceChildren(el);
  window.__card = el;
}"""
READY = "() => window.__card && !window.__card.shadowRoot.querySelector('.skeleton') && !!window.__card.shadowRoot.querySelector('.wrap')"
COLS = "getComputedStyle(window.__card.shadowRoot.querySelector('ha-card')).getPropertyValue('--cols').trim()"


def mount(page, config=None, payload=None, *, error=None, width=720, delay=0, light=False):
    page.evaluate(MOUNT, [{"type": "custom:grocery-tracker-card", **(config or {})}, payload if payload is not None else tracked_answer(), error, width, delay, light])
    if delay == 0 and payload != "manual":
        page.wait_for_function(READY)


def shot(page, name):
    page.locator("#stage").screenshot(path=str(SHOTS / f"card_{name}.png"))


def texts(page, selector):
    return page.locator(selector).all_inner_texts()


def section(page, title):
    return page.locator(".sec", has=page.locator(f".st:text-is('{title}')"))


def colours(locator):
    from PIL import Image

    image = Image.open(io.BytesIO(locator.screenshot())).convert("RGB")
    w, h = image.size
    pixels = [image.getpixel((x, y)) for x in range(2, w - 2) for y in range(2, h - 2)]
    red = sum(1 for r, g, b in pixels if r > 200 and g < 60 and b < 60) / len(pixels)
    blue = sum(1 for r, g, b in pixels if b > 200 and r < 60 and g < 60) / len(pixels)
    return red, blue


# ---- the card picker ----
def test_the_card_is_in_the_picker_with_a_stub_and_an_editor(page):
    entry = page.evaluate("window.customCards.filter(c => c.type === 'grocery-tracker-card')")
    assert len(entry) == 1
    assert entry[0]["name"] == "Grocery Tracker" and entry[0]["preview"] is True and entry[0]["description"] and entry[0]["documentationURL"].startswith("https://github.com/")
    assert page.evaluate("customElements.get('grocery-tracker-card') !== undefined && customElements.get('grocery-tracker-card-editor') !== undefined")
    assert page.evaluate("customElements.get('grocery-tracker-card').getStubConfig()") == {"view": "auto", "matches": 8, "layout": "scroll", "tile_size": "medium"}
    assert page.evaluate("customElements.get('grocery-tracker-card').getConfigElement().tagName.toLowerCase()") == "grocery-tracker-card-editor"
    assert page.evaluate("new (customElements.get('grocery-tracker-card'))().getGridOptions().columns") == 12
    assert page.errors == []


def test_loading_the_file_twice_does_not_register_twice_or_fail(page):
    source = (ROOT / "custom_components" / "grocery_tracker" / "frontend" / "grocery-tracker-card.js").read_text()
    page.evaluate("(source) => { const s = document.createElement('script'); s.textContent = source; document.head.append(s); }", source)
    assert page.evaluate("window.customCards.filter(c => c.type === 'grocery-tracker-card').length") == 1
    assert page.errors == []


def test_a_setting_that_is_not_an_object_is_refused_the_way_home_assistant_expects(page):
    for bad in ("null", "'text'", "[1]"):
        assert page.evaluate(f"(() => {{ try {{ document.createElement('grocery-tracker-card').setConfig({bad}); return 'accepted'; }} catch (e) {{ return e.message; }} }})()") == "Invalid configuration"


# ---- what it asks for ----
def test_it_asks_the_integration_for_what_it_was_set_to_show_and_never_for_a_history(page):
    mount(page, {"view": "stores", "per": 4})
    assert page.evaluate("window.__calls") == [{"type": "grocery_tracker/dashboard", "view": "stores", "per": 4, "matches": 8, "mode": "mixed", "items": 10}]
    mount(page, {"matches": 3, "match_mode": "cheapest", "max_items": 5, "entry_id": "abc123"})
    assert page.evaluate("window.__calls") == [{"type": "grocery_tracker/dashboard", "view": "auto", "per": 6, "matches": 3, "mode": "cheapest", "items": 5, "entry_id": "abc123"}]


def test_settings_that_are_out_of_range_are_brought_in_and_never_sent_as_they_are(page):
    mount(page, {"per": 99, "matches": 0, "max_items": 400, "tile_size": "huge", "refresh_minutes": "soon", "view": "everything", "layout": "tower", "match_mode": "x", "captions": "x"})
    assert page.evaluate("window.__calls") == [{"type": "grocery_tracker/dashboard", "view": "auto", "per": 12, "matches": 1, "mode": "mixed", "items": 30}]
    assert page.evaluate("(({tile_size, refresh_minutes, layout, captions}) => [tile_size, refresh_minutes, layout, captions])(window.__card._config)") == ["medium", 30, "scroll", "none"]
    mount(page, {"matches": 99})
    assert page.evaluate("window.__calls[0].matches") == 20


def test_the_settings_of_the_last_version_are_accepted_and_ignored(page):
    mount(page, {"columns": 2, "show_history": True, "captions": "auto", "match_mode": "stores", "matches": 6})
    assert page.evaluate("window.__calls") == [{"type": "grocery_tracker/dashboard", "view": "auto", "per": 6, "matches": 6, "mode": "stores", "items": 10}]
    assert page.evaluate("window.__card._config.captions") == "none" and page.locator(".tile").count() > 0 and page.errors == []


# ---- one section for each tracked item ----
def test_each_tracked_item_is_its_own_section_with_how_many_products_match_it(page):
    mount(page, {"layout": "grid"})
    assert texts(page, ".title") == ["Your tracked items"]
    assert texts(page, ".st") == ["mix", "mouthwash -60ml", "toothpaste"]
    assert texts(page, ".sm") == ["21 matches", "52 matches", "33 matches"]
    sub = texts(page, ".sub")[0]
    assert "3 of your 4 tracked items are on this week's lists" in sub and "special" not in sub and "Updated" in sub
    assert texts(page, ".note") == ["Not seen this week: caviar"]
    assert page.errors == []


def test_a_row_is_more_than_one_product_for_each_store_so_21_matches_is_not_three(page):
    mount(page, {"layout": "grid"}, width=1400)
    mix = section(page, "mix")
    assert mix.locator(".tile").count() == 7                                                                          # three stores, then the next cheapest
    assert mix.locator(".badge").all_inner_texts() == ["$1.50", "$1.70", "$1.90", "$2.30", "$2.60", "$2.90", "$5.99"]
    assert mix.locator(".more").inner_text().replace("\n", " ") == "+14 more"
    assert section(page, "mouthwash -60ml").locator(".tile").count() == 4 and section(page, "toothpaste").locator(".tile").count() == 2


def test_a_tile_is_a_photo_with_its_price_and_nothing_under_it(page):
    mount(page, {"layout": "grid"}, width=1400)
    tile = section(page, "mix").locator(".tile").first
    assert tile.locator(".photo .badge").inner_text() == "$1.50"
    assert tile.locator(".photo img").get_attribute("src") == "https://img.example/p/smoky-bbq-wrap-seasoning-40g.png"
    assert page.locator(".cap").count() == 0                                                                           # no name, no store, no text under any photo
    photo, whole = tile.locator(".photo").bounding_box(), tile.bounding_box()
    assert whole["height"] == pytest.approx(photo["height"], abs=2)
    shot(page, "tracked_dark")


def test_the_price_is_at_the_bottom_left_and_the_comparison_is_on_the_photo_at_the_bottom_right(page):
    mount(page, {"layout": "grid"}, width=1400)
    tile = section(page, "mix").locator(".tile").nth(5)                                                                # Woolworths, $2.90
    photo, badge, diff = tile.locator(".photo").bounding_box(), tile.locator(".badge").bounding_box(), tile.locator(".diff").bounding_box()
    assert tile.locator(".diff").inner_text() == "+$1.40"
    assert badge["x"] < diff["x"] and badge["y"] == pytest.approx(diff["y"], abs=3)                                   # on one line, price first
    assert badge["x"] + badge["width"] / 2 < photo["x"] + photo["width"] / 2 < diff["x"] + diff["width"] / 2           # price on the left half, comparison on the right
    for box in (badge, diff):
        assert box["y"] + box["height"] <= photo["y"] + photo["height"] + 1 and box["x"] >= photo["x"] and box["x"] + box["width"] <= photo["x"] + photo["width"] + 1      # inside the photo
    assert section(page, "mix").locator(".diff").all_inner_texts() == ["+$0.20", "+$0.40", "+$0.80", "+$1.10", "+$1.40", "+$4.49"]
    assert section(page, "mix").locator(".tile").first.locator(".diff").count() == 0                                    # the cheapest has nothing to compare


def test_the_cheapest_in_a_row_is_outlined_and_a_row_of_one_has_nothing_to_compare(page):
    mount(page, {"layout": "grid"}, width=1400)
    assert [t.get_attribute("class") for t in section(page, "mix").locator(".tile").all()] == ["tile best"] + ["tile"] * 6
    single = tracked_answer()
    single["sections"][0]["products"] = single["sections"][0]["products"][:1]
    mount(page, {"layout": "grid"}, single)
    assert section(page, "mix").locator(".tile").first.get_attribute("class") == "tile" and section(page, "mix").locator(".diff").count() == 0


def test_the_price_and_the_comparison_wrap_instead_of_overflowing_on_a_small_photo(page):
    mount(page, {"layout": "grid", "tile_size": "small"}, width=260)
    for tile in section(page, "mix").locator(".tile").all():
        photo = tile.locator(".photo").bounding_box()
        for part in tile.locator(".badge, .diff").all():
            box = part.bounding_box()
            assert box["x"] >= photo["x"] - 1 and box["x"] + box["width"] <= photo["x"] + photo["width"] + 1 and box["y"] + box["height"] <= photo["y"] + photo["height"] + 1


# ---- the name, on hover ----
def test_the_name_and_the_store_show_when_the_mouse_is_on_a_photo_and_not_before(page):
    mount(page, {"layout": "grid"}, width=1400)
    tile = section(page, "mix").locator(".tile").nth(5)
    opacity = "e => getComputedStyle(e.querySelector('.tip')).opacity"
    assert tile.evaluate(opacity) == "0"
    tile.hover()
    page.wait_for_timeout(350)
    assert tile.evaluate(opacity) == "1"
    assert tile.locator(".tip .tn").inner_text() == "Taco Mix 35g" and tile.locator(".tip .ts").inner_text() == "Woolworths - CAT"
    page.mouse.move(2, 2)
    page.wait_for_timeout(350)
    assert tile.evaluate(opacity) == "0"
    shot(page, "tracked_hover")


def test_what_shows_on_hover_has_the_was_price_and_says_special_and_sold_out_and_the_store_can_be_left_out(page):
    mount(page, {"layout": "grid"}, width=1400)
    assert section(page, "mix").locator(".tile").first.locator(".tip .ts").inner_text() == "Coles \u00b7 was $3.00 \u00b7 on special"
    mount(page, {"layout": "grid", "show_store": False}, width=1400)
    assert section(page, "mix").locator(".tile").first.locator(".tip .ts").inner_text() == "was $3.00 \u00b7 on special"
    assert "Coles" not in section(page, "mix").locator(".tile").first.get_attribute("aria-label")
    payload = tracked_answer()
    payload["sections"][0]["products"][1]["sold_out"] = True
    mount(page, {"layout": "grid"}, payload, width=1400)
    tile = section(page, "mix").locator(".tile").nth(1)
    assert "sold out" in tile.locator(".tip .ts").inner_text() and "sold" in tile.get_attribute("class")
    assert tile.locator(".badge").evaluate("e => getComputedStyle(e).textDecorationLine") == "line-through"


def test_a_tile_is_named_in_full_for_a_screen_reader_and_does_not_show_the_hover_to_it_twice(page):
    mount(page, {"layout": "grid"}, width=1400)
    link = section(page, "mix").locator("a.tile").nth(5)
    assert link.get_attribute("aria-label") == "Taco Mix 35g, $2.90, Woolworths - CAT, $1.40 more than the cheapest"
    assert section(page, "mix").locator("a.tile").first.get_attribute("aria-label") == "Smoky BBQ Wrap Seasoning 40g, $1.50, was $3.00, Coles, down $0.15 from last week, on special"
    assert link.locator(".tip").get_attribute("aria-hidden") == "true" and link.locator(".moved, .diff").first.get_attribute("aria-hidden") in (None, "true")
    assert link.get_attribute("href") == "https://shop.example/p/taco-mix-35g" and (link.get_attribute("target"), link.get_attribute("rel")) == ("_blank", "noopener noreferrer")


def test_the_name_can_also_be_shown_under_each_photo(page):
    mount(page, {"layout": "grid", "captions": "names"}, width=1400)
    assert section(page, "mix").locator(".cap").all_inner_texts()[:2] == ["Smoky BBQ Wrap Seasoning 40g", "Coles Seasoning 1"]
    assert page.locator(".cap").count() == 7 + 4 + 2


# ---- how a product's price moved since last week ----
def test_each_photo_says_how_its_price_moved_since_last_week_and_only_when_it_did(page):
    mount(page, {"layout": "grid"}, width=1400)
    mix, toothpaste = section(page, "mix"), section(page, "toothpaste")
    assert mix.locator(".moved").all_inner_texts() == ["\u25bc $0.15", "\u25b2 $0.49"]
    assert [m.get_attribute("class") for m in mix.locator(".moved").all()] == ["moved down", "moved up"]
    assert mix.locator(".tile").first.locator(".moved").count() == 1 and mix.locator(".tile").nth(5).locator(".moved").count() == 0         # $2.90 was $2.90: nothing to say
    assert toothpaste.locator(".moved").all_inner_texts() == ["\u25b2 $0.49"] and section(page, "mouthwash -60ml").locator(".moved").all_inner_texts() == ["\u25b2 $0.50"]
    assert page.locator(".moved").count() == 4
    tile = mix.locator(".tile").first
    assert tile.locator(".moved").bounding_box()["y"] < tile.locator(".badge").bounding_box()["y"]                                         # at the top, the price is at the bottom


def test_a_movement_of_nothing_at_all_is_not_a_badge_even_if_one_is_sent(page):
    payload = tracked_answer()
    for p in payload["sections"][0]["products"]:
        p["moved"] = 0
    mount(page, {"layout": "grid"}, payload, width=1400)
    assert section(page, "mix").locator(".moved").count() == 0 and section(page, "mix").locator(".badge").count() == 7


def test_an_app_that_does_not_send_last_weeks_prices_shows_no_movement(page):
    payload = tracked_answer()
    for sec in payload["sections"]:
        for p in sec["products"]:
            p["prev"] = p["moved"] = None
    mount(page, {"layout": "grid"}, payload, width=1400)
    assert page.locator(".moved").count() == 0 and page.locator(".badge").count() == 13


def test_there_is_no_graph_and_no_chips_about_the_item_as_a_whole(page):
    mount(page, {"layout": "grid"}, width=1400)
    assert page.locator("svg.spark, .spark, .chip").count() == 0
    assert "Down $0.15" not in page.locator(".wrap").inner_text() and "On special" not in page.locator(".wrap").inner_text()
    payload = tracked_answer()
    payload["sections"][0].update(under_target=True, target=1.75)
    mount(page, {"layout": "grid"}, payload, width=1400)
    assert texts(page, ".chip") == ["Under your $1.75 target"]                                                          # the one thing worth saying about an item
    payload["sections"][0].update(target=None)
    mount(page, {"layout": "grid"}, payload, width=1400)
    assert texts(page, ".chip") == ["Under your target"]


# ---- the rest of a keyword's matches ----
def test_the_rest_of_the_matches_are_counted_at_the_end_of_the_row_and_open_the_app(page):
    mount(page, {"layout": "grid", "app_link": "/local_grocery_tracker"}, width=1400)
    more = section(page, "mix").locator(".more")
    assert more.inner_text().replace("\n", " ") == "+14 more in the app" and more.evaluate("e => e.tagName") == "BUTTON"
    page.evaluate("() => { window.__push = null; const original = history.pushState.bind(history); history.pushState = (...a) => { window.__push = a[2]; return original(...a); }; }")
    more.click()
    assert page.evaluate("window.__push") == "/local_grocery_tracker"
    mount(page, {"layout": "grid"}, width=1400)
    quiet = section(page, "mix").locator(".more")
    assert (quiet.evaluate("e => e.tagName"), quiet.inner_text().replace("\n", " "), quiet.get_attribute("aria-label")) == ("DIV", "+14 more", "14 more products")


def test_more_tracked_items_than_the_limit_are_counted_below_the_last_one(page):
    mount(page, {"layout": "grid", "app_link": "/local_grocery_tracker"}, tracked_answer(items=2))
    assert texts(page, ".st") == ["mix", "mouthwash -60ml"]
    assert page.locator("button.note").inner_text() == "+1 more tracked item in the app \u203a"
    mount(page, {"layout": "grid"}, tracked_answer(items=1))
    assert (page.locator("button.note").count(), texts(page, "div.note")[0]) == (0, "+2 more tracked items in the app")


# ---- how many fit across, and how big a photo is ----
@pytest.mark.parametrize(
    ("size", "width", "across"),
    [("medium", 1400, 8), ("medium", 720, 4), ("medium", 340, 2), ("medium", 260, 2), ("medium", 200, 1), ("small", 720, 5), ("large", 720, 3), ("medium", 5000, 12)],
)
def test_as_many_photos_fit_across_as_there_is_room_for_at_the_size_chosen(page, size, width, across):
    mount(page, {"layout": "grid", "tile_size": size}, width=width)
    assert int(page.evaluate(COLS)) == across


def test_a_wider_card_shows_more_photos_and_not_bigger_ones(page):
    sizes = {}
    for width in (500, 900, 1400):
        mount(page, {"layout": "grid"}, width=width)
        sizes[width] = section(page, "mix").locator(".photo").first.bounding_box()["width"]
    assert all(120 <= w <= 200 for w in sizes.values()), sizes
    mount(page, {"layout": "grid", "tile_size": "large"}, width=1400)
    large = section(page, "mix").locator(".photo").first.bounding_box()["width"]
    mount(page, {"layout": "grid", "tile_size": "small"}, width=1400)
    small = section(page, "mix").locator(".photo").first.bounding_box()["width"]
    assert small < sizes[1400] < large


def test_the_columns_follow_a_card_that_is_resized_and_nothing_spills_out_of_a_narrow_card(page):
    mount(page, {"layout": "grid"}, width=900)
    assert int(page.evaluate(COLS)) == 5
    page.evaluate("document.getElementById('stage').style.width = '260px'")
    page.wait_for_function(f"{COLS} === '2'")
    assert page.evaluate("(() => { const w = window.__card.shadowRoot.querySelector('.wrap'); return w.scrollWidth <= w.clientWidth + 1; })()")


def test_a_row_is_one_line_to_swipe_or_a_grid_that_wraps(page):
    mount(page, {"layout": "scroll"}, width=420)
    tops = section(page, "mix").locator(".tile").evaluate_all("els => [...new Set(els.map(e => Math.round(e.getBoundingClientRect().top)))]")
    assert len(tops) == 1 and page.locator(".rail").first.evaluate("e => e.scrollWidth > e.clientWidth + 40")
    mount(page, {"layout": "grid"}, width=420)
    tops = section(page, "mix").locator(".tile").evaluate_all("els => [...new Set(els.map(e => Math.round(e.getBoundingClientRect().top)))]")
    assert len(tops) >= 3 and page.locator(".rail").count() == 0


def test_photos_and_the_header_can_each_be_switched_off(page):
    mount(page, {"layout": "grid", "show_photos": False, "show_header": False}, width=1400)
    assert page.locator(".photo:not(.plain)").count() == 0 and page.locator(".head").count() == 0
    assert section(page, "mix").locator(".photo.plain b").all_inner_texts()[:2] == ["$1.50", "$1.70"]
    assert section(page, "mix").locator(".photo.plain").first.get_attribute("title") == "Smoky BBQ Wrap Seasoning 40g"


# ---- the stores view ----
def test_the_cheapest_at_each_store_are_groups_with_their_own_heading(page):
    mount(page, {"view": "stores", "per": 4, "layout": "grid"}, stores_answer(4), width=700)
    assert texts(page, ".st") == ["Coles", "Woolworths", "Aldi"]
    assert texts(page, ".sm") == ["120 items", "80 items", "30 items"]
    assert texts(page, ".title") == ["The cheapest at each store"]
    assert page.locator(".sec").nth(0).locator(".tile").count() == 4 and page.locator(".sec").nth(2).locator(".tile").count() == 3
    assert page.locator(".sec").nth(0).locator(".badge").all_inner_texts() == ["$1.00", "$1.25", "$1.50", "$1.75"] and page.locator(".diff, .more").count() == 0
    assert page.locator(".sec").nth(0).locator(".tile").first.locator(".tip .tn").inner_text() == "Coles Item 0"
    shot(page, "stores_dark")


# ---- pictures ----
def test_a_product_read_from_a_catalogue_page_shows_only_its_box_of_the_page_picture(page):
    mount(page, {"view": "stores", "per": 12, "layout": "grid", "tile_size": "large"}, stores_answer(12), width=700)
    tile = page.locator(".tile", has_text="Catalogue Chocolate Gift Box")
    assert tile.locator(".page").inner_text() == "Page 12"
    assert tile.get_attribute("href") == PAGE                                         # its link is the catalogue page it was read from
    photo = tile.locator(".photo")
    tile.scroll_into_view_if_needed()
    page.wait_for_function("(el) => { const i = el.querySelector('img'); return i && i.complete && i.naturalWidth > 0 && i.style.width; }", arg=photo.element_handle())
    red, blue = colours(photo)
    assert red > 0.3 and blue < 0.01                                                  # the red patch only: none of the blue page around it
    assert tile.locator(".badge").count() == 1                                        # and the price is still on top of it
    shot(page, "stores_crop")


def test_pictures_and_links_that_are_not_plain_https_are_never_used_even_if_the_integration_sent_them(page):
    payload = {"view": "stores", "title": "x", "updated": "2026-12-16T22:40:00+00:00", "counts": {}, "empty": None, "not_seen": [], "sections": [{"id": "s", "kind": "store", "title": "Shop", "meta": "", "products": [
        {"name": "Plain http", "price": 1.0, "image": "http://img.example/a.png", "url": "http://shop.example/p"},
        {"name": "Script link", "price": 2.0, "image": "javascript:alert(1)", "url": "javascript:window.__pwned=1"},
        {"name": "Data picture", "price": 3.0, "image": "data:image/png;base64,AAAA", "url": "data:text/html,<script>window.__pwned=1</script>"},
        {"name": "Bad box", "price": 4.0, "image": "https://img.example/p/ok.png", "box": [900, 900, 100, 100], "url": "https://shop.example/ok"}]}]}
    mount(page, {"view": "stores", "layout": "grid"}, payload, width=700)
    assert page.locator("a.tile").count() == 1 and page.locator("a.tile").get_attribute("href") == "https://shop.example/ok"
    assert page.locator(".photo img").count() == 1 and page.locator(".crop").count() == 0           # the one https picture, drawn plainly because its box is nonsense
    assert page.locator(".photo.none").count() == 3                                                  # the rest show the placeholder
    assert page.evaluate("window.__pwned") is None


def test_a_picture_that_does_not_load_becomes_the_placeholder_and_keeps_its_price_and_its_movement(page):
    payload = tracked_answer()
    payload["sections"][0]["products"][0]["image"] = BROKEN
    payload["sections"][0]["products"][1]["image"] = None
    mount(page, {"layout": "grid"}, payload, width=1400)
    page.wait_for_function("window.__card.shadowRoot.querySelectorAll('.photo.none').length === 2")
    first = section(page, "mix").locator(".tile").first
    assert first.locator(".photo.none svg").count() == 1
    assert first.locator(".badge").inner_text() == "$1.50" and first.locator(".moved").inner_text() == "\u25bc $0.15" and first.locator(".tip .tn").count() == 1
    assert section(page, "mix").locator(".badge").count() == 7


# ---- hostile names ----
def test_text_from_a_web_page_is_text_and_nothing_else(page):
    nasty = '<img src=x onerror="window.__pwned=1"><script>window.__pwned=1</script> [a](javascript:x) | *b*'
    payload = tracked_answer()
    payload["sections"][0].update(title=nasty, meta=nasty)
    payload["sections"][0]["products"][0].update(name=nasty, store='<b onclick="window.__pwned=1">Shop</b>')
    payload["not_seen"] = [nasty]
    payload["title"] = nasty
    mount(page, {"layout": "grid", "captions": "names"}, payload, width=1400)
    assert page.evaluate("window.__pwned") is None
    first = section(page, nasty).locator(".tile").first
    assert page.locator(".title").inner_text() == nasty and page.locator(".st").first.inner_text() == nasty
    assert first.locator(".cap").inner_text() == nasty and first.locator(".tip .tn").inner_text() == nasty
    assert first.locator(".tip .ts").inner_text().startswith('<b onclick="window.__pwned=1">Shop</b>')
    assert page.locator(".cap *, .tip .tn *, .tip .ts *, .title *, .st *, .sm *, .note *, .wrap script, .wrap img[src='x']").count() == 0      # no element came from any of it
    assert "Not seen this week: " + nasty in page.locator(".note").first.inner_text()


# ---- the button to the app ----
def test_the_button_opens_a_path_in_home_assistant_without_reloading_the_page(page):
    mount(page, {"app_link": "/local_grocery_tracker"})
    page.evaluate("""() => { window.__same = 1; window.__nav = []; window.addEventListener('location-changed', (e) => window.__nav.push([location.pathname, e.detail]));
        const original = history.pushState.bind(history); history.pushState = (...a) => { window.__push = a[2]; return original(...a); }; }""")
    assert page.locator(".app").inner_text() == "Open Grocery Tracker \u203a"
    page.locator(".app").click()
    assert page.evaluate("window.__push") == "/local_grocery_tracker" and page.evaluate("window.__nav") == [["/local_grocery_tracker", {"replace": False}]]
    assert page.evaluate("window.__same") == 1


def test_the_button_can_be_named_and_opens_a_web_address_in_a_new_tab_safely(page):
    mount(page, {"app_link": "https://ha.example.com/hassio/ingress/x", "app_label": "Groceries"})
    page.evaluate("() => { window.__opened = []; window.open = (...a) => { window.__opened.push(a); return null; }; }")
    assert page.locator(".app").inner_text() == "Groceries \u203a"
    page.locator(".app").click()
    assert page.evaluate("window.__opened") == [["https://ha.example.com/hassio/ingress/x", "_blank", "noopener,noreferrer"]]


def test_an_unsafe_link_gives_no_button_and_no_link_on_the_note_or_the_more_tile(page):
    for bad in ("javascript:alert(1)", "//evil.example", "/a b", "data:text/html,x", "ftp://x.example", "/x\"y"):
        mount(page, {"app_link": bad})
        assert page.locator(".app, button.more, button.note").count() == 0, bad
    mount(page, {})
    assert page.locator(".app").count() == 0                                                         # none until one is set


# ---- states ----
def test_it_shows_that_it_is_loading_and_then_the_answer(page):
    mount(page, {"layout": "grid"}, tracked_answer(), delay=600)
    assert page.locator(".skeleton").count() == 1 and page.locator(".skeleton").get_attribute("aria-busy") == "true"
    assert page.locator(".tile").count() == 0
    page.wait_for_function(READY)
    assert page.locator(".skeleton").count() == 0 and page.locator(".tile").count() == 13


@pytest.mark.parametrize(
    ("error", "words"),
    [({"code": "unknown_command", "message": "Unknown command."}, "Update the Grocery Tracker integration to version 0.3.1 or later, then restart Home Assistant."),
     ({"code": "cannot_connect", "message": "Home Assistant could not reach the Grocery Tracker app."}, "Home Assistant could not reach the Grocery Tracker app."),
     ({"code": "invalid_format", "message": "value must be at most 20"}, "The card settings were not accepted: value must be at most 20."),
     ({}, "The Grocery Tracker card could not load.")],
)
def test_each_way_it_can_fail_says_so_in_words_and_offers_another_go(page, error, words):
    mount(page, {}, tracked_answer(), error=error)
    page.wait_for_selector(".state.error")
    assert page.locator(".state.error div").first.inner_text() == words
    assert page.locator(".state.error").get_attribute("role") == "alert"
    page.evaluate("(p) => { window.__good = p; window.__hass.callWS = async (m) => { window.__calls.push(m); return window.__good; }; }", tracked_answer())
    page.locator(".retry").click()
    page.wait_for_selector(".tile")
    assert page.locator(".state.error").count() == 0 and len(page.evaluate("window.__calls")) == 2


def test_nothing_to_show_says_why_in_words(page):
    cases = {"no_tracked": "You are not tracking anything yet. Add things to track in the Grocery Tracker app.", "none_seen": "Nothing you track is on this week's lists.",
             "no_products": "There are no products for this week yet."}
    for code, words in cases.items():
        payload = {**tracked_answer(), "sections": [], "empty": code, "not_seen": [], "more_items": 0}
        mount(page, {}, payload)
        assert texts(page, ".state") == [words], code


def test_an_answer_with_missing_or_odd_parts_still_draws_what_it_can(page):
    odd = {"view": "tracked", "title": "T", "sections": [None, "x", {"kind": "tracked", "title": "Half", "products": [None, {"price": "x"}, {"name": "No price"}, {"price": 2.0, "name": "Fine", "moved": "lots", "diff": "x"}],
                                                                  "history": "no", "change": "no", "more": "many"}, {"title": "No products"}], "more_items": "x", "not_seen": "x"}
    mount(page, {"layout": "grid"}, odd)
    assert texts(page, ".st") == ["Half", "No products"]
    assert page.locator(".tile").count() == 3 and page.locator(".badge").all_inner_texts() == ["$2.00"] and page.locator(".moved, .diff").count() == 0
    assert page.errors == []


# ---- keeping up to date ----
def test_it_refreshes_on_its_own_timer_and_not_when_home_assistant_sets_hass_again(page):
    page.clock.install()
    mount(page, {"refresh_minutes": 5})
    assert len(page.evaluate("window.__calls")) == 1
    page.evaluate("for (let i = 0; i < 60; i++) window.__card.hass = Object.assign({}, window.__hass)")       # what Home Assistant does on every state change
    assert len(page.evaluate("window.__calls")) == 1
    page.clock.run_for(5 * 60 * 1000 + 100)
    assert len(page.evaluate("window.__calls")) == 2
    page.evaluate("window.__card.remove()")
    page.clock.run_for(30 * 60 * 1000)
    assert len(page.evaluate("window.__calls")) == 2                                                  # a card that is gone no longer asks


def test_a_changed_setting_that_changes_the_answer_asks_again_and_a_changed_look_does_not(page):
    mount(page, {"view": "tracked", "layout": "grid"}, tracked_answer())
    page.evaluate("window.__card.setConfig({ type: 'custom:grocery-tracker-card', view: 'tracked', layout: 'scroll', tile_size: 'large', show_photos: false, title: 'Mine', captions: 'names' })")
    assert len(page.evaluate("window.__calls")) == 1 and page.locator(".title").inner_text() == "Mine"
    for change, expected in (({"matches": 3}, 2), ({"match_mode": "cheapest"}, 3), ({"max_items": 4}, 4), ({"view": "stores"}, 5)):
        page.evaluate("(change) => window.__card.setConfig({ type: 'custom:grocery-tracker-card', ...change })", {"view": "tracked", **change})
        page.wait_for_function(f"window.__calls.length === {expected}")


def test_an_answer_to_an_old_question_never_replaces_the_newer_one(page):
    mount(page, {"view": "stores"}, "manual")
    page.evaluate("window.__card.setConfig({ type: 'custom:grocery-tracker-card', view: 'tracked' })")
    assert page.evaluate("window.__resolvers.length") == 2
    page.evaluate("(p) => window.__resolvers[1].resolve(p)", tracked_answer())
    page.wait_for_selector(".tile")
    page.evaluate("(p) => window.__resolvers[0].resolve(p)", stores_answer())
    page.wait_for_timeout(200)
    assert texts(page, ".title") == ["Your tracked items"]


def test_a_refresh_that_fails_keeps_what_was_shown_and_says_so(page):
    mount(page, {"layout": "grid"})
    page.evaluate("() => { window.__hass.callWS = async () => { throw { code: 'cannot_connect', message: 'Home Assistant could not reach the Grocery Tracker app.' }; }; }")
    page.evaluate("window.__card._load()")
    page.wait_for_selector(".state.error")
    assert page.locator(".tile").count() == 13
    assert "Could not refresh: Home Assistant could not reach the Grocery Tracker app. Showing what was loaded earlier." in texts(page, ".state.error")[0]


# ---- the row ----
def test_the_arrows_float_over_the_photos_and_move_the_row_and_hide_at_the_ends(page):
    mount(page, {"layout": "scroll"}, width=420)
    mix = section(page, "mix")
    page.wait_for_function("window.__card.shadowRoot.querySelector('.arrow.next:not([hidden])') !== null")
    assert mix.locator(".arrow.next").is_visible() and mix.locator(".arrow.prev").is_hidden()
    wrap, arrow, photo = mix.locator(".rail-wrap").bounding_box(), mix.locator(".arrow.next").bounding_box(), mix.locator(".photo").first.bounding_box()
    assert arrow["x"] + arrow["width"] <= wrap["x"] + wrap["width"] + 1 and arrow["x"] > wrap["x"] + wrap["width"] / 2          # inside the row, at its right end
    assert arrow["height"] == pytest.approx(photo["height"], abs=2) and arrow["y"] == pytest.approx(photo["y"], abs=2)       # over the picture only
    mix.locator(".arrow.next").click()
    page.wait_for_function("(el) => el.scrollLeft > 100", arg=mix.locator(".rail").element_handle())
    assert mix.locator(".arrow.prev").is_visible()
    for _ in range(10):
        if mix.locator(".arrow.next").is_hidden():
            break
        mix.locator(".arrow.next").click()
        page.wait_for_timeout(450)
    assert mix.locator(".arrow.next").is_hidden() and mix.locator(".arrow.prev").is_visible()
    shot(page, "tracked_arrows")


def test_a_row_that_fits_has_no_arrows_and_a_grid_never_has_any(page):
    mount(page, {"layout": "scroll"}, width=1400)
    assert section(page, "toothpaste").locator(".arrow:visible").count() == 0
    mount(page, {"layout": "grid"}, width=520)
    assert page.locator(".arrow").count() == 0


def test_where_you_had_scrolled_to_is_kept_when_the_card_refreshes(page):
    mount(page, {"layout": "scroll"}, width=420)
    rail = section(page, "mix").locator(".rail")
    rail.evaluate("e => { e.scrollLeft = 150; }")
    page.wait_for_timeout(300)
    where = rail.evaluate("e => e.scrollLeft")                                                          # the browser snaps to a product, so this is where it settled
    assert where > 50
    page.evaluate("window.__card._load()")
    page.wait_for_timeout(300)
    assert section(page, "mix").locator(".rail").evaluate("e => e.scrollLeft") == pytest.approx(where, abs=2)


# ---- the editor ----
def editor(page, config):
    page.evaluate("""(config) => { const el = document.createElement('grocery-tracker-card-editor'); window.__events = [];
        el.addEventListener('config-changed', (e) => window.__events.push(e.detail.config)); el.setConfig(config); document.getElementById('stage').replaceChildren(el); window.__editor = el; }""", config)


def field(page, key):
    return page.locator(f"[data-key='{key}']")


def test_the_editor_shows_every_setting_with_its_current_value(page):
    editor(page, {"type": "custom:grocery-tracker-card", "view": "stores", "per": 4, "layout": "grid", "tile_size": "large", "show_photos": False, "title": "Groceries", "app_link": "/local_grocery_tracker",
                  "matches": 3, "match_mode": "cheapest", "max_items": 5, "captions": "names"})
    assert field(page, "view").input_value() == "stores" and field(page, "per").input_value() == "4" and field(page, "layout").input_value() == "grid"
    assert (field(page, "matches").input_value(), field(page, "match_mode").input_value(), field(page, "max_items").input_value(), field(page, "captions").input_value(),
            field(page, "tile_size").input_value()) == ("3", "cheapest", "5", "names", "large")
    assert field(page, "show_photos").is_checked() is False and field(page, "show_store").is_checked() is True and field(page, "title").input_value() == "Groceries"
    assert field(page, "app_label").input_value() == "" and field(page, "app_label").get_attribute("placeholder") == "Open Grocery Tracker"        # the default shows as a hint, not as typed text
    assert page.locator("[data-key]").count() == 16
    assert page.locator("[data-key='columns'], [data-key='show_history']").count() == 0                                                         # no longer settings
    shot(page, "editor_dark")


def test_the_editor_starts_with_the_defaults_a_new_card_uses(page):
    editor(page, {"type": "custom:grocery-tracker-card"})
    assert (field(page, "match_mode").input_value(), field(page, "matches").input_value(), field(page, "tile_size").input_value(), field(page, "captions").input_value()) == ("mixed", "8", "medium", "none")
    assert [o.get_attribute("value") for o in field(page, "match_mode").locator("option").all()] == ["mixed", "stores", "cheapest"]
    assert [o.get_attribute("value") for o in field(page, "tile_size").locator("option").all()] == ["small", "medium", "large"]
    assert [o.get_attribute("value") for o in field(page, "captions").locator("option").all()] == ["none", "names"]


def test_changing_a_setting_tells_home_assistant_the_whole_new_card_and_keeps_what_it_does_not_know(page):
    editor(page, {"type": "custom:grocery-tracker-card", "view": "auto", "something_else": [1, 2], "columns": 3})
    field(page, "layout").select_option("grid")
    assert page.evaluate("window.__events") == [{"type": "custom:grocery-tracker-card", "view": "auto", "something_else": [1, 2], "columns": 3, "layout": "grid"}]
    field(page, "tile_size").select_option("small")
    assert page.evaluate("window.__events[1].tile_size") == "small" and page.evaluate("window.__events[1].layout") == "grid"
    field(page, "match_mode").select_option("stores")
    assert page.evaluate("window.__events[2].match_mode") == "stores"


def test_numbers_are_brought_into_range_and_shown_that_way(page):
    editor(page, {"type": "custom:grocery-tracker-card"})
    for key, typed, saved in (("per", "99", 12), ("per", "0", 1), ("matches", "50", 20), ("matches", "", 8), ("max_items", "100", 30), ("refresh_minutes", "5000", 1440), ("per", "abc", 6),
                              ("matches", "2.6", 3)):
        field(page, key).evaluate("(e, v) => { e.value = v; }", typed)                                  # a number box refuses letters, so what it ends up holding is set directly
        field(page, key).dispatch_event("change")
        assert page.evaluate("window.__events.at(-1)")[key] == saved, (key, typed)
        assert field(page, key).input_value() == str(saved)


def test_an_empty_text_removes_the_setting_and_an_unusable_link_is_not_saved(page):
    editor(page, {"type": "custom:grocery-tracker-card", "title": "Mine", "app_link": "/local_grocery_tracker"})
    field(page, "title").fill(""); field(page, "title").blur()                                           # leaving a box is what makes the browser say it changed
    assert "title" not in page.evaluate("window.__events.at(-1)")
    count = len(page.evaluate("window.__events"))
    for bad in ("javascript:alert(1)", "//evil.example", "/a b"):
        field(page, "app_link").fill(bad); field(page, "app_link").blur()
        assert len(page.evaluate("window.__events")) == count, bad
        assert field(page, "app_link").evaluate("e => e.validationMessage") != ""
    field(page, "app_link").fill("https://ha.example.com/x"); field(page, "app_link").blur()
    assert page.evaluate("window.__events.at(-1)")["app_link"] == "https://ha.example.com/x"
    assert field(page, "app_link").evaluate("e => e.validationMessage") == ""


def test_what_is_being_typed_is_not_overwritten_when_home_assistant_sends_the_settings_back(page):
    editor(page, {"type": "custom:grocery-tracker-card", "title": "Mi"})
    field(page, "title").focus()
    page.keyboard.type("ne")
    page.evaluate("window.__editor.setConfig({ type: 'custom:grocery-tracker-card', title: 'Mi' })")                    # it echoes the older value while you are still typing
    assert field(page, "title").input_value() == "Mine"


def test_the_card_and_the_editor_agree_with_each_other(page):
    editor(page, {"type": "custom:grocery-tracker-card"})
    field(page, "view").select_option("tracked"); field(page, "matches").fill("3"); field(page, "matches").blur(); field(page, "match_mode").select_option("cheapest")
    config = page.evaluate("window.__events.at(-1)")
    mount(page, config)
    assert page.evaluate("window.__calls") == [{"type": "grocery_tracker/dashboard", "view": "tracked", "per": 6, "matches": 3, "mode": "cheapest", "items": 10}]


# ---- how it looks (looked at by eye: these just make the pictures) ----
def test_pictures_of_it_light_and_narrow(page):
    mount(page, {"app_link": "/local_grocery_tracker"}, width=1400)
    shot(page, "tracked_wide")
    mount(page, {"app_link": "/local_grocery_tracker"}, width=340, light=True)
    shot(page, "tracked_light_narrow")
    mount(page, {"view": "stores", "per": 8, "app_link": "/local_grocery_tracker"}, stores_answer(8), width=900)
    shot(page, "stores_scroll_wide")
    editor(page, {"type": "custom:grocery-tracker-card"})
    shot(page, "editor_default")
    assert page.errors == []
