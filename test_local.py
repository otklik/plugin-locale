import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
import catalog as c
from providers import Provider
import orca_host

class Endpoint(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,data):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())
    def do_GET(self):
        self.send({"/v1/models":{"data":[{"id":"test"}]},"/api/tags":{"models":[{"name":"test"}]}}[self.path])
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert json.loads(body["messages"][1]["content"])=={"k":"Hello {n}"}
        if body["model"]=="fenced":
            msg={"content":"```json\n"+json.dumps({"k":"Привет {n}"})+"\n```"}
        else:
            msg={"content":json.dumps({"k":"Bonjour {n}" if body["model"]=="test" else "Bonjour"})}
        self.send({"/v1/chat/completions":{"choices":[{"message":msg}]},"/api/chat":{"message":msg}}[self.path])

class Test(unittest.TestCase):
    def test_profile(self):
        from manager import profile_override
        base=b"- id: locale\n  config: {preference: ru}\n"
        val={"tab.context":"Контекст"}
        raw=profile_override(base,val)
        self.assertTrue(raw.startswith(base))
        self.assertEqual(raw,profile_override(raw,val))
        tail=b"- id: other\n"
        self.assertTrue(profile_override(raw+tail,{"tab.context":"Контекст!"}).endswith(tail))
        multi=profile_override(raw,{"dsh-obsidian.title":"Obsidian"},namespaces=["dsh-obsidian"])
        self.assertIn(b"dsh-context.tab.context",multi)
        self.assertIn(b"dsh-obsidian.title",multi)
        with self.assertRaises(ValueError): profile_override(b"- id: dsh-russian-lang",val)

    def test_servers(self):
        with ThreadingHTTPServer(("127.0.0.1",0),Endpoint) as srv:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                for kind,url in [("Ollama",""),("OpenAI-compatible","/v1")]:
                    api=Provider(kind,"http://127.0.0.1:"+str(srv.server_port)+url)
                    self.assertEqual(api.models(),["test"])
                    self.assertEqual(api.translate("test","fr",{"k":"Hello {n}"}),{"k":"Bonjour {n}"})
                    self.assertEqual(api.translate("fenced","ru",{"k":"Hello {n}"},context={"plugin":"demo","host":"orca","glossary":{"Hello":"Привет"}}),{"k":"Привет {n}"})
                    with self.assertRaises(ValueError):api.translate("bad","fr",{"k":"Hello {n}"})
            finally:srv.shutdown()

    def test_rules(self):
        for url in ["http://example.com","https://user:pass@example.com","https://example.com/?token=abc"]:
            with self.assertRaises(ValueError):Provider("Ollama",url)
        self.assertFalse(c.valid("{n} {n}","{n}"))
        with self.assertRaises(ValueError):c.locale("../../x")

    def test_catalog(self):
        with tempfile.TemporaryDirectory() as d,patch.object(c,"DATA",Path(d)/"data"):
            root=Path(d)/"source"
            (root/"lib").mkdir(parents=True)
            c.write(root/"package.json",dict(version="1"))
            f=root/"lib/client.js"
            original='let m={de:{},en:{"tab.context":\x60Hi\x60},es:{"tab.context":\x60Hola\x60}};e.locale.register(hC,m)'
            f.write_text(original)
            p=c.Project(c.DSH,root,"fr")
            p.save({"tab.context":"Salut"})
            p=c.Project(c.DSH,root,"fr")
            self.assertIn("Salut",(p.build()/"lib/client.js").read_text())
            self.assertEqual(f.read_text(),original)
            f.write_text(original.replace("Hi","Hello"))
            self.assertFalse(c.Project(c.DSH,root,"fr").dst)
            with self.assertRaises(ValueError):p.build()

    def test_cancel_rolls_back(self):
        with tempfile.TemporaryDirectory() as d,patch.object(c,"DATA",Path(d)):
            key=c.METER
            items={key:{"isDev":False,"status":"running"}}
            order=[]
            def call(*args):
                order.append(args[0])
                if args[0]=="inspect":return dict(valid=True,plugin={"pluginKey":"local.context-meter"})
                if args[0]=="disable":items[key]["status"]="disabled"
            def action(args,ask):
                if args[0]=="dev":raise ValueError("cancel")
                items[key]["status"]="running"
            class Fake:
                path=Path(d)
                host="orca"
                def build(self):return c.DATA/"builds"/key/"ru"
            project=Fake()
            project.key=key
            with patch.object(c,"paths",return_value={key:project.path}),patch.object(orca_host,"listing",return_value=items),patch.object(orca_host,"call",side_effect=call),patch.object(orca_host,"confirm_call",side_effect=action):
                with self.assertRaisesRegex(ValueError,"cancel"):orca_host.preview(project,lambda _:True)
                self.assertEqual(items[key]["status"],"running")
                self.assertFalse(orca_host.state(key).exists())

    def test_same_key_orca_preview_and_restore(self):
        with tempfile.TemporaryDirectory() as d,patch.object(c,"DATA",Path(d)):
            key="stablyai.orca-docx"
            items={key:{"isDev":False,"status":"idle"}}
            def call(*args):
                if args[0]=="inspect":return dict(valid=True,plugin={"pluginKey":key})
                if args[0]=="disable":items[key]["status"]="disabled"
                if args[0]=="dev" and args[1]=="unload":items[key]={"isDev":False,"status":"disabled"}
            def action(args,ask):
                if args[0]=="dev":items[key]={"isDev":True,"status":"idle"}
                elif args[0]=="enable":items[key]={"isDev":False,"status":"idle"}
            class Fake:
                path=Path(d)
                host="orca"
                def build(self):return c.DATA/"builds"/key/"ru"
            project=Fake()
            project.key=key
            with patch.object(c,"paths",return_value={key:project.path}),patch.object(orca_host,"listing",return_value=items),patch.object(orca_host,"call",side_effect=call),patch.object(orca_host,"confirm_call",side_effect=action):
                orca_host.preview(project,lambda _:True)
                self.assertTrue(items[key]["isDev"])
                self.assertTrue(orca_host.state(key).exists())
                orca_host.restore(key,lambda _:True)
                self.assertFalse(items[key]["isDev"])
                self.assertEqual(items[key]["status"],"idle")
                self.assertFalse(orca_host.state(key).exists())

if __name__=="__main__":unittest.main()
