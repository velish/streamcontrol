# SPDX-License-Identifier: GPL-3.0-or-later
import ast, base64, json, logging, re, tempfile, unittest
from pathlib import Path
source=Path(__file__).with_name('streamcontrol.py')
names={'read_json','validate_volume','validate_profile','validate_config','load_config','validate_backup'}
tree=ast.parse(source.read_text()); tree.body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
ns=dict(Path=Path,json=json,logging=logging,re=re,base64=base64,MAX_IMPORT_BYTES=64)
exec(compile(tree,str(source),'exec'),ns)
class Release(unittest.TestCase):
    def test_volume(self):
        for v in (-1,151,True,'50'):
            with self.assertRaises(ValueError): ns['validate_volume']({'volume':v,'mute':False})
        ns['validate_volume']({'volume':150,'mute':False})
    def test_profile(self):
        with self.assertRaises(ValueError): ns['validate_profile']({'apps':[], 'routes':{},'sink':{},'source':{}})
    def test_policy(self):
        with self.assertRaises(ValueError): ns['validate_config']('routing-policy.json',{'mode':[]})
    def test_preferences(self):
        for v in ({'appearance':[]},{'microphone_monitoring':'true'},{'appearance':{'range':'bad'}}):
            with self.assertRaises(ValueError): ns['validate_config']('preferences.json',v)
    def test_size(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'settings.json'; p.write_bytes(b' '*65)
            with self.assertRaises(ValueError): ns['read_json'](p)
    def test_bad_startup(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'settings.json'; p.write_text('[]')
            self.assertEqual(ns['load_config'](p,{}),{}); self.assertEqual(p.read_text(),'[]')
    def test_backup(self):
        self.assertEqual(ns['validate_backup']({'format':1,'files':{'settings.json':{}}}),({'settings.json':{}},{}))
        with self.assertRaises(ValueError): ns['validate_backup']({'format':1,'files':{'../bad':{}}})
    def test_icon_dimensions(self):
        raw=b'\x89PNG\r\n\x1a\n'+b'\x00\x00\x00\x0dIHDR'+(9999).to_bytes(4,'big')+(1).to_bytes(4,'big')
        with self.assertRaises(ValueError): ns['validate_backup']({'format':1,'files':{'settings.json':{}},'icons':{'a'*64+'.png':base64.b64encode(raw).decode()}})
