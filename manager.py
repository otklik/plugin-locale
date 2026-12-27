import os, sys, threading, queue, subprocess
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import json, tempfile
import catalog as c
import orca_host
from providers import Provider

def reveal(path):
    if sys.platform=="win32": os.startfile(path)
    else: subprocess.Popen(["open" if sys.platform=="darwin" else "xdg-open",str(path)])

def profile_override(raw, values, namespaces=None):
    marker=b"\n# Plugin Locale: dsh-context\n"
    header=b'- id: dsh-russian-lang\n  name: "@goodandready/dsh-russian-lang"\n  config:\n    overrides: '
    before,match,tail=raw.partition(marker)
    c.check(b"dsh-russian-lang" not in before,"Уже есть настройки русского пакета. Проверь конфигурацию вручную.")
    existing={}
    if match:
        c.check(tail.startswith(header),"Блок настроек изменился")
        line,sep,rest=tail[len(header):].partition(b"\n")
        existing=json.loads(line)
        c.check(isinstance(existing,dict) and all(isinstance(k,str) and "." in k and isinstance(v,str) for k,v in existing.items()),
                "В блоке найдены сторонние настройки")
        c.check(marker not in rest and b"dsh-russian-lang" not in rest,"Найдены повторные настройки")
    else:
        rest=b""
    if namespaces is None:
        prefixes=(c.DSH+".",)
        overrides={c.DSH+"."+k:v for k,v in values.items()}
    else:
        prefixes=tuple(ns+"." for ns in namespaces)
        overrides=dict(values)
    merged={k:v for k,v in existing.items() if not k.startswith(prefixes)}
    merged.update(overrides)
    return before+marker+header+json.dumps(merged,ensure_ascii=True).encode()+b"\n"+rest

def replace_bytes(path,content):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(content)
    os.replace(tmp.name,path)

def overlay(project):
    c.check(project.host=="dsh" and project.lang=="ru","Для установки словаря нужен DSH-плагин и язык ru")
    scoped=project.key.startswith("@")
    node_modules=project.path.parents[1] if scoped else project.path.parent
    profile_dir=node_modules.parent
    home=profile_dir.parents[1]
    c.check((node_modules/"@goodandready/dsh-russian-lang/lib/locales.js").is_file(),"Не найден DSH Russian Lang")
    if project.key==c.DSH:
        values={k:v for k,v in project.dst.items() if k in project.entries and project.entries[k]["source"]==project.src[k]}
        c.check(values,"Сначала сохрани собственные переводы")
        grouped={c.DSH:values}
        flat={c.DSH+"."+k:v for k,v in values.items()}
        namespaces=[c.DSH]
        filename="plugin-locale-context.json"
    else:
        values={k:v for k,v in project.dst.items() if (k in project.entries and project.entries[k]["source"]==project.src[k]) or project.native.get(k)!=v}
        c.check(values,"Нет новых или изменённых переводов для применения")
        grouped={}
        for full,v in values.items():
            ns,sep,tok=full.partition(".")
            c.check(sep and ns and tok,"Некорректный ключ DSH: "+full)
            grouped.setdefault(ns,{})[tok]=v
        flat=values
        namespaces=sorted({k.partition(".")[0] for k in project.src if "." in k} | set(grouped))
        safe=project.key.replace("@","").replace("/","-")
        filename=f"plugin-locale-{safe}.json"
    target=home/"locales/ru"/filename
    profile=profile_dir/"cordis.patch.yml"
    raw=profile.read_bytes()
    updated=profile_override(raw,flat,namespaces=namespaces)
    original=target.read_bytes() if target.exists() else None
    if target.exists():
        prev=c.read(target)
        c.check(set(prev).issubset(set(namespaces)),"Файл занят другим словарём")
        c.write(target.with_suffix(".bak"),prev)
    c.check(profile.read_bytes()==raw,"Профиль изменился, открой заново")
    if updated!=raw:
        replace_bytes(profile.with_name("cordis.patch.yml.plugin-locale.bak"),raw)
    c.write(target,grouped)
    try:
        if updated!=raw:
            c.check(profile.read_bytes()==raw,"Профиль изменился")
            replace_bytes(profile,updated)
    except Exception:
        if original is None: target.unlink()
        else: replace_bytes(target,original)
        raise
    return target

class App:
    def __init__(self,r):
        self.r=r
        r.title("Plugin Locale")
        r.geometry("1110x750")
        r.minsize(910,610)
        r.report_callback_exception=lambda t,v,b:messagebox.showerror("Plugin Locale",str(v) or t.__name__)
        r.option_add("*Font","{Segoe UI} 10")
        ttk.Style().configure("Treeview",rowheight=27)
        self.job=None
        self.project=None
        self.pending={}
        self.config=c.DATA/"preferences.json"
        conf=c.read(self.config) if self.config.exists() else {}
        def line():
            f=ttk.Frame(r,padding=(14,5))
            f.pack(fill="x")
            return f
        def put(cls,parent,**opts):
            w=cls(parent,**opts)
            w.pack(side="left",padx=(0,8))
            return w
        def button(frame,title,fn):
            return put(ttk.Button,frame,text=title,command=fn)
        f=line()
        put(ttk.Label,f,text="Plugin Locale",font=("Segoe UI",18,"bold"))
        self.info=put(ttk.Label,f,text="Выбери плагин и целевой язык")
        f=line()
        self.select=put(ttk.Combobox,f,state="readonly",width=34)
        put(ttk.Label,f,text="Язык")
        self.lang=put(ttk.Combobox,f,values=["ru","uk","pl","de","fr","es","it","tr","ja","pt-BR"],width=10)
        self.lang.set(conf.get("lang","ru"))
        button(f,"Открыть",self.open)
        button(f,"Из папки…",self.folder)
        button(f,"Пересканировать",self.scan)
        f=line()
        put(ttk.Label,f,text="Фильтр")
        self.search=put(ttk.Entry,f,width=28)
        self.search.bind("<KeyRelease>",lambda e:self.refresh())
        self.only=tk.BooleanVar()
        put(ttk.Checkbutton,f,text="Без перевода",variable=self.only,command=self.refresh)
        button(f,"Собрать копию",self.build)
        button(f,"Применить правки DSH · ru",self.apply)
        f=line()
        button(f,"Подключить в Orca…",lambda:self.orca(False))
        button(f,"Вернуть оригинал Orca",lambda:self.orca(True))
        put(ttk.Label,f,text="Режим разработки • Настройки и история хранятся отдельно")
        area=ttk.Frame(r,padding=(14,4))
        area.pack(fill="both",expand=True)
        self.table=ttk.Treeview(area,columns=["key","src","dst"],show="headings",height=7)
        for k,name,width in zip(self.table["columns"],["Ключ","Исходный текст","Перевод"],[190,380,380]):
            self.table.heading(k,text=name)
            self.table.column(k,width=width)
        scroll=ttk.Scrollbar(area,command=self.table.yview)
        scroll.pack(side="right",fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both",expand=True)
        self.table.bind("<<TreeviewSelect>>",self.pick)
        f=line()
        self.src=tk.Text(f,height=4,width=42,wrap="word",state="disabled",bg="#eaf0f6",relief="flat")
        self.dst=tk.Text(f,height=4,width=42,wrap="word")
        for w in [self.src,self.dst]:w.pack(side="left",fill="both",expand=True,padx=3)
        button(f,"Сохранить строку",self.save)
        ttk.Separator(r).pack(fill="x",pady=6)
        f=line()
        put(ttk.Label,f,text="Источник перевода")
        self.kind=put(ttk.Combobox,f,values=["Вручную","OpenAI-compatible","Ollama"],width=20,state="readonly")
        self.kind.current(0)
        put(ttk.Label,f,text="Базовый URL")
        self.address=tk.StringVar()
        self.url=put(ttk.Entry,f,width=34,textvariable=self.address)
        self.url.insert(0,conf.get("url",""))
        put(ttk.Label,f,text="Ключ")
        self.secret=put(ttk.Entry,f,width=16,show="*")
        f=line()
        self.model=put(ttk.Combobox,f,width=30)
        def reset_secret(*_):
            self.secret.delete(0,"end")
            self.model.configure(values=[])
        self.address.trace_add("write",reset_secret)
        self.kind.bind("<<ComboboxSelected>>",reset_secret)
        self.model.set(conf.get("model",""))
        button(f,"Список моделей",lambda:self.api(False))
        button(f,"Перевести выделенное",lambda:self.api(True))
        button(f,"Сохранить пакет",self.accept)
        button(f,"Сбросить пакет",self.discard)
        self.status=ttk.Label(r,padding=(14,8),text="Без сети по умолчанию. Модель и ключ необязательны.")
        self.status.pack(fill="x")
        self.scan()
        if self.items:self.open()

    def orca(self,restore):
        p=self.current()
        c.check(p.host=="orca","Только для плагинов Orca")
        c.check(not self.pending and not self.job,"Заверши текущий пакет")
        def ask(text):return messagebox.askyesno("Orca",text)
        if restore:orca_host.restore(p.key,ask)
        else:orca_host.preview(p,ask)
        self.status.config(text="Локальная сборка подключена" if orca_host.state(p.key).exists() else "Локальная сборка не подключена")

    def scan(self):
        c.check(not self.pending and not self.job,"Заверши текущий пакет")
        self.items=c.paths()
        self.select.configure(values=list(self.items))
        self.select.set(next(iter(self.items),""))
        self.status.config(text=f"Найдено поддерживаемых плагинов: {len(self.items)}. Для загрузки нажми «Открыть».")

    def folder(self):
        c.check(not self.pending and not self.job,"Заверши текущий пакет")
        path=filedialog.askdirectory()
        if not path:return
        p=Path(path)
        key=None
        if (p/"orca-plugin.json").is_file():
            m=c.read(p/"orca-plugin.json")
            pid=m.get("id")
            if pid:
                pub=m.get("publisher")
                key=f"{pub}.{pid}" if pub else f"local.{pid}"
        elif (p/"package.json").is_file():
            key=c.read(p/"package.json").get("name")
        c.check(key,"В папке не найден orca-plugin.json или package.json с именем плагина")
        self.items[key]=p
        self.select.configure(values=list(self.items))
        self.select.set(key)
        self.open()

    def open(self):
        c.check(not self.pending and not self.job,"Заверши текущий пакет")
        key=self.select.get()
        c.check(key in self.items,"Укажи папку поддерживаемого плагина")
        self.project=c.Project(key,self.items[key],self.lang.get())
        self.search.delete(0,"end")
        self.only.set(False)
        self.refresh()

    def current(self):
        p=self.project
        c.check(p and self.select.get()==p.key and self.lang.get()==p.lang and self.items.get(p.key)==p.path,"Нажми «Открыть» для загрузки проекта")
        return p

    def refresh(self):
        p=self.project
        if not p:return
        self.table.delete(*self.table.get_children())
        term=self.search.get().casefold()
        for k,s in p.src.items():
            v=self.pending.get(k,p.dst.get(k,""))
            if self.only.get() and k in p.dst and k not in self.pending:continue
            if term in (k+" "+s+" "+v).casefold():
                self.table.insert("","end",iid=k,values=(k,s,("✎ " if k in self.pending else "")+v))
        self.info.config(text=f"{p.key}   {p.version}   •   en → {p.lang}   •   {len(p.dst)} из {len(p.src)}   •   черновиков {len(self.pending)}")
        self.pick()

    def pick(self,*_):
        ids=self.table.selection()
        self.src.config(state="normal")
        for w in [self.src,self.dst]:w.delete("1.0","end")
        if ids:
            k=ids[0]
            self.src.insert("1.0",self.project.src[k])
            self.dst.insert("1.0",self.pending.get(k,self.project.dst.get(k,"")))
        self.src.config(state="disabled")

    def save(self):
        p=self.current()
        keys=self.table.selection()
        c.check(len(keys)==1 and not self.job,"Выбери одну строку после завершения запроса")
        p.save({keys[0]:self.dst.get("1.0","end-1c")})
        self.pending.pop(keys[0],None)
        self.refresh()
        self.status.config(text="Строка сохранена в личном словаре.")

    def accept(self):
        c.check(self.pending and not self.job,"Нет готового пакета")
        self.current().save(self.pending)
        self.discard()

    def discard(self):
        self.pending={}
        self.refresh()

    def build(self):
        c.check(not self.pending and not self.job,"Сохрани или сбрось черновики")
        result=self.current().build()
        self.status.config(text=str(result))
        reveal(result)

    def apply(self):
        p=self.current()
        c.check(not self.pending and not self.job and p.lang=="ru" and p.host=="dsh" and c.paths().get(p.key)==p.path,
                "Только для установленного DSH-плагина с языком ru. Заверши редактирование пакета.")
        if messagebox.askyesno("DSH","Записать переводы плагина в словарь и управляемый блок профиля DSH Russian Lang?"):
            self.status.config(text=str(overlay(p)))

    def api(self,do):
        p=self.current()
        c.check(not self.job and not self.pending,"Заверши текущий пакет")
        api=Provider(self.kind.get(),self.url.get(),self.secret.get())
        model=self.model.get()
        rows={k:p.src[k] for k in self.table.selection()}
        if do:
            c.check(model.strip() and 0<len(rows)<=50,"Введи модель и выбери от 1 до 50 строк")
            if not messagebox.askyesno("Перевод",f"Отправить ключи и исходный текст {len(rows)} строк на {api.url} для модели {model}?"):return
        c.write(self.config,dict(lang=p.lang,url=api.url,model=model))
        self.status.config(text="Запрос отправлен…")
        self.job=queue.Queue()
        glossary={}
        if do:
            blob=" ".join(rows.values()).casefold()
            for k,v in p.dst.items():
                src=p.src.get(k,"")
                if 2<len(src)<=32 and src.casefold() in blob:
                    glossary[src]=v
                    if len(glossary)>=25:break
        ctx=dict(plugin=p.key,host=p.host,glossary=glossary)
        def run():
            try:self.job.put(api.translate(model,p.lang,rows,context=ctx) if do else api.models())
            except Exception as e:self.job.put(e)
        def done():
            if self.job.empty():return self.r.after(100,done)
            value=self.job.get()
            self.job=None
            self.status.config(text="Запрос завершён.")
            if isinstance(value,Exception):raise value
            if do:
                self.pending=value
                self.refresh()
                self.status.config(text="Проверь строки с пометкой ✎. Для записи нажми «Сохранить пакет».")
            else:
                self.model.configure(values=value)
                self.status.config(text=f"Моделей в списке: {len(value)}. Выбери модель или введи её имя.")
        threading.Thread(target=run,daemon=True).start()
        done()

if __name__=="__main__":
    root=tk.Tk()
    App(root)
    root.mainloop()
