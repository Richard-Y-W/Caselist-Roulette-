"""Small native lifecycle window for the Finder-launched browser app."""
import threading
import tkinter as tk
from tkinter import messagebox
import webbrowser


def run_controller(server, sock, url):
    root = tk.Tk()
    root.title("Caselist Roulette")
    root.geometry("380x205")
    root.resizable(False, False)
    root.configure(background="#f7f6f0")
    frame = tk.Frame(root, background="#f7f6f0", padx=26, pady=23)
    frame.pack(fill="both", expand=True)
    tk.Label(frame, text="Caselist Roulette", font=("Helvetica", 20, "bold"),
             background="#f7f6f0", foreground="#1b302c").pack(anchor="w")
    status = tk.Label(frame, text="Starting your research desk…", background="#f7f6f0",
                      foreground="#58665c", pady=12)
    status.pack(anchor="w")
    buttons = tk.Frame(frame, background="#f7f6f0")
    buttons.pack(anchor="w", pady=5)
    open_button = tk.Button(buttons, text="Open research desk", state="disabled", command=lambda: webbrowser.open(url))
    open_button.pack(side="left", padx=(0, 10))

    def quit_app():
        server.should_exit = True
        root.destroy()

    tk.Button(buttons, text="Quit", command=quit_app).pack(side="left")
    root.protocol("WM_DELETE_WINDOW", quit_app)
    root.createcommand("tk::mac::Quit", quit_app)
    worker = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    worker.start()

    def check_startup():
        if server.started:
            status.configure(text="Your research desk is ready in the browser.")
            open_button.configure(state="normal")
        elif not worker.is_alive():
            messagebox.showerror("Caselist Roulette", "The research desk could not start. Check the app's launcher log for details.", parent=root)
            quit_app()
        else:
            root.after(150, check_startup)

    root.after(150, check_startup)
    try:
        root.mainloop()
    finally:
        server.should_exit = True
        worker.join(timeout=5)
