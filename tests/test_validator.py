import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.validators import is_youtube_link, folder_is_writable


class ValidatorTests(unittest.TestCase):
    def test_normal_link(self):
        self.assertTrue(is_youtube_link("https://www.youtube.com/watch?v=abc123"))

    def test_short_link(self):
        self.assertTrue(is_youtube_link("https://youtu.be/abc123"))

    def test_music_link(self):
        self.assertTrue(is_youtube_link("https://music.youtube.com/watch?v=abc123"))

    def test_not_youtube(self):
        self.assertFalse(is_youtube_link("https://example.com/video"))

    def test_empty(self):
        self.assertFalse(is_youtube_link(""))

    def test_writable_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(folder_is_writable(os.path.join(tmp, "new")))


if __name__ == "__main__":
    unittest.main()