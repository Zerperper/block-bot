"""Block Bot loader: checks the license key for this PC, then opens the bot."""
from __future__ import annotations

import sys

import customtkinter as ctk

import license_check as LC


def ask_for_key(msg: str) -> bool:
    """Key window. Returns True once a good key is saved."""
    ok = {"v": False}
    ctk.set_appearance_mode("dark")
    w = ctk.CTk()
    import version
    w.title(f"Block Bot v{version.VERSION} - activate")
    w.geometry("520x390")
    w.resizable(False, False)
    mid = LC.machine_id()

    ctk.CTkLabel(w, text=f"Block Bot  v{version.VERSION}", font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(18, 4))
    ctk.CTkLabel(w, text="This PC's ID (send it to get a key):").pack()
    row = ctk.CTkFrame(w, fg_color="transparent")
    row.pack(pady=4)
    ent_id = ctk.CTkEntry(row, width=230, justify="center", font=ctk.CTkFont(family="Consolas", size=15))
    ent_id.insert(0, mid)
    ent_id.configure(state="readonly")
    ent_id.pack(side="left", padx=4)

    def copy_id():
        w.clipboard_clear()
        w.clipboard_append(mid)
        status.configure(text="ID copied", text_color="#8fd18f")
    ctk.CTkButton(row, text="Copy", width=70, command=copy_id).pack(side="left", padx=4)

    ctk.CTkLabel(w, text="License key:").pack(pady=(14, 0))
    ent_key = ctk.CTkEntry(w, width=460, placeholder_text="BB1-...")
    ent_key.pack(pady=4)
    status = ctk.CTkLabel(w, text=msg, text_color="#e0a050", wraplength=480)
    status.pack(pady=6)

    def activate(_=None):
        key = ent_key.get().strip()
        good, why = LC.check(key)
        if not good:
            status.configure(text=why, text_color="#e06060")
            return
        LC.save_key(key)
        ok["v"] = True
        w.destroy()
    ctk.CTkButton(w, text="Activate", width=160, command=activate).pack(pady=6)

    def setup():
        import setup_pc
        setup_pc.open_window(w)
    ctk.CTkButton(w, text="⬇  Set up this PC (download everything)", width=300, fg_color="#1f6fbf",
                  command=setup).pack(pady=(10, 6))
    ent_key.bind("<Return>", activate)
    w.mainloop()
    return ok["v"]


def main() -> None:
    import updater
    updater.cleanup_old()                       # leftovers from the last in-place update
    if "--update-now" in sys.argv:              # testing / scripted update
        updater.update(lambda m: None)
    good, why = LC.check(LC.saved_key()) if LC.saved_key() else (False, "Enter your key to start.")
    if not good and not ask_for_key(why):
        sys.exit(0)
    import app
    app.App().mainloop()


if __name__ == "__main__":
    main()
