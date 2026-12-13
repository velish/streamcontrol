# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import game_icons as g
class Locations(unittest.TestCase):
    def test_inactive_steam(self):
        with tempfile.TemporaryDirectory() as d:
            h=Path(d); p=h/'.local/share/Steam/steamapps/common/Example Game'; p.mkdir(parents=True)
            (p.parent.parent/'appmanifest_42.acf').write_text('"AppState" { "name" "Example Game" "installdir" "Example Game" }')
            self.assertEqual(g.location_directory('application.name:Example Game',[],h),(str(p),'Steam installation manifest'))
    def test_inactive_desktop(self):
        with tempfile.TemporaryDirectory() as d:
            h=Path(d); p=h/'app'; p.mkdir(); a=h/'.local/share/applications'; a.mkdir(parents=True)
            (a/'example.desktop').write_text('[Desktop Entry]\nName=Example Unique App\nExec=/bin/true\nPath='+str(p)+'\n')
            self.assertEqual(g.location_directory('application.name:Example Unique App',[],h),(str(p),'Desktop registration'))
    def test_inactive_bottle(self):
        with tempfile.TemporaryDirectory() as d:
            h=Path(d); p=h/'.local/share/bottles/bottles/Test/drive_c/Program Files/Example Unique Game'; p.mkdir(parents=True)
            self.assertEqual(g.location_directory('application.name:Example Unique Game.exe',[],h),(str(p),'Wine / Bottles installation folder'))
    def test_active(self):
        with patch.object(g,'local_directory',return_value=Path('/tmp')):
            self.assertEqual(g.location_directory('application.name:Example',[{}]),('/tmp','Active audio stream'))
    def test_notification(self):
        self.assertIsNone(g.location_directory('media.role:notification',[]))
if __name__=='__main__': unittest.main()
