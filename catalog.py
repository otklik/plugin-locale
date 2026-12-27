"""Build localized copies. Never load plugin code into the manager."""
import ast, json, os, re, shutil, tempfile
from pathlib import Path
from collections import Counter

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get("PLUGIN_LOCALE_HOME",ROOT/".local"/"catalog"))
METER="ellebam.context-meter"
SKILL="brodesigns.skill-usage"
DSH="dsh-context"
SUPPORTED=(METER,SKILL,DSH)

def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))

def write(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile("w",dir=p.parent,delete=False,encoding="utf8") as f:
        json.dump(obj,f,ensure_ascii=False,indent=2)
    os.replace(f.name,p)

def check(ok,msg):
    if not ok: raise ValueError(msg)

def locale(code):
    check(re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*",code) and code!="en","Нужен код целевого языка, например ru или pt-BR")
    return code

def paths():
    from adapters import installed
    return installed()

def once(s,old,new):
    check(s.count(old)==1,"Формат плагина изменился. Не найден уникальный фрагмент "+old[:38])
    return s.replace(old,new,1)

def segment(s,start,end):
    check(s.count(start)==1 and end in s.split(start)[1],"Структура словаря изменилась")
    return s.split(start)[1].split(end,1)[0]

def extract(key,path,language="en"):
    if key==DSH:
        src=(path/"lib/client.js").read_text("utf8")
        bounds={"en":("en","es"),"ru":("ru","zh")}
        lang,nxt=bounds[language]
        body=segment(src,'},'+lang+':{"tab.context":','},'+nxt+':{"tab.context"')
        body='"tab.context":'+body
        pat=re.compile(r'(?:"([\w.-]+)"|(\w+)):\x60((?:\\.|[^\x60\\])*)\x60(?:,|$)',re.S)
        rows={}
        pos=0
        for match in pat.finditer(body):
            check(match.start()==pos,"Неподдерживаемая строка DSH "+str(pos))
            pos=match.end()
            name=match[1] or match[2]
            check(name not in rows and "$"+"{" not in match[3],"Динамический словарь DSH")
            rows[name]=match[3].replace("\\n","\n").replace("\\\x60","\x60")
        check(pos==len(body) and rows,"Неполный словарь DSH")
        return rows
    src=(path/"src/i18n.ts").read_text("utf8")
    if key==METER:
        keys=ast.literal_eval("["+segment(src,"export const ENGLISH = [","] as const")+"]")
        return dict(zip(keys,keys))
    check(key==SKILL,"Нет адаптера")
    rows={}
    for line in segment(src,"const en = {","\n}").splitlines():
        if line.strip():
            k,v=line.strip().rstrip(",").split(": ",1)
            rows[k.strip("'")]=ast.literal_eval(v)
    return rows

def valid(src,dst):
    pat=r"\{[\w.-]+\}|%(?:\d+\$)?[sdif]|</?[\w-]+(?: [^>]*)?>"
    return isinstance(dst,str) and bool(dst.strip()) and Counter(re.findall(pat,src))==Counter(re.findall(pat,dst))

class Project:
    def __init__(self,key,path,lang):
        check(re.fullmatch(r"(?:@[\w-]+/)?[\w.-]+",key) and key not in (".",".."),"Некорректное имя")
        self.key,self.path,self.lang=key,path.resolve(),locale(lang)
        self.manifest="orca-plugin.json" if (path/"orca-plugin.json").is_file() else "package.json"
        m=read(path/self.manifest)
        self.version=m['version']
        self.host="orca" if self.manifest=="orca-plugin.json" else "dsh"
        native={}
        if key in SUPPORTED:self.src=extract(key,path)
        else:
            import adapters
            self.src,native,_,self.host=adapters.plan(key,path)
        self.file=DATA/key/(lang+".json")
        self.entries=read(self.file) if self.file.exists() else {}
        self.native=native.copy() if lang=="ru" else {}
        self.dst=self.native.copy()
        dictionary=read(ROOT/"ru.json") if lang=="ru" else {}
        if key==DSH and lang=="ru":
            if '},ru:{"tab.context":' in (path/"lib/client.js").read_text("utf8"):
                native=extract(key,path,"ru")
                self.native.update({k:v for k,v in native.items() if k in self.src and valid(self.src[k],v)})
            folder=path.parent/"@goodandready/dsh-russian-lang/lib/locales/plugins"
            for f in folder.glob("*-dsh-context.json"):
                for k,v in read(f).get(key,{}).items():
                    if k in self.src and k not in self.native and valid(self.src[k],v): self.native[k]=v
            self.dst=self.native.copy()
        for k,s in self.src.items():
            entry=self.entries.get(k,{})
            if entry.get("source")==s and valid(s,entry.get("target")):
                self.dst[k]=entry["target"]
            elif k not in self.entries and k not in self.dst and valid(s,dictionary.get(s)): self.dst[k]=dictionary[s]

    def save(self,pairs):
        for k,v in pairs.items():
            check(k in self.src and valid(self.src[k],v),"Проверь переменные и разметку в "+k)
        new=self.entries|{k:dict(source=self.src[k],target=v) for k,v in pairs.items()}
        check((read(self.file) if self.file.exists() else {})==self.entries,"Словарь изменён. Открой проект заново.")
        write(self.file,new)
        self.entries=new
        self.dst.update(pairs)

    def build(self):
        check(self.dst,"Нет переведённых строк")
        if self.key in SUPPORTED:check(extract(self.key,self.path)==self.src,"Оригинал изменился, открой проект заново")
        check(not any(p.is_symlink() or getattr(p,"is_junction",lambda:False)() for p in self.path.rglob("*")),"Ссылки внутри пакета не поддерживаются")
        base=DATA/"builds"/self.key/self.lang
        check(not base.resolve().is_relative_to(self.path),"Недопустимый путь сборки")
        base.mkdir(parents=True,exist_ok=True)
        out=Path(tempfile.mkdtemp(dir=base,prefix="build-"))/self.path.name
        try:
            shutil.copytree(self.path,out)
            self.patch(out)
        except Exception:
            shutil.rmtree(out.parent)
            raise
        return out

    def patch(self,out):
        if self.key not in SUPPORTED:
            import adapters
            return adapters.patch(self,out)
        code=self.lang
        q=lambda s:json.dumps(s,ensure_ascii=True)
        manifest=read(out/self.manifest)
        check(manifest['version']==self.version,"Изменилась версия")
        if self.key==DSH:
            f=out/"lib/client.js"
            s=f.read_text("utf8")
            anchor="e.locale.register(hC,m)"
            # Supply a fresh map to the host without editing the original locale table.
            s=once(s,anchor,"e.locale.register(hC,{...m,["+q(code)+"]:{...m.en,...m["+q(code)+"],..."+q(self.dst)+"}})")
            f.write_text(s,"utf8")
            return
        f=out/"src/i18n.ts"
        s=f.read_text("utf8")
        table=q(self.src|self.dst)
        if self.key==METER:
            setting=next(x for x in manifest["contributes"]["settings"] if x["key"]=="language")
            check(code not in setting["enum"],"Язык уже есть в настройках плагина")
            setting["enum"].append(code)
            setting["enumLabels"].append("Русский" if code=="ru" else code)
            setting["default"]=code
            panel=out/"src/panel.tsx"
            text=once(panel.read_text("utf8"),"atom<Language>('en')","atom<Language>("+q(code)+")")
            if code=="ru":
                text=once(text,"<Heading>Context Meter</Heading>","<Heading>Заполнение контекста</Heading>")
            panel.write_text(text,"utf8")
            s=once(s,"? (value as Language) : 'en'","? (value as Language) : "+q(code))
            if code=="ru": setting.update(title="Язык панели",description="Язык панели и строки состояния.")
            s=once(s,"const LOCALES = {","const LOCALES = {\n  "+q(code)+": "+q(code)+",")
            s=once(s,"  de: {","  "+q(code)+": "+table+",\n  de: {")
        else:
            check(code not in ("de","es"),"Язык уже есть в панели")
            s=once(s,"export type Lang = ","export type Lang = "+q(code)+" | ")
            s=once(s,"{ en, de, es }","{ en, de, es, "+q(code)+": "+table+" }")
            s=once(s,"(lang === 'de' ? 'de-DE'", "(lang === "+q(code)+" ? "+q(code)+" : lang === 'de' ? 'de-DE'")
            panel=out/"src/panel.tsx"
            text=panel.read_text("utf8")
            text=once(text,"atom<Lang>('lang', 'en'","atom<Lang>('lang', "+q(code))
            text=once(text,"options={[{ value: 'en', label: 'English' }","options={[{value:"+q(code)+",label:"+q("Русский" if code=="ru" else code)+"},{ value: 'en', label: 'English' }")
            text=once(text,"set(lang, v === 'de'","set(lang, v === "+q(code)+" ? "+q(code)+" : v === 'de'")
            panel.write_text(text,"utf8")
        f.write_text(s,"utf8")
        write(out/self.manifest,manifest)
