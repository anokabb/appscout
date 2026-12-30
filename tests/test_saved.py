import tempfile
import unittest
from pathlib import Path

from appscout.dashboard import safe_image_url
from appscout.saved import SavedStore, clean_entry

IMG = "https://is1-ssl.mzstatic.com/image/thumb/x/512x512bb.jpg"


class SavedTests(unittest.TestCase):
    def test_clean_entry_whitelists_and_limits(self):
        e = clean_entry({"idea": {"app_id": 5, "name": "A" * 900, "url": "javascript:alert(1)", "icon_url": "http://evil/x.png",
                                  "screenshots": [IMG, "https://evil.com/a.png"], "reasons": ["ok", 3], "extra": "dropped"},
                         "status": "hacked", "notes": "n" * 9000}, safe_image_url)
        self.assertEqual(e["app_id"], 5)
        self.assertEqual(len(e["name"]), 600)
        self.assertEqual(e["url"], "")
        self.assertEqual(e["icon_url"], "")
        self.assertEqual(e["screenshots"], [IMG])
        self.assertEqual(e["reasons"], ["ok"])
        self.assertEqual(e["status"], "idea")
        self.assertEqual(len(e["notes"]), 4000)
        self.assertNotIn("extra", e)

    def test_requires_app_id(self):
        with self.assertRaises(ValueError):
            clean_entry({"idea": {"name": "x"}}, safe_image_url)

    def test_store_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            st = SavedStore(Path(d) / "saved.json")
            st.upsert(clean_entry({"idea": {"app_id": 1, "name": "one"}}, safe_image_url))
            st.upsert(clean_entry({"idea": {"app_id": 2, "name": "two"}}, safe_image_url))
            st.upsert(clean_entry({"idea": {"app_id": 1, "name": "one"}, "status": "building"}, safe_image_url))
            items = st.load()
            self.assertEqual([i["app_id"] for i in items], [1, 2])
            self.assertEqual(items[0]["status"], "building")
            st.remove(1)
            self.assertEqual([i["app_id"] for i in st.load()], [2])


if __name__ == "__main__":
    unittest.main()
