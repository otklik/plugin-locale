import asyncio, ctypes, json, os, re, sys
from pathlib import Path
from functools import lru_cache
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import Image, ImageGrab, ImageTk
import ctranslate2, sentencepiece
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
from winrt.windows.storage.streams import DataWriter

BASE=Path(__file__).resolve().parent
LOCAL=BASE/'.local'
CUSTOM=LOCAL/'terms.json'
MODEL=LOCAL/'model'
def load(p):
    return json.loads(p.read_text(encoding='utf-8-sig')) if p.exists() else {}

@lru_cache(maxsize=1)
def model():
    return (ctranslate2.Translator(str(MODEL),device='cpu',intra_threads=3),
            *[sentencepiece.SentencePieceProcessor(model_file=str(MODEL/(x+'.spm'))) for x in ('source','target')])

def translate(lines):
    terms={k.casefold():v for k,v in (load(BASE/'ru.json')|load(CUSTOM)).items()}
    output=[terms.get(line.casefold(),line) for line in lines]
    ids=[i for i,s in enumerate(lines) if s.casefold() not in terms and re.search('[a-zA-Z]{2}',s) and not re.search('[А-Яа-яЁё]|://|[\\\\]|^--',s)]
    if ids:
        engine,src,dst=model()
        batches=[src.encode(lines[i],out_type=str)+['</s>'] for i in ids]
        for i,res in zip(ids,engine.translate_batch(batches,beam_size=2,max_batch_size=12,max_decoding_length=180)):
            output[i]=dst.decode(res.hypotheses[0])
    return output

async def read_image(image):
    scale=min(2,3800/max(image.size))
    image=image.convert('RGBA').resize(tuple(max(1,int(s*scale)) for s in image.size))
    writer=DataWriter()
    writer.write_bytes(image.tobytes('raw','BGRA'))
    bmp=SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(),BitmapPixelFormat.BGRA8,*image.size)
    engine=OcrEngine.try_create_from_language(Language('en-US'))
    if not engine: raise RuntimeError('Нужен компонент Windows OCR en-US.')
    result=await engine.recognize_async(bmp)
    return [line.text.strip() for line in result.lines if line.text.strip()]

def show(root,lines):
    root.geometry('840x500+90+90')
    root.title('Перевод интерфейса')
    root.configure(bg='#13233a')
    root.attributes('-topmost',True)
    tk.Label(root,text='Английский → Русский     •     Офлайн',font=('Segoe UI',14,'bold'),bg='#13233a',fg='white',pady=12).pack()
    box=ttk.Frame(root,padding=10)
    box.pack(fill='both',expand=True)
    view=ttk.Treeview(box,columns=('en','ru'),show='headings')
    for col,name in zip(('en','ru'),('Оригинал','Перевод')):
        view.heading(col,text=name)
        view.column(col,width=350)
    scroll=ttk.Scrollbar(box,command=view.yview)
    view.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right',fill='y')
    view.pack(fill='both',expand=True)
    form=ttk.Frame(root,padding=10)
    form.pack(fill='x')
    en,ru=tk.StringVar(),tk.StringVar()
    for i,(name,var) in enumerate([('Оригинал',en),('Перевод',ru)]):
        ttk.Label(form,text=name).grid(row=i,column=0,padx=6)
        ttk.Entry(form,textvariable=var).grid(row=i,column=1,sticky='ew',pady=3)
    form.columnconfigure(1,weight=1)
    def pick(*_):
        if view.selection():
            a,b=view.item(view.selection()[0],'values')
            en.set(a);ru.set(b)
    def save():
        a,b=en.get().strip(),ru.get().strip()
        if not a or not b:return
        data=load(CUSTOM)
        data[a.casefold()]=b
        tmp=CUSTOM.with_suffix('.tmp')
        tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
        os.replace(tmp,CUSTOM)
        refresh()
    def refresh():
        view.delete(*view.get_children())
        for a,b in zip(lines,translate(lines)):view.insert('','end',values=(a,b))
    ttk.Button(form,text='Перевести',command=lambda:ru.set(translate([en.get()])[0])).grid(row=0,column=2,padx=5)
    ttk.Button(form,text='Запомнить',command=save).grid(row=1,column=2,padx=5)
    view.bind('<<TreeviewSelect>>',pick)
    ttk.Label(form,text='Выбери строку для правки. Сохраняются только фразы по кнопке «Запомнить». Esc закрывает окно.').grid(row=2,columnspan=3,pady=5)
    root.deiconify()
    refresh()
    if lines:
        view.selection_set(view.get_children()[0]);pick()

def start():
    user=ctypes.windll.user32
    user.SetProcessDPIAware()
    root=tk.Tk()
    root.withdraw()
    root.bind('<Escape>',lambda e:root.destroy())
    def error(kind,value,tb):
        messagebox.showerror('Перевод',str(value),parent=root)
        root.destroy()
    root.report_callback_exception=error
    if '--test-ui' in sys.argv:
        show(root,['Settings','Show changes'])
        root.after(300,root.destroy)
    else:
        x,y,w,h=[user.GetSystemMetrics(k) for k in (76,77,78,79)]
        shot=ImageGrab.grab(all_screens=True)
        layer=tk.Toplevel(root)
        layer.overrideredirect(True)
        layer.attributes('-topmost',True)
        layer.geometry(f'{w}x{h}+{x}+{y}')
        panel=tk.Canvas(layer,highlightthickness=0,cursor='crosshair')
        panel.pack(fill='both',expand=True)
        photo=ImageTk.PhotoImage(shot)
        panel.create_image(0,0,image=photo,anchor='nw')
        layer.bind('<Escape>',lambda e:root.destroy())
        layer.bind('<Button-3>',lambda e:root.destroy())
        layer.update()
        layer.focus_force()
        notice=panel.create_text(user.GetSystemMetrics(0)//2-x,38-y,text='Выдели мышью текст для перевода   •   Esc для отмены',font=('Segoe UI',14,'bold'),fill='white')
        bg=panel.create_rectangle(panel.bbox(notice),fill='#13233a',outline='#13233a',width=14)
        panel.tag_lower(bg,notice)
        point=[]
        def down(e):
            point[:]=[e.x,e.y]
            panel.delete(notice);panel.delete(bg)
        def drag(e):
            if point:
                panel.delete('area')
                panel.create_rectangle(*point,e.x,e.y,outline='#16bdff',width=3,tags='area')
        def up(e):
            if not point:return
            a,b=sorted((point[0],e.x));c,d=sorted((point[1],e.y))
            layer.destroy()
            lines=asyncio.run(read_image(shot.crop((a,c,b,d)))) if b-a>5 and d-c>5 else []
            show(root,lines)
        panel.bind('<Button-1>',down);panel.bind('<B1-Motion>',drag);panel.bind('<ButtonRelease-1>',up)
    root.mainloop()

if __name__=='__main__':start()
