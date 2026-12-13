# SPDX-License-Identifier: GPL-3.0-or-later
import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import game_icons as g
class LocalFiles(unittest.TestCase):
    def test_windows(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d); exe=home/'.wine/drive_c/Game/game.exe'; exe.parent.mkdir(parents=True); exe.touch()
            with patch.object(g,'process_info',return_value=({},[r'C:\Game\game.exe'])):
                self.assertEqual(g.local_directory({},home),exe.parent)
    def test_steam(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d); root=home/'.local/share/Steam'; folder=root/'steamapps/common/Game'; folder.mkdir(parents=True)
            (root/'steamapps/appmanifest_42.acf').write_text('"AppState" { "installdir" "Game" }')
            with patch.object(g,'process_info',return_value=({},[])):
                self.assertEqual(g.local_directory({'steam.app.id':'42'},home),folder)
    def test_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(g.local_directory({'application.process.binary':'unknown.exe'},Path(d)))
if __name__=='__main__': unittest.main()
