import unittest
from unittest.mock import patch
import updater

class UpdaterTests(unittest.TestCase):
    def test_version_parsing(self):
        self.assertGreater(updater._version('v5.11.0'), updater._version('5.10.0'))
        self.assertEqual(updater._version('5.10.0'), (5, 10, 0))

    def test_latest_release_finds_expected_asset(self):
        payload = {
            'tag_name': 'v5.11.0', 'body': 'Bug fixes',
            'assets': [{'name': updater.ASSET_NAME, 'browser_download_url': 'https://github.com/example/app.exe', 'size': 2000000}]
        }
        with patch.object(updater, '_request', return_value=__import__('json').dumps(payload).encode()):
            result = updater.check_latest()
        self.assertTrue(result['is_newer'])
        self.assertEqual(result['version'], '5.11.0')
        self.assertEqual(result['url'], 'https://github.com/example/app.exe')

    def test_missing_exe_asset_is_reported(self):
        payload = {'tag_name': 'v5.11.0', 'assets': []}
        with patch.object(updater, '_request', return_value=__import__('json').dumps(payload).encode()):
            with self.assertRaisesRegex(ValueError, 'нет файла'):
                updater.check_latest()

if __name__ == '__main__':
    unittest.main()
