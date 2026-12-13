# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline tests of actual recovery helpers; no Qt or audio server required."""
import ast, pathlib, tempfile, os, shutil, json, unittest
from unittest.mock import patch
source=pathlib.Path(__file__).with_name('streamcontrol.py')
names={'atomic_json','atomic_bytes','replace_files','run_reversible'}
tree=ast.parse(source.read_text()); tree.body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
ns={'Path':pathlib.Path,'tempfile':tempfile,'os':os,'shutil':shutil,'json':json}; exec(compile(tree,str(source),'exec'),ns)
class Recovery(unittest.TestCase):
    def test_success(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); a=p/'a'; a.write_bytes(b'old'); ns['replace_files']({a:b'new'},p/'rollback'); self.assertEqual(a.read_bytes(),b'new')
    def test_failed_write(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); a=p/'a'; b=p/'b'; c=p/'c'; a.write_bytes(b'old'); c.write_bytes(b'original'); real=ns['atomic_bytes']; count=[0]
            def fail(t,v):
                count[0]+=1; real(t,v)
                if count[0]==3: raise OSError('injected failure after replacement')
            with patch.dict(ns,atomic_bytes=fail):
                with self.assertRaises(OSError): ns['replace_files']({a:b'new',b:b'new',c:b'new'},p/'rollback')
            self.assertEqual(a.read_bytes(),b'old'); self.assertFalse(b.exists()); self.assertEqual(c.read_bytes(),b'original')
    def test_reverse_order(self):
        state=[]
        def fail(): state.append(2); raise OSError('injected command failure')
        with self.assertRaises(OSError): ns['run_reversible']([(lambda:state.append(1),lambda:state.remove(1)),(fail,lambda:state.remove(2))])
        self.assertEqual(state,[])
    def test_rollback_failure(self):
        def fail(): raise OSError('injected')
        with self.assertRaisesRegex(RuntimeError,'rollback incomplete'): ns['run_reversible']([(fail,fail)])
if __name__=='__main__': unittest.main()
