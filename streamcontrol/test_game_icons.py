# SPDX-License-Identifier: GPL-3.0-or-later
import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import game_icons as g
class Icons(unittest.TestCase):
    def test_vdf(self):
        self.assertEqual(g.vdf('"AppState" { "name" "Game" }')['AppState']['name'],'Game')
    def test_discovery_cache(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d); root=home/'.local/share/Steam'; (root/'steamapps').mkdir(parents=True); (root/'appcache/librarycache').mkdir(parents=True)
            (root/'steamapps/appmanifest_42.acf').write_text('"AppState" { "name" "Test Game" }')
            (root/'appcache/librarycache/42_icon.png').write_bytes(b'\x89PNG\r\n\x1a\nfixture')
            with patch.object(g,'process_info',return_value=({},[])):
                name,path=g.resolve('key',{'steam.app.id':'42'},home/'cache',home)
            self.assertEqual(name,'Test Game'); self.assertEqual(g.cached('key',home/'cache'),(name,path))
    def test_missing(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d); self.assertEqual(g.resolve('key',{},home/'cache',home),(None,None))
    def test_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d); prefix=home/'compatdata/42'; exe=prefix/'pfx/drive_c/Game/game.exe'; exe.parent.mkdir(parents=True); exe.touch()
            with patch.object(g,'process_info',return_value=({'STEAM_COMPAT_DATA_PATH':str(prefix)},[r'C:\Game\game.exe'])):
                self.assertEqual(g.discover({},home)[2],exe)
    def test_bottles_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d); exe=home/'.local/share/bottles/bottles/Test/drive_c/Game/game.exe'; exe.parent.mkdir(parents=True); exe.touch()
            with patch.object(g,'process_info',return_value=({'BOTTLE_NAME':'Test'},[r'C:\Game\game.exe'])):
                self.assertEqual(g.discover({},home)[2],exe)
    def test_source_and_stats(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d); root=home/'.local/share/Steam'; (root/'appcache/librarycache').mkdir(parents=True)
            (root/'appcache/librarycache/42_icon.png').write_bytes(b'\x89PNG\r\n\x1a\nfixture')
            with patch.object(g,'process_info',return_value=({},[])):
                g.resolve('key',{'steam.app.id':'42'},home/'cache',home)
            self.assertEqual(g.cache_source('key',home/'cache'),'Steam library artwork')
            self.assertEqual(g.cache_stats(home/'cache')[0],1)
            self.assertGreater(g.cache_stats(home/'cache')[1],0)
if __name__=='__main__': unittest.main()
