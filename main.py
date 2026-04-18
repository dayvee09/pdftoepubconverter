import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
import subprocess
import threading
import os
import queue

class PDFToEPUBConverter:
    def __init__(self, root):
        self.root = root
        self.root.title("PDF to EPUB Converter for Kindle")
        self.root.geometry("700x650")
        self.pdf_path = tk.StringVar()
        self.cover_path = tk.StringVar()
        self.title_var = tk.StringVar()
        self.authors_var = tk.StringVar()
        self.language_var = tk.StringVar(value="en")
        self.publisher_var = tk.StringVar()
        self.series_var = tk.StringVar()
        self.output_var = tk.StringVar()
        self.converting = False
        self.log_queue = queue.Queue()
        self.build_ui()

    def build_ui(self):
        # Title
        title_label = tk.Label(self.root, text="PDF to EPUB Converter for Kindle Paperwhite", font=("Arial", 16, "bold"))
        title_label.pack(pady=10)

        # PDF Frame
        pdf_frame = tk.Frame(self.root)
        pdf_frame.pack(fill="x", padx=20, pady=5)
        tk.Label(pdf_frame, text="PDF File:", font=("Arial", 10, "bold")).pack(anchor="w")
        pdf_entry_frame = tk.Frame(pdf_frame)
        pdf_entry_frame.pack(fill="x", pady=2)
        tk.Entry(pdf_entry_frame, textvariable=self.pdf_path, width=70, font=("Arial", 9)).pack(side="left", fill="x", expand=True)
        tk.Button(pdf_entry_frame, text="Browse", command=self.browse_pdf, width=10).pack(side="right", padx=(5,0))

        # Cover Frame
        cover_frame = tk.Frame(self.root)
        cover_frame.pack(fill="x", padx=20, pady=5)
        tk.Label(cover_frame, text="Cover Image (optional):", font=("Arial", 10, "bold")).pack(anchor="w")
        cover_entry_frame = tk.Frame(cover_frame)
        cover_entry_frame.pack(fill="x", pady=2)
        tk.Entry(cover_entry_frame, textvariable=self.cover_path, width=70, font=("Arial", 9)).pack(side="left", fill="x", expand=True)
        tk.Button(cover_entry_frame, text="Browse", command=self.browse_cover, width=10).pack(side="right", padx=(5,0))

        # Metadata Frame
        meta_frame = tk.LabelFrame(self.root, text="Metadata", font=("Arial", 10, "bold"), padx=10, pady=10)
        meta_frame.pack(fill="x", padx=20, pady=10)
        fields = [
            ("Title:", self.title_var),
            ("Authors (comma-separated):", self.authors_var),
            ("Language:", self.language_var),
            ("Publisher:", self.publisher_var),
            ("Series:", self.series_var)
        ]
        for i, (label, var) in enumerate(fields):
            tk.Label(meta_frame, text=label, font=("Arial", 9)).grid(row=i, column=0, sticky="w", pady=2, padx=(0,10))
            tk.Entry(meta_frame, textvariable=var, width=50, font=("Arial", 9)).grid(row=i, column=1, pady=2, sticky="w")

        # Output Frame
        output_frame = tk.Frame(self.root)
        output_frame.pack(fill="x", padx=20, pady=5)
        tk.Label(output_frame, text="Output EPUB:", font=("Arial", 10, "bold")).pack(anchor="w")
        output_entry_frame = tk.Frame(output_frame)
        output_entry_frame.pack(fill="x", pady=2)
        tk.Entry(output_entry_frame, textvariable=self.output_var, width=70, font=("Arial", 9)).pack(side="left", fill="x", expand=True)
        tk.Button(output_entry_frame, text="Browse", command=self.browse_output, width=10).pack(side="right", padx=(5,0))

        # Buttons Frame
        button_frame = tk.Frame(self.root)
        button_frame.pack(pady=15)
        self.convert_btn = tk.Button(button_frame, text="Convert", command=self.start_convert, bg="#4CAF50", fg="white", font=("Arial", 12, "bold"), width=12, height=1)
        self.convert_btn.pack(side="left", padx=10)
        tk.Button(button_frame, text="Clear All", command=self.clear_all, font=("Arial", 10), width=12).pack(side="left", padx=10)
        tk.Button(button_frame, text="Quit", command=self.root.quit, bg="#f44336", fg="white", font=("Arial", 10), width=12).pack(side="left", padx=10)

        # Progress Bar
        self.progress = ttk.Progressbar(self.root, mode="indeterminate", length=600)
        self.progress.pack(fill="x", padx=20, pady=(0,10))

        # Log Frame
        log_frame = tk.LabelFrame(self.root, text="Conversion Log", font=("Arial", 10, "bold"), padx=10, pady=10)
        log_frame.pack(fill="both", expand=True, padx=20, pady=(0,10))
        self.log_text = scrolledtext.ScrolledText(log_frame, height=10, font=("Consolas", 9), state="normal")
        self.log_text.pack(fill="both", expand=True)

    def browse_pdf(self):
        path = filedialog.askopenfilename(title="Select PDF Book", filetypes=[("PDF files", "*.pdf")])
        if path:
            self.pdf_path.set(path)
            name = os.path.splitext(os.path.basename(path))[0]
            if not self.title_var.get():
                self.title_var.set(name)
            if not self.output_var.get():
                self.output_var.set(os.path.splitext(path)[0] + ".epub")

    def browse_cover(self):
        path = filedialog.askopenfilename(title="Select Cover Image", filetypes=[("Image files", "*.jpg;*.jpeg;*.png;*.gif")])
        if path:
            self.cover_path.set(path)

    def browse_output(self):
        path = filedialog.asksaveasfilename(title="Save EPUB As", defaultextension=".epub", filetypes=[("EPUB files", "*.epub")])
        if path:
            self.output_var.set(path)

    def clear_all(self):
        self.pdf_path.set("")
        self.cover_path.set("")
        self.title_var.set("")
        self.authors_var.set("")
        self.language_var.set("en")
        self.publisher_var.set("")
        self.series_var.set("")
        self.output_var.set("")
        self.log_text.delete(1.0, tk.END)
        self.progress.stop()

    def start_convert(self):
        if self.converting:
            return
        pdf = self.pdf_path.get().strip()
        if not pdf or not os.path.isfile(pdf):
            messagebox.showerror("Error", "Please select a valid PDF file.")
            return
        epub = self.output_var.get().strip()
        if not epub:
            epub = os.path.splitext(pdf)[0] + ".epub"
            self.output_var.set(epub)
        title = self.title_var.get().strip()
        if not title:
            messagebox.showerror("Error", "Title is required.")
            return
        cover = self.cover_path.get().strip()
        if cover and not os.path.isfile(cover):
            messagebox.showerror("Error", "Cover image file not found.")
            return
        out_dir = os.path.dirname(epub) or "."
        if out_dir and not os.access(out_dir, os.W_OK | os.X_OK):
            messagebox.showerror("Error", "Cannot write to output directory.")
            return
        # Check Calibre
        try:
            result = subprocess.run(["ebook-convert", "--version"], capture_output=True, check=True, text=True, timeout=10)
            self.append_log(f"Calibre OK: {result.stdout.splitlines()[0] if result.stdout else 'version'}\n")
        except Exception as e:
            messagebox.showerror("Calibre Error", f"ebook-convert not available:\n{str(e)}\nInstall Calibre and add to PATH.")
            return
        self.converting = True
        self.convert_btn.config(state="disabled", text="Converting...")
        self.progress.start(20)
        thread = threading.Thread(target=self.run_conversion, args=(pdf, epub, title, cover))
        thread.daemon = True
        thread.start()
        self.process_queue()

    def append_log(self, text):
        self.log_text.insert(tk.END, text)
        self.log_text.see(tk.END)
        self.log_text.update()

    def run_conversion(self, pdf, epub, title, cover):
        authors = self.authors_var.get().strip()
        publisher = self.publisher_var.get().strip()
        series = self.series_var.get().strip()
        language = self.language_var.get().strip()
        cmd = [
            "ebook-convert", pdf, epub,
            "--title", title
        ]
        if authors:
            cmd += ["--authors", authors]
        if language:
            cmd += ["--language", language]
        if publisher:
            cmd += ["--publisher", publisher]
        if series:
            cmd += ["--series", series]
        cmd += [
            "--toc-threshold", "0",
            "--pretty-print",
            "--max-toc-links", "50"
        ]
        if cover:
            cmd += ["--cover", cover]
        self.root.after(0, lambda: self.append_log(f"Command: {' '.join(cmd)}\n"))
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1, universal_newlines=True)
            for line in iter(proc.stdout.readline, ''):
                self.log_queue.put(line)
            rc = proc.wait()
            if rc == 0:
                self.root.after(0, lambda: messagebox.showinfo("Success!", f"EPUB created successfully:\n{epub}\n\nReady to upload to your Kindle Paperwhite!"))
                self.root.after(0, lambda: self.append_log("=== Conversion completed successfully ===\n"))
            else:
                self.root.after(0, lambda: messagebox.showerror("Conversion Failed", "Check the log for details."))
        except subprocess.TimeoutExpired:
            proc.kill()
            self.root.after(0, lambda: self.append_log("Conversion timed out.\n"))
        except Exception as e:
            self.root.after(0, lambda: self.append_log(f"Error: {str(e)}\n"))
        finally:
            self.root.after(0, self.finish_conversion)

    def finish_conversion(self):
        self.progress.stop()
        self.converting = False
        self.convert_btn.config(state="normal", text="Convert")

    def process_queue(self):
        try:
            while True:
                msg = self.log_queue.get_nowait()
                self.log_text.insert(tk.END, msg)
                self.log_text.see(tk.END)
        except queue.Empty:
            pass
        self.root.after(100, self.process_queue)

if __name__ == "__main__":
    root = tk.Tk()
    app = PDFToEPUBConverter(root)
    root.mainloop()