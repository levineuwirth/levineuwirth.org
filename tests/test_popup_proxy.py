"""The popup proxies (nginx/popup-proxy.conf) and the addresses popups.js
asks them for are one list kept in two places: a location nothing asks for
is a door left open, and an address no location answers is a popup that
always fails. The file once pointed at popups.js by line number, which
drifted (audit 2026-12-08, W15); this holds the two to each other."""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONF = ROOT / "nginx" / "popup-proxy.conf"
SCRIPT = ROOT / "engine" / "static" / "js" / "popups.js"


def locations() -> set[str]:
    """Each proxy location's path, but the catch-all that answers 404."""
    found = re.findall(r"^location (?:=|\^~) (/proxy/\S+) \{", CONF.read_text(encoding="utf-8"), re.M)
    return {path for path in found if path != "/proxy/"}


def requested() -> set[str]:
    """The /proxy/ addresses popups.js builds, up to where the variable part
    (an id, a path, a query) is appended."""
    found = re.findall(r"'(/proxy/[^'?]*)", SCRIPT.read_text(encoding="utf-8"))
    return set(found)


class PopupProxy(unittest.TestCase):
    def test_every_proxy_location_is_one_popups_js_asks_for(self):
        asked = requested()
        for path in sorted(locations()):
            with self.subTest(location=path):
                self.assertTrue(any(a == path or a.startswith(path) for a in asked),
                                f"no request in popups.js reaches {path}")

    def test_every_address_popups_js_asks_for_has_a_location(self):
        places = locations()
        for address in sorted(requested()):
            with self.subTest(address=address):
                self.assertTrue(any(address == p or (p.endswith("/") and address.startswith(p))
                                    for p in places),
                                f"popup-proxy.conf has no location for {address}")

    def test_the_lists_are_not_empty(self):
        # A pattern that stopped matching would pass the two above vacuously.
        self.assertGreaterEqual(len(locations()), 4)
        self.assertGreaterEqual(len(requested()), 4)


if __name__ == "__main__":
    unittest.main()
