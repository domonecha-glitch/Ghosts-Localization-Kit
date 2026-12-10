"""Ghosts Localization Kit — desktop entry point."""
import argparse
import io
import zipfile
from glk_templates import local_tools, UPSTREAM, glossary, fill_public_reference, mode_templates
import json
from pathlib import Path
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from glk_core import (atomic, build, dump, extract, import_csv, install, read_rows,
                      save_rows, validate, wrapped, seed_from_arabic)

HOME = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
LABELS = {
    "New Project":"مشروع جديد", "From Arabic":"من التعريب العربي", "Open Project":"فتح مشروع", "Save":"حفظ",
    "Extract":"استخراج", "Import CSV":"استيراد CSV", "Export CSV":"تصدير CSV",
    "Font Manager":"إدارة الخط", "Subtitles":"الترجمات السينمائية",
    "Validate":"التحقق", "Build Patch":"بناء الباتش", "Installer":"المثبّت",
    "Documentation":"الدليل", "Settings":"الإعدادات", "All Modes":"كل الأطوار",
    "Search":"بحث", "Original":"الأصل", "Arabic Reference":"المرجع العربي",
    "Translation":"الترجمة", "Preview":"معاينة", "Apply Edit":"حفظ تعديل النص"
}


class Window:
    def __init__(self, root):
        self.root, self.ar, self.project, self.rows = root, False, None, []
        self.config = {}
        self.selected = None
        self.busy = False
        self.settings = dict(game="", arabic="", originals="", zonetool="", language="en", rtl=False, width=0, font="", font_plans=[], sync=True, seeded=False)
        root.title("Ghosts Localization Kit — ATB (3TB)")
        root.geometry("1200x740")
        self.search = tk.StringVar()
        self.filter = tk.StringVar(value="All Modes")
        self.status = tk.StringVar(value="ATB (3TB)  |  python-bidi: LGPL-3.0+ (see Documentation)")
        self.draw()

    def tr(self, text):
        return LABELS.get(text, text) if self.ar else text

    def draw(self):
        for widget in self.root.winfo_children():
            widget.destroy()
        self.selected = None
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TButton", padding=5)
        style.configure("Title.TLabel", font=("Segoe UI", 17, "bold"))
        shell = ttk.Frame(self.root, padding=12)
        shell.pack(fill="both", expand=True)
        ttk.Label(shell, text="Ghosts Localization Kit", style="Title.TLabel").pack(anchor="w")
        bar = ttk.Frame(shell)
        bar.pack(fill="x", pady=8)
        buttons = [("New Project", self.new), ("Open Project", self.open), ("Settings", self.configure),
                   ("Save", self.save), ("Extract", self.extract), ("Import CSV", self.importer),
                   ("Export CSV", self.exporter), ("Font Manager", self.font), ("Subtitles", self.subtitles),
                   ("Validate", self.check), ("Build Patch", self.builder), ("Installer", self.installer),
                   ("Documentation", self.docs), ("From Arabic", self.from_arabic), ("Tools / الأدوات", self.setup_tools), ("Mode CSV / قوالب الأطوار", self.template_export)]
        for idx, (label, fn) in enumerate(buttons):
            ttk.Button(bar, text=self.tr(label), command=lambda fn=fn: self.safe(fn)).grid(row=idx//7, column=idx%7, sticky="ew")
        ttk.Button(bar, text="English" if self.ar else "العربية", command=self.switch).grid(row=2, column=6, sticky="ew")
        filters = ttk.Frame(shell)
        filters.pack(fill="x")
        ttk.Label(filters, text=self.tr("Search")).pack(side="left")
        search = ttk.Entry(filters, textvariable=self.search)
        search.pack(side="left", fill="x", expand=True, padx=6)
        search.bind("<KeyRelease>", lambda _: self.populate())
        modes = ttk.Combobox(filters, state="readonly", textvariable=self.filter,
                            values=["All Modes", "Campaign", "Multiplayer", "Extinction", "Shared", "Subtitles"])
        modes.pack(side="right")
        modes.bind("<<ComboboxSelected>>", lambda _: self.populate())
        split = ttk.Panedwindow(shell, orient="horizontal")
        split.pack(fill="both", expand=True, pady=8)
        left, right = ttk.Frame(split), ttk.Frame(split)
        split.add(left, weight=3)
        split.add(right, weight=2)
        self.tree = ttk.Treeview(left, columns=("mode", "file", "key"), show="headings")
        for c, width in zip(("mode", "file", "key"), (100, 180, 260)):
            self.tree.heading(c, text=c)
            self.tree.column(c, width=width)
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.load_selection)
        self.editors = {}
        for label in ("Original", "Arabic Reference", "Translation", "Preview"):
            ttk.Label(right, text=self.tr(label)).pack(anchor="w")
            box = tk.Text(right, wrap="word", height=4, font=("Segoe UI", 11))
            box.pack(fill="both", expand=True, pady=(0, 3))
            self.editors[label] = box
            if label != "Translation":
                box.config(state="disabled")
        self.format = tk.StringVar(value="logical")
        ttk.Combobox(right, textvariable=self.format, state="readonly", values=("logical", "stored")).pack(side="left")
        ttk.Button(right, text="Atlas preview / معاينة الخط", command=lambda: self.safe(self.atlas_preview)).pack(side="right")
        ttk.Button(right, text=self.tr("Preview"), command=lambda: self.safe(self.preview)).pack(side="right")
        ttk.Button(right, text=self.tr("Apply Edit"), command=lambda: self.safe(self.apply_edit)).pack(side="right")
        ttk.Label(shell, textvariable=self.status).pack(anchor="w")
        self.populate()

    def safe(self, fn):
        if self.busy:
            return
        try:
            fn()
        except Exception as error:
            messagebox.showerror("GLK", str(error))

    def run(self, label, operation, callback):
        self.busy = True
        self.status.set(label)
        def done(value=None, error=None):
            self.busy = False
            if error:
                self.status.set("Failed / تعذر التنفيذ")
                messagebox.showerror("GLK", error)
            else:
                self.safe(lambda: callback(value))
        def worker():
            try:
                result = operation()
            except Exception as error:
                why = str(error)
                self.root.after(0, lambda: done(error=why))
            else:
                self.root.after(0, lambda: done(result))
        threading.Thread(target=worker, daemon=True).start()

    def switch(self):
        if not self.busy:
            self.apply_edit()
            self.ar = not self.ar
            self.draw()

    def new(self):
        path = filedialog.asksaveasfilename(defaultextension=".glk.json", filetypes=[("GLK", "*.glk.json")])
        if path:
            path = Path(path)
            if path.exists():
                raise ValueError("Choose a new project filename")
            self.project, self.rows = path, []
            self.config = self.settings.copy()
            self.draw()
            self.configure()
            self.save()

    def from_arabic(self):
        arabic = filedialog.askdirectory(title="Arabic installation / مجلد التعريب العربي")
        if not arabic:
            return
        if not (Path(arabic) / "zone").is_dir():
            raise ValueError("Select an installed Arabic game directory")
        language = simpledialog.askstring("GLK", "Target language tag / رمز اللغة المستهدفة")
        if not language:
            return
        from re import fullmatch
        if not fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", language):
            raise ValueError("Invalid language tag")
        name = filedialog.asksaveasfilename(defaultextension=".glk.json")
        if not name:
            return
        project = Path(name)
        if project.exists() or project.resolve().is_relative_to(Path(arabic).resolve()):
            raise ValueError("Choose a new project outside the game")
        self.project, self.rows = project, []
        self.config = self.settings | {"game": arabic, "arabic": arabic, "language": language, "seeded": True,
                                       "rtl": language.split("-")[0].lower() in {"ar", "fa", "ur", "ps"}}
        self.draw()
        self.configure()
        self.extract()

    def open(self):
        path = filedialog.askopenfilename(filetypes=[("GLK", "*.glk.json")])
        if path:
            project = Path(path)
            config = json.loads(project.read_text(encoding="utf-8"))
            self.project, self.config = project, self.settings | config
            self.rows = read_rows(self.csv_path)
            self.draw()
            self.status.set(str(project))

    @property
    def csv_path(self):
        return self.project.with_suffix(".csv")

    def setup_tools(self):
        self.require()
        import webbrowser
        win=tk.Toplevel(self.root)
        win.title("Tool setup / إعداد الأدوات")
        def discover():
            for key,value in local_tools(Path(self.config["game"])).items():
                if value and not self.config.get(key):
                    self.config[key]=value
            self.save()
            summary="\n".join(f"{k}: {self.config.get(k) or 'Choose path / اختر المسار'}" for k in ("zonetool","graywolf","originals"))
            messagebox.showinfo("GLK",summary,parent=win)
        ttk.Button(win,text="Detect local tools / اكتشاف الأدوات المحلية",command=lambda:self.safe(discover)).pack(fill="x")
        ttk.Button(win,text="Configure paths / ضبط المسارات",command=lambda:(win.destroy(), self.configure())).pack(fill="x")
        for tool,url in UPSTREAM.items():
            ttk.Button(win,text=tool+" — upstream",command=lambda url=url:webbrowser.open(url)).pack(fill="x")

    def template_export(self):
        self.require()
        self.apply_edit()
        if not self.rows:
            raise ValueError("Extract your game first / استخرج نصوص اللعبة أولاً")
        name=filedialog.asksaveasfilename(title="New template directory / مجلد قوالب جديد")
        if not name:
            return
        out=Path(name)
        if self.config["game"] and out.resolve().is_relative_to(Path(self.config["game"]).resolve()):
            raise ValueError("Choose a directory outside the game")
        log=self.project.with_suffix(".extract.txt")
        mode_templates(out,self.rows,log.read_text(encoding="utf-8").splitlines() if log.is_file() else ())
        self.status.set(str(out))

    def require(self):
        if not self.project:
            raise ValueError("Create or open a GLK project / أنشئ مشروعاً أو افتحه")

    def save(self):
        self.require()
        if self.config.get("game") and self.project.resolve().is_relative_to(Path(self.config["game"]).resolve()):
            raise ValueError("Save the project outside the game directory")
        self.apply_edit()
        save_rows(self.csv_path, self.rows)
        atomic(self.project, json.dumps(self.config, indent=2, ensure_ascii=False).encode())
        self.status.set(str(self.project))

    def configure(self):
        self.require()
        win = tk.Toplevel(self.root)
        win.title(self.tr("Settings"))
        variables = {}
        names = {"game":"Game Directory / مجلد اللعبة", "arabic":"Arabic Reference Game / مرجع التعريب",
                 "originals":"GrayWolf CSV folder / مجلد CSV", "zonetool":"ZoneTool executable / أداة ZoneTool",
                 "language":"Target Language / اللغة المستهدفة", "width":"Wrap budget (0 = off) / عرض السطر"}
        for i,(key,label) in enumerate(names.items()):
            variables[key] = tk.StringVar(value=self.config[key])
            ttk.Label(win, text=label).grid(row=i, column=0, padx=8, pady=4, sticky="w")
            ttk.Entry(win, textvariable=variables[key], width=58).grid(row=i,column=1)
            if key not in ("language","width"):
                def pick(key=key):
                    d = filedialog.askopenfilename(parent=win) if key=="zonetool" else filedialog.askdirectory(parent=win)
                    if d:
                        variables[key].set(d)
                ttk.Button(win, text="…", command=pick).grid(row=i,column=2)
        rtl = tk.BooleanVar(value=self.config["rtl"])
        ttk.Checkbutton(win, text="RTL", variable=rtl).grid(row=6,column=1, sticky="w")
        sync = tk.BooleanVar(value=self.config["sync"])
        ttk.Checkbutton(win, text="Sync FF / HEX / Lua", variable=sync).grid(row=7,column=1,sticky="w")
        def commit():
            d = {k:v.get() for k,v in variables.items()}
            d["width"] = max(0, int(d["width"]))
            self.config.update(d, rtl=rtl.get(), sync=sync.get())
            win.destroy()
            self.save()
        ttk.Button(win, text=self.tr("Save"), command=lambda: self.safe(commit)).grid(row=8,column=1)
        win.transient(self.root)
        win.grab_set()
        self.root.wait_window(win)

    def paths(self, required=False):
        self.require()
        game = Path(self.config["game"])
        tool = Path(self.config["zonetool"]) if self.config["zonetool"] else None
        if not self.config["game"] or not (game / "zone").is_dir():
            raise ValueError("Select a game directory")
        if self.project.resolve().is_relative_to(game.resolve()):
            raise ValueError("Save the project outside the game directory")
        if required and not tool:
            raise ValueError("Select the IW6-compatible ZoneTool executable")
        return game, tool

    def extract(self):
        game, tool = self.paths()
        if self.rows and not messagebox.askyesno("GLK","Refresh source and retain matching translations?"):
            return
        arabic = Path(self.config["arabic"]) if self.config["arabic"] else None
        originals = Path(self.config["originals"]) if self.config["originals"] else None
        def done(result):
            rows, errors = result
            directory=HOME if (HOME/"Arabic Reference").is_dir() else HOME.parent
            fill_public_reference(rows,glossary(directory/"Arabic Reference/Public Glossary.csv"))
            if self.config["seeded"]:
                seed_from_arabic(rows)
            old = {(r["file"],r["kind"],r["key"],r["original"]):r for r in self.rows}
            for r in rows:
                match = old.get((r["file"],r["kind"],r["key"],r["original"]))
                if match:
                    r["translation"],r["format"]=match["translation"],match["format"]
            self.selected = None
            self.rows = rows
            self.populate()
            self.save()
            atomic(self.project.with_suffix(".extract.txt"), "\n".join(errors).encode())
            self.status.set(f"{len(rows)} entries / نص  •  {len(errors)} extraction issues")
        self.run("Extracting / جارٍ الاستخراج", lambda: extract(game,tool,arabic,originals),done)

    def populate(self):
        self.tree.delete(*self.tree.get_children())
        q = self.search.get().casefold()
        rule = self.filter.get()
        inserted = 0
        for idx, row in enumerate(self.rows):
            if rule == "Subtitles" and row["kind"] != "subtitle":
                continue
            if rule not in ("All Modes","Subtitles") and row["mode"] != rule:
                continue
            if q and q not in " ".join(row.values()).casefold():
                continue
            self.tree.insert("", "end", iid=str(idx), values=(row["mode"],row["file"],row["key"]))
            inserted += 1
            if inserted >= 3000:
                self.status.set("First 3000 matches / أول 3000 نتيجة")
                break

    def display(self, key, value):
        box = self.editors[key]
        box.config(state="normal")
        box.delete("1.0","end")
        box.insert("1.0", value)
        if key != "Translation":
            box.config(state="disabled")

    def load_selection(self, _):
        selection = self.tree.selection()
        if not selection:
            return
        self.apply_edit()
        self.selected = int(selection[0])
        row = self.rows[self.selected]
        for label, key in (("Original","source_text"),("Arabic Reference","arabic_reference"),("Translation","translation")):
            self.display(label,row[key])
        self.format.set(row["format"])
        self.preview()

    def apply_edit(self):
        if self.selected is not None:
            row = self.rows[self.selected]
            row["translation"] = self.editors["Translation"].get("1.0","end-1c")
            row["format"] = self.format.get()

    def preview(self):
        val = self.editors["Translation"].get("1.0","end-1c")
        if self.format.get()=="logical":
            val=wrapped(val,self.config.get("rtl",False),self.config.get("width",0),self.metrics())
        self.display("Preview",val)

    def metrics(self):
        if not self.config.get("font"):
            return None
        return {g["letter"]:g["dx"] for g in json.loads(Path(self.config["font"]).read_text(encoding="utf-8-sig"))["glyphs"]}

    def game_atlas_choice(self):
        game,tool=self.paths(True)
        name=filedialog.askopenfilename(initialdir=game/"zone/english",filetypes=[("IW6 font FF","*.ff")])
        if not name:
            return
        ff=Path(name).resolve()
        if not ff.is_relative_to(game.resolve()):
            raise ValueError("Choose a font FF from the selected game")
        return game.resolve(),tool,ff,ff.relative_to(game.resolve()).as_posix()

    def atlas_preview(self):
        selected=self.game_atlas_choice()
        if not selected:
            return
        from glk_font import assets, preview
        from PIL import ImageTk
        _,tool,ff,rel=selected
        text=self.editors["Translation"].get("1.0","end-1c")
        if not text.strip():
            raise ValueError("Enter a translation to preview")
        width = min(1920,max(120,self.config["width"] or 640))
        rtl=self.config["rtl"]
        stored=self.format.get()=="stored"
        def render():
            image,w,h,fonts=assets(tool,ff)
            for plan in self.config["font_plans"]:
                with zipfile.ZipFile(plan) as bundle:
                    spec=json.loads(bundle.read("font.json"))
                    if spec["file"]==rel:
                        image=image[:131]+bundle.read("atlas.bc3")
                        fonts["normalFont.json"]["glyphs"].extend(spec.get("add_glyphs", []))
            return preview(image,w,h,fonts["normalFont.json"],text,width,rtl,stored)
        def show(result):
            image, rendered, missing=result
            w=tk.Toplevel(self.root)
            w.title("IW6 atlas preview / معاينة أطلس الخط")
            photo=ImageTk.PhotoImage(image)
            panel=ttk.Label(w,image=photo)
            panel.image=photo
            panel.pack()
            ttk.Label(w,text="Missing glyphs / محارف غائبة: "+" ".join(sorted(missing))).pack()
        self.run("Rendering atlas / رسم الأطلس",render,show)

    def font(self):
        self.require()
        action=simpledialog.askstring("Font Manager","prepare / slots / attach / clear / metrics")
        if action=="metrics":
            return self.font_metrics()
        if action=="clear":
            self.config["font_plans"]=[]
            self.save()
            return
        if action=="attach":
            file=filedialog.askopenfilename(filetypes=[("GLK font","*.glkfont")])
            if file:
                with zipfile.ZipFile(file) as bundle:
                    json.loads(bundle.read("font.json"))
                self.config["font_plans"]=[*self.config["font_plans"],file]
                self.save()
            return
        if action not in ("prepare", "slots"):
            return
        selected=self.game_atlas_choice()
        if not selected:
            return
        game,tool,_,rel=selected
        font=filedialog.askopenfilename(filetypes=[("Desktop font","*.ttf *.otf")])
        if not font:
            return
        glyphs=simpledialog.askstring("GLK","Glyphs in stored form / المحارف بشكلها المخزّن")
        if not glyphs:
            return
        file=filedialog.asksaveasfilename(defaultextension=".glkfont")
        if not file:
            return
        if Path(file).resolve().is_relative_to(game):
            raise ValueError("Save font plans outside the game")
        from glk_font import prepare, prepare_slots
        def finish(result):
            spec,pixels=result
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as bundle:
                bundle.writestr("font.json",json.dumps(spec,ensure_ascii=False))
                bundle.writestr("atlas.bc3",pixels)
            atomic(Path(file),buf.getvalue())
            self.config["font_plans"]=[*self.config["font_plans"],file]
            self.save()
        self.run("Preparing atlas / تجهيز الأطلس",lambda:(prepare_slots if action=="slots" else prepare)(game,tool,rel,Path(font),glyphs),finish)

    def font_metrics(self):
        self.require()
        choice = messagebox.askyesnocancel("Font Manager", "Yes: load a font metrics JSON.\nNo: export normalFont from a selected FF.\nنعم: تحميل قياسات الخط. لا: استخراج قياسات الخط.")
        if choice is None:
            return
        if choice:
            path = filedialog.askopenfilename(filetypes=[("JSON","*.json")])
            if path:
                self.config["font"]=path
                self.metrics()
                self.save()
        else:
            game,tool=self.paths(True)
            name=filedialog.askopenfilename(initialdir=game/"zone/english",filetypes=[("FF","*.ff")])
            out=filedialog.asksaveasfilename(defaultextension=".json") if name else ""
            if out:
                if Path(out).resolve().is_relative_to(game.resolve()):
                    raise ValueError("Choose a path outside the game")
                def exported(data):
                    atomic(Path(out),data["normalFont.json"])
                    self.config["font"]=out
                    self.save()
                self.run("Font / الخط",lambda:dump(tool,Path(name),"font","fonts/normalFont"),exported)

    def subtitles(self):
        self.filter.set("Subtitles")
        self.populate()

    def importer(self):
        self.require()
        self.apply_edit()
        path=filedialog.askopenfilename(filetypes=[("CSV","*.csv")])
        if path:
            import_csv(self.rows,Path(path))
            self.selected=None
            self.draw()
            self.save()

    def exporter(self):
        self.require()
        self.apply_edit()
        path=filedialog.asksaveasfilename(defaultextension=".csv")
        if path:
            if self.config.get("game") and Path(path).resolve().is_relative_to(Path(self.config["game"]).resolve()):
                raise ValueError("Export outside the game directory")
            save_rows(Path(path),self.rows)

    def check(self):
        self.require()
        self.apply_edit()
        found=validate(self.rows,self.config["rtl"],self.metrics(),self.config["width"])
        log=self.project.with_suffix(".validation.txt")
        atomic(log,"\n".join(str(v) for v in found).encode())
        self.status.set(f"{len(found)} findings / ملاحظة • {log}")

    def builder(self):
        game,tool=self.paths(True)
        self.save()
        out=filedialog.asksaveasfilename(defaultextension=".glkpatch")
        if out:
            metrics=self.metrics()
            self.run("Building / جارٍ البناء",lambda:build(game,tool,self.rows,Path(out),self.config["rtl"],self.config["width"],metrics,self.config["sync"],self.config["font_plans"]),
                     lambda n:self.status.set(f"{n} verified files • {out}"))

    def installer(self):
        game,_=self.paths()
        patch=filedialog.askopenfilename(filetypes=[("GLK patch","*.glkpatch")])
        if not patch:
            return
        action=simpledialog.askstring("GLK","verify / apply / restore")
        if action not in ("verify","apply","restore"):
            return
        backup=filedialog.askdirectory(title="Backup parent / مجلد النسخة الاحتياطية")
        if not backup:
            return
        path=Path(backup) if action=="restore" else Path(backup)/(Path(patch).stem+".backup")
        if action!="verify" and not messagebox.askyesno("GLK",f"{action}\n{game}\n{path}"):
            return
        self.run("Installer / المثبّت",lambda:install(game,Path(patch),path,action),
                 lambda n:self.status.set(f"{action}: {n} files • {path}"))

    def docs(self):
        import webbrowser
        folder=HOME if (HOME/"Documentation").is_dir() else HOME.parent
        webbrowser.open((folder/"Documentation/Guide.html").resolve().as_uri())


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--ui-smoke",type=Path)
    p.add_argument("--sync-smoke", type=Path)
    p.add_argument("--font-smoke", type=Path)
    p.add_argument("--dependency-smoke", type=Path)
    a=p.parse_args()
    if a.dependency_smoke:
        import bidi.algorithm as b
        from glk_core import RESHAPER
        base = HOME if getattr(sys, "frozen", False) else HOME.parent
        expected = (base / "ThirdParty" / "python-bidi").resolve()
        assert Path(b.__file__).resolve().is_relative_to(expected)
        value = b.get_display(RESHAPER.reshape("مرحبا بالعالم"))
        assert value and value != "مرحبا بالعالم"
        atomic(a.dependency_smoke, (str(Path(b.__file__).resolve()) + "\n" + value).encode("utf-8"))
        return
    root=tk.Tk()
    window=Window(root)
    if a.font_smoke:
        from PIL import Image, ImageTk
        from glk_font import preview
        img=ImageTk.PhotoImage(Image.new("RGB",(16,16)))
        assert img.width()==16 and callable(window.atlas_preview) and callable(preview)
        atomic(a.font_smoke,b"Frozen UI atlas dependencies loaded\n")
        root.destroy()
        return
    if a.sync_smoke:
        assert window.settings["sync"] and callable(window.from_arabic)
        sample = {"original": "مرجع", "arabic_reference": "", "translation": ""}
        assert seed_from_arabic([sample])[0]["arabic_reference"] == "مرجع"
        atomic(a.sync_smoke, b"Frozen GLK synchronization modules and Arabic project seed loaded\n")
        root.destroy()
        return
    if a.ui_smoke:
        window.switch()
        root.update()
        assert root.title().startswith("Ghosts Localization Kit")
        atomic(a.ui_smoke,b"Tk GUI startup and Arabic toggle passed\n")
        root.destroy()
        return
    root.mainloop()


if __name__=="__main__":
    main()

