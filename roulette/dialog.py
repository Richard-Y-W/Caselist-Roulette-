def pick_folder():
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    path = filedialog.askdirectory(title="Choose your team's Drive-synced evidence folder", parent=root)
    root.destroy()
    print(path, flush=True)


if __name__ == "__main__":
    pick_folder()
