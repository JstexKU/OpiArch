# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
from pathlib import Path
import tempfile
import unittest
root=Path(__file__).resolve().parents[1]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,root/path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
image=load("image","security/audit-image.py")
advisories=load("advisories","security/audit-advisories.py")
class Audit(unittest.TestCase):
    def test_desc(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"desc"
            p.write_text("%NAME%\nexample\n\n%LICENSE%\nMIT\nGPL-2.0-only\n")
            self.assertEqual(image.desc_fields(p)["LICENSE"],["MIT","GPL-2.0-only"])
    def test_touch_desktop_dependencies(self):
        phosh={"name":"phosh","version":"0.59.0-1","depends":["gnome-shell>=51","gnome-session"],"reason":"0"}
        shell={"name":"gnome-shell","version":"1:51.2-1","reason":"1"}
        session={"name":"gnome-session","version":"51.0-1","reason":"1"}
        findings,evidence=image.desktop_policy([phosh,shell,session],"touch")
        self.assertEqual(findings,[])
        self.assertEqual({e["name"] for e in evidence},{"gnome-shell","gnome-session"})
        self.assertTrue(image.desktop_policy([phosh,shell,session],"base")[0])
        self.assertTrue(image.desktop_policy([phosh,dict(shell,reason="0")],"touch")[0])
        self.assertTrue(image.desktop_policy([dict(phosh,depends=[]),shell],"touch")[0])
        self.assertTrue(image.desktop_policy([phosh,shell,{"name":"plasma-meta"}],"touch")[0])
        self.assertTrue(image.desktop_policy([phosh,shell,{"name":"xfce4-session"}],"touch")[0])
    def test_advisory_scope(self):
        def cmp(a,b): return (int(a)>int(b))-(int(a)<int(b))
        inv={"packages":[{"name":"foo","version":"2","base":"foo"},
                         {"name":"linux-opiarch","version":"2","base":"linux"},
                         {"name":"unknown","version":"1"}]}
        feed=[{"name":"AVG-test","packages":["foo","linux"],"affected":"3","fixed":"4","status":"Fixed"},
              {"name":"AVG-fixed","packages":["foo"],"fixed":"1","status":"Fixed"}]
        r=advisories.screen(inv,feed,cmp)
        self.assertEqual([x["group"] for x in r["potential_findings"]],["AVG-test"])
        self.assertEqual(len(r["unmapped"]),2)
        with self.assertRaises(ValueError): advisories.screen(inv,[],cmp)
if __name__=="__main__": unittest.main()
