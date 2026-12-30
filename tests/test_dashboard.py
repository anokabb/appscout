import unittest

from appscout.dashboard import safe_image_url


class ImageUrlTests(unittest.TestCase):
    def test_allows_apple_cdn(self):
        u = "https://is1-ssl.mzstatic.com/image/thumb/x/512x512bb.jpg"
        self.assertEqual(safe_image_url(u), u)

    def test_blocks_other_hosts_and_schemes(self):
        for bad in ("http://is1-ssl.mzstatic.com/a.jpg", "https://evil.com/a.jpg",
                    "https://mzstatic.com.evil.com/a.jpg", "javascript:alert(1)", "", None):
            self.assertEqual(safe_image_url(bad), "")


if __name__ == "__main__":
    unittest.main()
