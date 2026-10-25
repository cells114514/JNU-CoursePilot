"""Run with: python -m unittest discover -s tests -v"""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import export_schedule_pdf as pdf


class FontTests(unittest.TestCase):
    def test_windows_respects_system_and_user_locations(self):
        with patch.dict(os.environ, {'WINDIR': 'D:/Windows', 'LOCALAPPDATA': 'D:/User/Local'}), patch.object(pdf.platform, 'system', return_value='Windows'):
            self.assertEqual(pdf.font_directories(), [Path('D:/Windows/Fonts'), Path('D:/User/Local/Microsoft/Windows/Fonts')])

    def test_macos_locations(self):
        with patch.object(pdf.platform, 'system', return_value='Darwin'):
            self.assertIn(Path('/System/Library/Fonts'), pdf.font_directories())
            self.assertIn(Path.home() / 'Library/Fonts', pdf.font_directories())

    def test_linux_respects_xdg(self):
        with patch.dict(os.environ, {'XDG_DATA_HOME': '/tmp/jnu-user-data'}), patch.object(pdf.platform, 'system', return_value='Linux'):
            roots = pdf.font_directories()
            self.assertIn(Path('/usr/share/fonts'), roots)
            self.assertIn(Path('/tmp/jnu-user-data/fonts'), roots)
            self.assertIn(Path.home() / '.fonts', roots)

    def test_nested_linux_font_discovery_excludes_latin_fonts(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True), patch.object(pdf, 'font_directories', return_value=[Path(directory)]):
            root = Path(directory) / 'truetype/wqy'
            root.mkdir(parents=True)
            expected = root / 'wqy-zenhei.ttc'
            expected.touch()
            (root / 'DejaVuSans.ttf').touch()
            self.assertEqual(list(pdf.font_candidates()), [expected])

    def test_explicit_font_path_is_exclusive(self):
        with patch.dict(os.environ, {'JNU_PDF_FONT': '~/Custom Font.ttf'}):
            self.assertEqual(list(pdf.font_candidates()), [Path.home() / 'Custom Font.ttf'])

    def test_unsupported_or_non_chinese_font_falls_back(self):
        valid = SimpleNamespace(face=SimpleNamespace(charToGlyph={ord(c): 1 for c in '课程表周一学'}))
        latin = SimpleNamespace(face=SimpleNamespace(charToGlyph={65: 1}))
        with patch.object(pdf, 'font_candidates', return_value=iter([Path('bad.otf'), Path('latin.ttf'), Path('wqy-zenhei.ttc')])), patch.object(pdf, 'TTFont', side_effect=[pdf.TTFError('CFF unsupported'), latin, valid]), patch.object(pdf.pdfmetrics, 'getRegisteredFontNames', return_value=[]), patch.object(pdf.pdfmetrics, 'registerFont') as register:
            self.assertTrue(pdf.register_chinese_font().startswith('JNUSchedule_'))
            register.assert_called_once_with(valid)

    def test_missing_font_error_explains_linux_and_custom_path(self):
        with patch.object(pdf, 'font_candidates', return_value=iter([])), patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, 'fonts-wqy-zenhei.*JNU_PDF_FONT'):
                pdf.register_chinese_font()

    def test_invalid_explicit_font_reports_path(self):
        with patch.dict(os.environ, {'JNU_PDF_FONT': '/missing/font.ttf'}), patch.object(pdf, 'TTFont', side_effect=pdf.TTFError('missing')), patch.object(pdf.pdfmetrics, 'getRegisteredFontNames', return_value=[]):
            with self.assertRaisesRegex(RuntimeError, '/missing/font.ttf'):
                pdf.register_chinese_font()


if __name__ == '__main__':
    unittest.main()
