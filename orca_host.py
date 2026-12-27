"""Explicit local Orca development-mode preview, with reversible activation."""
import os, json, shutil, subprocess, re
from pathlib import Path
import catalog as c

def invoke(*args):
    exe=os.environ.get("ORCA_CLI_COMMAND") or shutil.which("orca.exe")
    c.check(exe,"Укажи путь к Orca CLI в ORCA_CLI_COMMAND")
    result=subprocess.run([exe,"plugin",*args,"--json"],capture_output=True,encoding="utf8",timeout=90)
    return json.loads(result.stdout or result.stderr)

def call(*args):
    r=invoke(*args)
    c.check(r.get("ok"),r.get("error",{}).get("message","Ошибка Orca"))
    return r["result"]

def listing():
    return {i["pluginKey"]:i for i in call("list","--environment","local")["plugins"]}

def state(key):
    return c.DATA/key/"preview.json"

def confirm_call(args,ask):
    r=invoke(*args,"--environment","local")
    if r.get("ok"):return
    err=r.get("error",{})
    msg=err.get("message","Ошибка Orca")
    token=re.search(r"Fingerprint:\s*(ap1-[a-f0-9]+)",msg)
    c.check(err.get("code")=="approval_required" and token,msg)
    c.check(ask(msg+"\n\nПодтвердить эти разрешения?"),"Отменено")
    call(*args,"--approve",token[1],"--environment","local")

def restore(key,ask):
    f=state(key)
    c.check(f.exists(),"Нет активной локальной сборки")
    row=c.read(f)
    out=Path(row["folder"]).resolve()
    c.check(out.is_relative_to((c.DATA/"builds"/key).resolve()),"Недопустимый путь")
    items=listing()
    if row["local"] in items:
        c.check(items[row["local"]]["isDev"],"Занят идентификатор сборки")
        call("dev","unload",str(out),"--environment","local")
    if listing().get(key,{}).get("status")=="disabled":
        confirm_call(["enable",key],ask)
    restored=listing().get(key,{})
    c.check(restored.get("status") in ("running","idle") and not restored.get("isDev"),"Проверь статус оригинала в Orca")
    f.unlink()

def preview(project,ask):
    key=project.key
    c.check(project.host=="orca" and c.paths().get(key)==project.path,
            "Нужен оригинал из локальной установки Orca")
    c.check(not state(key).exists(),"Сначала верни оригинал")
    out=project.build()
    info=call("inspect",str(out))
    c.check(info["valid"],"Сборка не прошла проверку")
    local=info["plugin"]["pluginKey"]
    items=listing()
    expected=(key,"local."+key.split(".",1)[-1])
    c.check(local in expected and key in items and
            items[key]["status"] in ("running","idle") and not items[key]["isDev"] and
            (local==key or local not in items),
            "Конфликт идентификаторов или оригинал не активен")
    note="История и настройки останутся у оригинала." if local!=key else "Локальная dev-копия временно подменит установленный плагин."
    if not ask(f"Отключить {key} и подключить {local} в режиме разработки?\n\n"
               f"{note} Папка будет активна до возврата оригинала. "
               "Изменения кода в ней могут запускаться с правами пользователя без повторного запроса.\n"+str(out)):
        return
    c.write(state(key),dict(folder=str(out),local=local))
    try:
        call("disable",key,"--environment","local")
        confirm_call(["dev","load",str(out)],ask)
        items=listing()
        c.check(items[local]["isDev"] and items[local]["status"] in ("running","idle") and
                (local==key or items[key]["status"]=="disabled"),"Сборка не активировалась")
    except Exception:
        restore(key,ask)
        raise
