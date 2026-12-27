"""Static plugin adapters. All edits are confined to UI nodes of a staged copy."""
import re, json, os, html, subprocess, hashlib
from pathlib import Path
from collections import defaultdict
import catalog as c

def installed():
    base=Path(os.environ.get("ORCA_PLUGINS",Path(os.environ.get("APPDATA",Path.home()/".config"))/"orca/plugins"))
    profile=Path(os.environ.get("DSH_HOME",Path.home()/".dsh"))/"profiles"/os.environ.get("DSH_PROFILE","desktop")
    paths={}
    if (base/"plugins.lock.json").exists():
        for key,row in c.read(base/"plugins.lock.json")["plugins"].items():
            if not re.fullmatch(r"[\w.-]+",key) or not re.fullmatch("[a-f0-9]{64}",row["contentHash"]):continue
            p=base/key/row["contentHash"]
            if not (p/"orca-plugin.json").is_file():continue
            m=c.read(p/"orca-plugin.json")
            if m.get("main") or any(m.get("contributes",{}).get(t) for t in ["panels","customEditors","commands","settings"]):
                paths[key]=p
    if (profile/"package.json").is_file():
        for name in c.read(profile/"package.json").get("dependencies",{}):
            if not re.fullmatch(r"(?:@[\w-]+/)?[\w.-]+",name):continue
            p=profile/"node_modules"/name
            if (p/"package.json").is_file():paths[name]=p
    return dict(sorted(paths.items(),key=lambda x:(x[0] not in c.SUPPORTED,x[0])))

def scan(path,host):
    js=c.ROOT/"scan.cjs"
    if not (c.ROOT/".local/ast/node_modules/typescript").exists():
        raise ValueError("Для новых форматов запусти install.ps1 с установленным Node.js")
    run=subprocess.run(["node",str(js),str(path),host],capture_output=True,timeout=60)
    c.check(not run.returncode,run.stderr.decode("utf8","replace")[:400])
    return json.loads(run.stdout)

def dsh_table(key,path,r):
    ns=r["namespaces"]
    namespace=ns.get("LOCALE_NS") or ns.get("I18N_NS") or ns.get("NS") or ns.get("namespace")
    if key=="dsh-handoff-session":namespace="session-handoff"
    groups=defaultdict(dict)
    for name,obj in r["dicts"]:
        if name.startswith("en$") and key=="dsh-config-manager":
            ix=int(name[3:])
            n={20:"SYNC_NS",3:"MARKET_NS",2:"RECOVERY_NS",1:"HISTORY_NS"}.get(ix,"NS")
            if n in ns:groups[ns[n]].update(obj)
    if not groups and namespace:
        rows=[v for n,v in r["dicts"] if n in ("en","EN","UI_en","enUS")]
        if rows:groups[namespace]=max(rows,key=len)
    eng={};ru={}
    files=path.parents[1] if key.startswith("@") else path.parent
    pack=files/"@goodandready/dsh-russian-lang/lib/locales/plugins"
    ext={}
    for f in pack.glob("*.json"):
        data=c.read(f)
        for n in groups:
            if n in data:ext.setdefault(n,{}).update(data[n])
    for n,rows in groups.items():
        native=max((v for a,v in r["dicts"] if a in ("ru","RU","UI_ru","ruRU")),key=len,default={})
        for token,s in rows.items():
            if not s.strip() or token in ("__proto__","constructor","prototype"):continue
            full=n+"."+token
            eng[full]=s
            value=native.get(token,ext.get(n,{}).get(token))
            if c.valid(s,value) and (value!=s or not re.search("[a-z]{3}",s)):ru[full]=value
    return eng,ru

def metadata(m):
    for group in ("panels","commands","customEditors","settings","statusBarItems"):
        for i,item in enumerate(m.get("contributes",{}).get(group,[])):
            if not isinstance(item,dict):continue
            for field in ("title","description","placeholder"):
                if isinstance(item.get(field),str) and item[field].strip():
                    yield "manifest/"+group+"/"+str(item.get("id",item.get("key",i)))+"/"+field,item,field

def plan(key,path):
    host="orca" if (path/"orca-plugin.json").is_file() else "dsh"
    result=scan(path,host)
    if host=="dsh":
        src,ru=dsh_table(key,path,result)
        return src,ru,[],host
    m=c.read(path/"orca-plugin.json")
    src={k:obj[f] for k,obj,f in metadata(m)}
    ranges=[]
    git=path/"panel/locales/es.json"
    if key=="satangbudsai.git-control" and git.is_file():
        src.update({"git/"+v:v for v in c.read(git) if v.strip()})
    else:
        for rel,a,b,v,kind,ident in result["ranges"]:
            if key=="drecchia.telegram-bridge" and rel=="src/i18n.ts":continue
            if re.search(r'^(?:[\w-]+[./:@\\])+\S+$|^[\w]+-[a-z]+$|^https?:',v):continue
            src[ident]=v
            ranges.append([rel,a,b,v,kind,ident])
    return src,{},ranges,host

def js_string(v):
    return json.dumps(v,ensure_ascii=True).replace("<","\\u003c").replace(">","\\u003e")

def patch(p,out):
    source,_,ranges,host=plan(p.key,out)
    c.check(source==p.src,"Исходный словарь изменился")
    if host=="dsh":
        c.write(out/("plugin-locale."+p.lang+".json"),p.dst)
        return
    f=out/"orca-plugin.json"
    m=c.read(f)
    for k,obj,field in metadata(m):
        if k in p.dst:obj[field]=p.dst[k]
    c.write(f,m)
    if p.key=="satangbudsai.git-control":
        data={p.src[k]:v for k,v in p.dst.items() if k.startswith("git/")}
        for f in [out/"panel/sidebar.html",out/"panel/graph.html"]:
            text=f.read_text("utf8")
            code=js_string(p.lang)
            text=c.once(text,"const DICT = LOCALES[LANG] || {}","const DICT = LANG === 'en' ? "+js_string(data)+" : LOCALES[LANG] || {}")
            text=c.once(text,"['en', 'English']", "['en', "+js_string("Русский" if p.lang=="ru" else p.lang)+"]")
            f.write_text(text,"utf8")
    files=defaultdict(dict)
    for rel,start,end,v,kind,ident in ranges:
        if ident not in p.dst or p.dst[ident]==v:continue
        value=p.dst[ident]
        if kind=="html":repl=html.escape(value,quote=False)
        elif kind=="attr":repl=ident.split("|")[1]+'="'+html.escape(value)+'"'
        elif kind=="jsx":repl="{"+js_string(value)+"}"
        elif kind=="jsxattr":repl="{"+js_string(value)+"}"
        else:repl=js_string(value)
        files[rel][start,end]=repl
    for rel,edits in files.items():
        file=out/rel
        c.check(file.resolve().is_relative_to(out.resolve()),"Неожиданный путь")
        raw=file.read_bytes().decode("utf8").encode("utf-16le")
        last=0;parts=[]
        for (start,end),v in sorted(edits.items()):
            c.check(last<=start*2<end*2<=len(raw),"Перекрывающиеся фразы")
            parts.extend([raw[last:start*2],v.encode("utf-16le")])
            last=end*2
        parts.append(raw[last:])
        file.write_bytes(b"".join(parts).decode("utf-16le").encode("utf8"))
