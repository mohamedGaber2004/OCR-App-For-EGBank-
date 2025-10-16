import tkinter as tk
from tkinter import filedialog, messagebox, ttk, simpledialog
from PIL import Image, ImageTk
import easyocr
import numpy as np
import os
import pandas as pd
import threading
import datetime
import re
from pdf2image import convert_from_path
from PIL import ImageEnhance

CACHE_DIR = os.path.join(os.getcwd(), "models_cache")
os.makedirs(CACHE_DIR, exist_ok=True)

# --- EGBank Luxury Theme Colors ---
EG_GREEN = "#00b6b3"
EG_BLUE = "#1a355e"
EG_BG = "#f5faff"
EG_YELLOW = "#ffc107"
LUXURY_FONT = ("Montserrat", 13)  # Fallback to Arial if Montserrat not available

# --- Try to set luxury font globally ---
try:
    import tkinter.font as tkfont
    default_font = tkfont.nametofont("TkDefaultFont")
    default_font.config(family="Montserrat", size=13)
except Exception:
    pass  # If Montserrat not available, fallback to system default

class SettingsDialog(simpledialog.Dialog):
    def body(self, master):
        tk.Label(master, text="OCR Languages (comma separated):").grid(row=0)
        self.lang_entry = tk.Entry(master)
        self.lang_entry.insert(0, "en,ar")
        self.lang_entry.grid(row=0, column=1)
        tk.Label(master, text="Default Output Folder:").grid(row=1)
        self.folder_entry = tk.Entry(master)
        self.folder_entry.insert(0, os.getcwd())
        self.folder_entry.grid(row=1, column=1)
        tk.Label(master, text="USD to EGP Rate:").grid(row=2)
        self.rate_entry = tk.Entry(master)
        self.rate_entry.insert(0, "30.0")
        self.rate_entry.grid(row=2, column=1)
        return self.lang_entry

    def apply(self):
        try:
            rate = float(self.rate_entry.get())
        except ValueError:
            rate = 0.0
        self.result = {
            "languages": [lang.strip() for lang in self.lang_entry.get().split(",")],
            "output_folder": self.folder_entry.get(),
            "conversion_rate": rate
        }

def preprocess_image(image):
    gray = image.convert('L')
    enhancer = ImageEnhance.Contrast(gray)
    enhanced = enhancer.enhance(2.0)
    # Binarize
    bw = enhanced.point(lambda x: 0 if x < 128 else 255, '1')
    return bw

def arabic_to_western_digits(s):
    arabic_digits = '٠١٢٣٤٥٦٧٨٩'
    western_digits = '0123456789'
    trans = str.maketrans(arabic_digits, western_digits)
    return s.translate(trans)

class ImageCropEasyOCRApp:
    def __init__(self, root):
        self.root = root
        self.root.title("EGBank OCR Extractor")
        self.root.geometry("1200x800")
        self.root.configure(bg=EG_BG)
        self.reader = None
        self.settings = {"languages": ["en", "ar"], "output_folder": os.getcwd(), "conversion_rate": 30.0}
        self.zoom_factor = 1.0
        eg_green = EG_GREEN
        eg_blue = EG_BLUE
        eg_bg = EG_BG
        self.sum_usd = 0.0
        self.sum_egp = 0.0

        # --- Luxury Header ---
        header = tk.Frame(root, bg=eg_bg)
        header.pack(fill="x", pady=(10,0))
        try:
            logo = ImageTk.PhotoImage(Image.open("egbank_logo.png").resize((120,50)))
            tk.Label(header, image=logo, bg=eg_bg).pack(side="left", padx=(20,10))
            self.logo = logo
        except:
            tk.Label(header, text="EGBank", font=("Montserrat",28,"bold"), fg=eg_green, bg=eg_bg).pack(side="left", padx=(20,10))
        tk.Label(header, text="OCR Text Extractor", font=("Montserrat",22,"bold"), fg=eg_blue, bg=eg_bg).pack(side="left", padx=10)
        tk.Label(header, text="v1.0", font=("Montserrat",10), fg=eg_blue, bg=eg_bg).pack(side="right", padx=10)
        tk.Button(header, text="❓", font=("Montserrat",16,"bold"), bg=eg_green, fg="white", command=self.show_help, width=3, relief="flat", bd=0, highlightthickness=0, activebackground=EG_YELLOW, activeforeground=eg_blue).pack(side="right", padx=20)
        tk.Button(header, text="⚙", font=("Montserrat",16,"bold"), bg=eg_blue, fg="white", command=self.show_settings, width=3, relief="flat", bd=0, highlightthickness=0, activebackground=EG_YELLOW, activeforeground=eg_blue).pack(side="right", padx=5)

        # --- Luxury Controls ---
        ctrl = tk.Frame(root, bg=eg_bg)
        ctrl.pack(fill="x", pady=10)
        self.select_btn = tk.Button(ctrl, text="📂 Select Images/PDF", command=self.select_images, font=LUXURY_FONT, bg=eg_green, fg="white", width=15, relief="flat", bd=0, highlightthickness=0, activebackground=EG_YELLOW, activeforeground=eg_blue)
        self.select_btn.pack(side="left", padx=10)
        self.prev_btn  = tk.Button(ctrl, text="⏮ Previous", command=self.prev_img, state="disabled", font=LUXURY_FONT, bg="#bdbdbd", fg=eg_blue, width=10, relief="flat", bd=0, highlightthickness=0, activebackground=EG_YELLOW, activeforeground=eg_blue)
        self.prev_btn.pack(side="left", padx=5)
        self.next_btn  = tk.Button(ctrl, text="Next ⏭",     command=self.next_img, state="disabled", font=LUXURY_FONT, bg="#bdbdbd", fg=eg_blue, width=10, relief="flat", bd=0, highlightthickness=0, activebackground=EG_YELLOW, activeforeground=eg_blue)
        self.next_btn.pack(side="left", padx=5)
        self.crop_btn  = tk.Button(ctrl, text="✂️ Crop & Extract", command=self.crop_and_extract_text, state="disabled", font=LUXURY_FONT, bg=eg_blue, fg="white", width=18, relief="flat", bd=0, highlightthickness=0, activebackground=EG_YELLOW, activeforeground=eg_blue)
        self.crop_btn.pack(side="left", padx=10)
        self.save_btn  = tk.Button(ctrl, text="💾 Save", command=self.save_dialog, state="disabled", font=LUXURY_FONT, bg=EG_YELLOW, fg=eg_blue, width=15, relief="flat", bd=0, highlightthickness=0, activebackground=eg_green, activeforeground="white")
        self.save_btn.pack(side="left", padx=10)
        self.undo_btn  = tk.Button(ctrl, text="↩️ Undo", command=self.undo_last, state="disabled", font=LUXURY_FONT, bg="#e57373", fg="white", width=12, relief="flat", bd=0, highlightthickness=0, activebackground=EG_YELLOW, activeforeground=eg_blue)
        self.undo_btn.pack(side="left", padx=10)
        self.clear_btn = tk.Button(ctrl, text="🧹 Clear All", command=self.clear_all, state="disabled", font=LUXURY_FONT, bg="#607d8b", fg="white", width=12, relief="flat", bd=0, highlightthickness=0, activebackground=EG_YELLOW, activeforeground=eg_blue)
        self.clear_btn.pack(side="left", padx=10)

        # Main layout (canvas + right)
        main = tk.Frame(root, bg=eg_bg)
        main.pack(fill="both", expand=True, padx=20, pady=(0,10))

        main.columnconfigure(0, weight=7)  # Canvas: 70%
        main.columnconfigure(1, weight=3)  # Right: 30%
        main.rowconfigure(0, weight=1)

        # Canvas (left half)
        cframe = tk.Frame(main, bg=eg_bg)
        cframe.grid(row=0, column=0, sticky="nsew")

        # Output & summary (right half)
        right = tk.Frame(main, bg=eg_bg)
        right.grid(row=0, column=1, sticky="nsew", padx=(10,0), pady=5)
        # REMOVE right.pack(...)

        right.rowconfigure(0, weight=1)  # Tables row
        right.rowconfigure(1, weight=0)  # Summary row
        right.columnconfigure(0, weight=1)
        right.columnconfigure(1, weight=1)

        # USD and EGP tables side by side
        self.usd_frame = tk.LabelFrame(right, text="Current Values", font=("Montserrat",13,"bold"), fg=eg_blue, bg=eg_bg)
        self.usd_frame.grid(row=0, column=0, sticky="nsew", padx=(0,5), pady=5)
        self.usd_widget = tk.Text(self.usd_frame, wrap="word", font=("Consolas",12), bg="#eaf6fb", fg=eg_blue)
        self.usd_widget.pack(fill="both", expand=True, padx=10, pady=10)

        self.egp_frame = tk.LabelFrame(right, text="EGP Values", font=("Montserrat",13,"bold"), fg=eg_blue, bg=eg_bg)
        self.egp_frame.grid(row=0, column=1, sticky="nsew", padx=(5,0), pady=5)
        self.egp_widget = tk.Text(self.egp_frame, wrap="word", font=("Consolas",12), bg="#eaf6fb", fg=eg_blue)
        self.egp_widget.pack(fill="both", expand=True, padx=10, pady=10)

        # Summary below the tables
        sumframe = tk.LabelFrame(right, text="Summary", font=("Montserrat",13,"bold"), fg=eg_blue, bg=eg_bg)
        sumframe.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10,0))
        self.sum_label = tk.Label(sumframe, text="Sum: 0", font=("Consolas",12), bg="#eaf6fb", fg=eg_blue)
        self.sum_label.pack(side="left", padx=10, pady=10)
        self.conv_var = tk.BooleanVar()
        tk.Checkbutton(sumframe, text="Convert USD→EGP", variable=self.conv_var,
                    bg="#eaf6fb", fg=eg_blue, command=self.update_text_output).pack(side="right", padx=10)

        self.progress = ttk.Progressbar(root, mode="indeterminate")
        self.progress.pack(fill="x", padx=20, pady=(0,10))
        self.progress.pack_forget()

        # State
        self.images = []
        self.photo_refs = []
        self.idx = -1
        self.crop_rect = None
        self.start_x = self.start_y = 0
        self.curr_text = ""
        self.extracted_texts = []
        self.original_imgs = []
        self.current_img_idx = -1
        self.cropped_images = []
        self.tk_imgs = []
        self.tk_img = None
        self.sum_usd = 0.0
        self.convert_var = self.conv_var
        self.convert_to_egp = self.conv_var
        self.displayed_img_size = (0, 0)  # Add this line

        # Canvas setup
        self.hbar = tk.Scrollbar(cframe, orient="horizontal")
        self.vbar = tk.Scrollbar(cframe, orient="vertical")
        self.canvas = tk.Canvas(
            cframe, bg="white", cursor="cross",
            xscrollcommand=self.hbar.set, yscrollcommand=self.vbar.set,
            highlightthickness=2, highlightbackground=eg_green,
            width=1800, height=700  # <-- Add or increase these values
        )
        self.hbar.config(command=self.canvas.xview)
        self.vbar.config(command=self.canvas.yview)
        self.hbar.pack(side="bottom", fill="x")
        self.vbar.pack(side="right", fill="y")
        self.canvas.pack(fill="both", expand=True)

        # Bindings (move this block here, after self.canvas is created)
        bindings = [
            ("<ButtonPress-1>", self.start_crop),
            ("<B1-Motion>", self.draw_crop),
            ("<ButtonRelease-1>", lambda e: self.crop_btn.config(state="normal")),
            ("<Configure>", lambda e: self.refresh()),
            ("<MouseWheel>", self.on_zoom),      # Windows and Mac trackpad
            ("<Button-4>", self.on_zoom),        # Linux scroll up
            ("<Button-5>", self.on_zoom),        # Linux scroll down
            ("<ButtonPress-2>", lambda e: self.canvas.scan_mark(e.x, e.y)),
            ("<B2-Motion>", lambda e: self.canvas.scan_dragto(e.x, e.y, 1))
        ]
        for ev, fn in bindings:
            self.canvas.bind(ev, fn)


    def show_help(self):
        messagebox.showinfo("About EGBank OCR Extractor",
            "EGBank OCR Extractor\n\n"
            "• Batch process images/PDFs\n"
            "• Crop, preview, and edit text\n"
            "• Sum numeric values with comma support\n"
            "• Optional USD → EGP conversion\n"
            "• Save as Excel/CSV\n"
            "• Undo and clear features\n"
            "• Manage languages, folder, conversion rate in settings\n\n"
            "Powered by Mohamed Gaber.")

    def show_settings(self):
        d = SettingsDialog(self.root)
        if d.result:
            self.settings.update(d.result)
            self.reader = None

    def select_images(self):
        files = filedialog.askopenfilenames(
            filetypes=[("Image/PDF", "*.png *.jpg *.jpeg *.bmp *.gif *.pdf")]
        )
        if not files:
            return
        imgs = []
        for f in files:
            if f.lower().endswith('.pdf'):
                try:
                    imgs.extend(convert_from_path(f, dpi=300))
                except Exception as e:
                    messagebox.showerror("PDF Error", str(e))
            else:
                imgs.append(Image.open(f))
        if not imgs:
            messagebox.showwarning("No Images", "No valid files loaded.")
            return
        self.images = imgs
        self.original_imgs = imgs  # <-- Add this line
        self.idx = 0   # <-- And this line
        self.zoom_factor = 1.0
        self.display()
        self.prev_btn.config(state="disabled")
        self.next_btn.config(state=("normal" if len(imgs)>1 else "disabled"))
        self.crop_btn.config(state="normal")
        self.reset_output()

    def display_image(self, image):
        canvas_w = self.canvas.winfo_width() or 800
        canvas_h = self.canvas.winfo_height() or 600
        img_ratio = image.width / image.height
        canvas_ratio = canvas_w / canvas_h
        if img_ratio > canvas_ratio:
            new_w = int(canvas_w * self.zoom_factor)
            new_h = int((canvas_w / img_ratio) * self.zoom_factor)
        else:
            new_h = int(canvas_h * self.zoom_factor)
            new_w = int((canvas_h * img_ratio) * self.zoom_factor)
        resized = image.resize((new_w, new_h), Image.LANCZOS)
        tk_img = ImageTk.PhotoImage(resized)
        self.tk_imgs.append(tk_img)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=tk_img)
        self.canvas.config(scrollregion=(0, 0, new_w, new_h))
        self.tk_img = tk_img  # Ensure tk_img is set
        self.displayed_img_size = (new_w, new_h)  # Store displayed size

    def on_zoom(self, event):
        # Unified zoom handler for all platforms
        if hasattr(event, 'delta') and event.delta:
            if event.delta > 0:
                self.zoom_factor *= 1.1
            else:
                self.zoom_factor /= 1.1
        elif hasattr(event, 'num'):
            if event.num == 4:
                self.zoom_factor *= 1.1
            elif event.num == 5:
                self.zoom_factor /= 1.1
        self.zoom_factor = max(0.2, min(self.zoom_factor, 5.0))  # Clamp zoom
        if self.images and self.idx >= 0:
            self.display()

    def on_canvas_resize(self, event):
        if self.images and self.idx >= 0:
            self.display()

    def show_next_image(self):
        if self.idx < len(self.original_imgs) - 1:
            self.idx += 1
            self.display()
            self.text_output.delete("1.0", tk.END)
            self.sum_label.config(text="Sum: 0")
            self.prev_btn.config(state="normal")
            if self.idx == len(self.original_imgs) - 1:
                self.next_btn.config(state="disabled")
            else:
                self.next_btn.config(state="normal")

    def show_previous_image(self):
        if self.idx > 0:
            self.idx -= 1
            self.display()
            self.text_output.delete("1.0", tk.END)
            self.summary_label.config(text="Sum: 0")
            self.next_btn.config(state="normal")
            if self.idx == 0:
                self.prev_btn.config(state="disabled")
            else:
                self.prev_btn.config(state="normal")

    def init_reader(self):
        try:
            self.reader = easyocr.Reader(self.settings["languages"])
        except Exception as e:
            return str(e)
        return None

    def ensure_reader(self):
        if self.reader:
            return True
        err = self.init_reader()
        if err:
            retry = messagebox.askretrycancel("Model Download Failed", f"{err}\n\nRetry?")
            if retry:
                return self.ensure_reader()
            return False
        return True

    def compute_sum(self, text):
        # Only sum lines that look like numbers
        lines = text.splitlines()
        nums = []
        for line in lines:
            line_clean = line.replace("$", "").replace(",", "").strip()
            try:
                num = float(line_clean)
                nums.append(num)
            except ValueError:
                continue
        total = sum(nums)
        usd_total = None
        if '$' in text and self.convert_var.get():
            rate = self.settings.get("conversion_rate", 0)
            usd_total = total * rate
        return total, usd_total
    
    def update_summary(self):
        self.sum_label.config(text=f"Sum: ${self.sum_usd:.2f} / {self.sum_egp:.2f} EGP")

    def crop_and_extract_text(self):
        if not self.ensure_reader():
            messagebox.showerror("OCR Error", "OCR model not loaded.")
            return

        if not self.crop_rect or not self.images:
            messagebox.showwarning("No Crop", "Draw a crop rectangle first.")
            return

        coords = self.canvas.coords(self.crop_rect)
        if len(coords) != 4 or coords[0] == coords[2] or coords[1] == coords[3]:
            messagebox.showwarning("Invalid Crop", "Select a valid area.")
            return

        x1, y1, x2, y2 = map(int, coords)
        img = self.images[self.idx]

        disp_w, disp_h = self.displayed_img_size
        if disp_w == 0 or disp_h == 0:
            messagebox.showerror("Error", "Displayed image size is zero.")
            return

        scale_x = img.width  / disp_w
        scale_y = img.height / disp_h
        crop_box = (
            int(x1 * scale_x),
            int(y1 * scale_y),
            int(x2 * scale_x),
            int(y2 * scale_y),
        )

        cropped = img.crop(crop_box)
        self.cropped_images.append(cropped)

        parsed = self.ocr_and_parse(cropped)
        if parsed is None:
            return

        # parsed["numbers"] is now a list of the balances you cropped
        self.extracted_texts.append(parsed["text"])
        self.sum_usd = parsed["total"]   # total of matched numbers
        self.update_text_output()

        self.canvas.delete(self.crop_rect)
        self.crop_rect = None

        return parsed


    def ocr_and_parse(self, image):
        """
        OCR restricted to digits, extracts all numbers, sums them,
        and returns a dict with the raw text plus numeric results.
        """
        try:
            # allowlist forces OCR to only look for 0-9, comma, and dot
            ocr_results = self.reader.readtext(
                np.array(image),
                detail=1,
                allowlist="0123456789,.,٠١٢٣٤٥٦٧٨٩"
            )
        except Exception as e:
            messagebox.showerror("OCR Failure", f"Error during OCR:\n{e}")
            return None

        # combine whatever it did detect (likely just numbers)
        combined_text = "\n".join(r[1] for r in ocr_results).strip()
        combined_text = arabic_to_western_digits(combined_text)
        print("OCR Output:", combined_text)

        # pull out every group of digits (with optional commas or decimal part)
        matches = re.findall(r'(?<!\w)(\d+(?:,\d{3})*(?:\.\d+)?)(?!\w)', combined_text)

        lines = combined_text.splitlines()
        numbers = []
        for line in lines:
            nums = re.findall(r'\d+(?:,\d{3})*(?:\.\d+)?', line)
            if nums:
                try:
                    val = float(nums[0].replace(",", ""))
                    if val >= 1000:
                        numbers.append(val)
                except ValueError:
                    continue

        total = sum(numbers)

        # store for UI or later inspection
        self.last_usd_lines = [f"{n:.2f}" for n in numbers]
        self.sum_usd       = total

        return {
            "text":     combined_text,
            "numbers":  self.last_usd_lines,
            "total":    total
        }




    def display(self):
        img = self.images[self.idx]
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w < 1 or h < 1:
            w, h = 800, 600
        ar, cr = img.width/img.height, w/h
        if ar > cr:
            nw, nh = int(w*self.zoom_factor), int((w/ar)*self.zoom_factor)
        else:
            nh, nw = int(h*self.zoom_factor), int((h*ar)*self.zoom_factor)
        resized = img.resize((nw, nh), Image.LANCZOS)
        photo = ImageTk.PhotoImage(resized)
        self.photo_refs = [photo]
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=photo)
        self.canvas.config(scrollregion=(0, 0, nw, nh))
        self.displayed_img_size = (nw, nh)  # <-- Add this line
        # Remove any crop rectangle when displaying a new image
        if self.crop_rect:
            self.canvas.delete(self.crop_rect)
            self.crop_rect = None

    def prev_img(self):
        if self.idx > 0:
            self.idx -= 1
            self.display()
        self.prev_btn.config(state=("disabled" if self.idx==0 else "normal"))
        self.next_btn.config(state="normal")
        self.reset_output()

    def next_img(self):
        if self.idx < len(self.images)-1:
            self.idx += 1
            self.display()
        self.next_btn.config(state=("disabled" if self.idx==len(self.images)-1 else "normal"))
        self.prev_btn.config(state="normal")
        self.reset_output()

    def start_crop(self, event):
        if self.crop_rect:
            self.canvas.delete(self.crop_rect)
        self.start_x = self.canvas.canvasx(event.x)
        self.start_y = self.canvas.canvasy(event.y)
        self.crop_rect = self.canvas.create_rectangle(
            self.start_x, self.start_y, self.start_x, self.start_y,
            outline=EG_GREEN, width=2
        )
        self.crop_btn.config(state="disabled")
    
    def draw_crop(self, event):
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        if self.crop_rect:
            self.canvas.coords(self.crop_rect, self.start_x, self.start_y, x, y)

    def update_text_output(self):
        rate = self.settings.get("conversion_rate", 30.0)
        usd_values = []
        egp_values = []
        convert = self.conv_var.get()
        # Use the same regex as ocr_and_parse
        for text in self.extracted_texts:
            matches = re.findall(r'[$€£]?\s*\d[\d,]*\.?\d*', text)
            for val in matches:
                val_clean = val.replace("$", "").replace("€", "").replace("£", "").replace(",", "").strip()
                try:
                    usd = float(val_clean)
                    usd_values.append(f"{usd:.2f}")
                    if convert:
                        egp = usd * rate
                        egp_values.append(f"{egp:.2f}")
                except ValueError:
                    continue
        self.usd_widget.delete("1.0", "end")
        self.usd_widget.insert("end", "\n".join(usd_values))
        self.egp_widget.delete("1.0", "end")
        self.egp_widget.insert("end", "\n".join(egp_values) if convert else "")
        self.last_usd_lines = usd_values
        self.last_egp_lines = egp_values
        self.sum_usd = sum([float(x) for x in usd_values]) if usd_values else 0.0
        self.sum_egp = sum([float(x) for x in egp_values]) if egp_values else 0.0
        self.save_btn.config(state="normal" if usd_values else "disabled")
        self.undo_btn.config(state="normal" if usd_values else "disabled")
        self.clear_btn.config(state="normal" if usd_values else "disabled")
        self.update_summary()

    def clear_output(self):
        self.extracted_texts.clear()
        self.cropped_images.clear()
        self.sum_usd = 0.0
        self.update_text_output()

    def save_crops(self):
        if not self.cropped_images:
            messagebox.showinfo("No crops", "Nothing to save.")
            return
        folder = filedialog.askdirectory()
        if not folder:
            return
        for i, img in enumerate(self.cropped_images):
            img.save(os.path.join(folder, f"crop_{i+1}.png"))
        messagebox.showinfo("Saved", f"{len(self.cropped_images)} cropped images saved.")

    def zoom(self, event):
        if not self.original_imgs:
            return
        scale = 1.1 if event.delta > 0 else 0.9
        img = self.original_imgs[self.current_img_idx]
        w, h = int(img.width * scale), int(img.height * scale)
        img_resized = img.resize((w, h), Image.LANCZOS)  # <-- Fix here
        self.tk_img = ImageTk.PhotoImage(img_resized)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.tk_img)
        self.canvas.config(scrollregion=self.canvas.bbox("all"))


    # --- Fix button logic ---
    def reset_output(self, enable=False):
        self.current_text = ""
        self.usd_widget.delete("1.0", tk.END)
        self.egp_widget.delete("1.0", tk.END)
        self.sum_label.config(text="Sum: 0")
        for btn in [self.save_btn, self.undo_btn, self.clear_btn]:
            btn.config(state=("normal" if enable else "disabled"))

    def undo_last(self):
        if self.extracted_texts:
            self.extracted_texts.pop()
            self.usd_widget.delete("1.0", tk.END)
            self.egp_widget.delete("1.0", tk.END)
            self.sum_label.config(text="Sum: 0")
            self.sum_usd = 0.0
            self.sum_egp = 0.0
            if self.extracted_texts:
                self.update_text_output()
            if not self.extracted_texts:
                self.save_btn.config(state="disabled")
                self.undo_btn.config(state="disabled")
                self.clear_btn.config(state="disabled")

    def clear_all(self):
        self.extracted_texts.clear()
        self.usd_widget.delete("1.0", tk.END)
        self.egp_widget.delete("1.0", tk.END)
        self.sum_label.config(text="Sum: 0")
        self.save_btn.config(state="disabled")
        self.undo_btn.config(state="disabled")
        self.clear_btn.config(state="disabled")
        self.last_egp_lines = []
        self.last_usd_lines = []
        self.sum_usd = 0.0
        self.sum_egp = 0.0

    def save_dialog(self):
        if self.conv_var.get():
            # Checkbox checked: save EGP values
            egp_text = self.egp_widget.get("1.0", tk.END).strip()
            texts = [egp_text]
            col_names = ["EGP Values"]
        else:
            # Checkbox not checked: save USD values
            usd_text = self.usd_widget.get("1.0", tk.END).strip()
            texts = [usd_text]
            col_names = ["Current Values"]
        self.save_to_file(texts, col_names)

    def save_to_file(self, texts, col_names=None):
        filetypes = [("Excel Files", "*.xlsx"), ("CSV Files", "*.csv")]
        file_path = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=filetypes,
            initialdir=self.settings["output_folder"],
            title="Save File"
        )
        if not file_path:
            return

        if col_names is None:
            col_names = [f"Extracted {i+1}" for i in range(len(texts))]
        columns = [text.splitlines() for text in texts]
        max_rows = max(len(col) for col in columns)
        for col in columns:
            col += [""] * (max_rows - len(col))

        new_df = pd.DataFrame({col_names[i]: columns[i] for i in range(len(columns))})
        new_df["Timestamp"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        try:
            if os.path.exists(file_path):
                # File exists: append as new column(s)
                if file_path.endswith(".csv"):
                    old_df = pd.read_csv(file_path)
                else:
                    old_df = pd.read_excel(file_path)
                # Avoid duplicate column names
                for col in new_df.columns:
                    base = col
                    i = 2
                    while col in old_df.columns:
                        col = f"{base} {i}"
                        i += 1
                    old_df[col] = new_df[base]
                old_df.to_csv(file_path, index=False) if file_path.endswith(".csv") else old_df.to_excel(file_path, index=False)
            else:
                # New file
                new_df.to_csv(file_path, index=False) if file_path.endswith(".csv") else new_df.to_excel(file_path, index=False)
            messagebox.showinfo("Success", "Text saved successfully!")
        except PermissionError:
            messagebox.showerror("Permission Error", "Cannot write to the selected file. Please close it if open and try again.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save file:\n{e}")

    def refresh(self):
        if self.images and self.idx >= 0:
            self.display()
        # New code to update USD and EGP text widgets
        if self.extracted_texts:
            usd_text = "\n".join(self.last_usd_lines)
            egp_text = "\n".join(self.last_egp_lines)
            self.usd_widget.delete("1.0", "end")
            self.usd_widget.insert("end", usd_text)
            self.egp_widget.delete("1.0", "end")
            self.egp_widget.insert("end", egp_text)

if __name__ == "__main__":
    root = tk.Tk()
    app = ImageCropEasyOCRApp(root)
    root.mainloop()
