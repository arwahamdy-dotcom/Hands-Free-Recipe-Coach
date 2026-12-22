"""
Hands-Free Recipe Coach - Login page (GUI)

Needs bluetooth_login.py in the SAME folder (it provides scan_classic / load_users / save_users).
Run:  py -3.11 login_app.py

- Login page shows ONLY accounts that were saved before (not every Bluetooth device).
- "Create new account" scans your paired devices ONCE so you can link your phone,
  then saves: name, email, gender + the phone's Bluetooth address.
"""
from __future__ import annotations

import re
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

import bluetooth_login as bl

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
GENDERS = ["Female", "Male", "Other / prefer not to say"]
FONT = "Segoe UI"


def clean(text: str) -> str:
    """Remove invisible direction marks Windows sometimes puts in device names."""
    return (text or "").strip("\u200e\u200f \t")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Hands-Free Recipe Coach")
        self.geometry("460x560")
        self.resizable(False, False)
        self.box = ttk.Frame(self, padding=22)
        self.box.pack(fill="both", expand=True)
        self.show_login()

    # ---------- helpers ----------
    def clear(self):
        for w in self.box.winfo_children():
            w.destroy()

    def title_label(self, text, sub=None):
        ttk.Label(self.box, text=text, font=(FONT, 17, "bold")).pack(anchor="w")
        if sub:
            ttk.Label(self.box, text=sub, foreground="#666").pack(anchor="w", pady=(2, 14))

    @staticmethod
    def display_name(user: dict) -> str:
        return user.get("name") or user.get("user_id") or "Unknown"

    # ---------- page 1: login (saved accounts only) ----------
    def show_login(self):
        self.clear()
        self.title_label("Welcome back", "Choose your saved account to log in")

        self.users = bl.load_users()
        self.addresses = sorted(self.users, key=lambda a: self.display_name(self.users[a]).lower())

        if not self.addresses:
            ttk.Label(self.box, text="No saved accounts yet.\nCreate one to get started.",
                      justify="center", foreground="#666").pack(pady=60)
        else:
            self.lb = tk.Listbox(self.box, height=10, font=(FONT, 12), activestyle="none",
                                 exportselection=False)
            for a in self.addresses:
                u = self.users[a]
                device = u.get("device_name") or ""
                self.lb.insert("end", f"  {self.display_name(u)}" + (f"   ({device})" if device else ""))
            self.lb.pack(fill="x")
            self.lb.bind("<Double-Button-1>", lambda e: self.do_login())
            ttk.Button(self.box, text="Log in", command=self.do_login).pack(fill="x", pady=(12, 4), ipady=4)
            ttk.Button(self.box, text="Remove selected account", command=self.do_remove).pack(fill="x")

        ttk.Separator(self.box).pack(fill="x", pady=16)
        ttk.Button(self.box, text="Create new account", command=self.show_register).pack(fill="x", ipady=4)

    def selected_address(self):
        sel = self.lb.curselection() if hasattr(self, "lb") and self.lb.winfo_exists() else ()
        if not sel:
            messagebox.showinfo("Select an account", "Please click your account in the list first.")
            return None
        return self.addresses[sel[0]]

    def do_login(self):
        address = self.selected_address()
        if not address:
            return
        user = self.users[address]
        if not messagebox.askyesno("Confirm", f"Log in as '{self.display_name(user)}'?"):
            return
        user["last_login"] = datetime.now().isoformat(timespec="seconds")
        bl.save_users(self.users)
        self.show_welcome(user)

    def do_remove(self):
        address = self.selected_address()
        if not address:
            return
        name = self.display_name(self.users[address])
        if messagebox.askyesno("Remove account", f"Delete the saved account for '{name}'?"):
            del self.users[address]
            bl.save_users(self.users)
            self.show_login()

    # ---------- page 2: create account ----------
    def show_register(self):
        self.clear()
        self.title_label("Create account", "Link your phone and tell us about you")

        form = ttk.Frame(self.box)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)

        self.v_name, self.v_email, self.v_gender = tk.StringVar(), tk.StringVar(), tk.StringVar()
        ttk.Label(form, text="Name").grid(row=0, column=0, sticky="w", pady=5)
        ttk.Entry(form, textvariable=self.v_name).grid(row=0, column=1, sticky="ew", padx=(12, 0))
        ttk.Label(form, text="Email").grid(row=1, column=0, sticky="w", pady=5)
        ttk.Entry(form, textvariable=self.v_email).grid(row=1, column=1, sticky="ew", padx=(12, 0))
        ttk.Label(form, text="Gender").grid(row=2, column=0, sticky="w", pady=5)
        ttk.Combobox(form, textvariable=self.v_gender, values=GENDERS, state="readonly") \
            .grid(row=2, column=1, sticky="ew", padx=(12, 0))

        head = ttk.Frame(self.box)
        head.pack(fill="x", pady=(16, 4))
        ttk.Label(head, text="Your phone (paired with this laptop)", font=(FONT, 10, "bold")).pack(side="left")
        self.btn_refresh = ttk.Button(head, text="Refresh", command=self.load_devices)
        self.btn_refresh.pack(side="right")

        self.dev_list = tk.Listbox(self.box, height=6, font=(FONT, 11), activestyle="none",
                                   exportselection=False)
        self.dev_list.pack(fill="x")
        self.v_status = tk.StringVar()
        ttk.Label(self.box, textvariable=self.v_status, foreground="#666").pack(anchor="w", pady=(4, 0))

        ttk.Button(self.box, text="Create account", command=self.do_register).pack(fill="x", pady=(14, 4), ipady=4)
        ttk.Button(self.box, text="Back", command=self.show_login).pack(fill="x")

        self.devices = []
        self.load_devices()

    def load_devices(self):
        self.v_status.set("Reading paired devices...")
        self.btn_refresh.state(["disabled"])

        def work():
            try:
                found = bl.scan_classic()
            except Exception:
                found = []
            self.after(0, lambda: self.devices_loaded(found))

        threading.Thread(target=work, daemon=True).start()

    def devices_loaded(self, found):
        if not self.dev_list.winfo_exists():          # user already left this page
            return
        taken = set(bl.load_users())                  # hide phones that already have an account
        self.devices = sorted(
            [d for d in found if d["address"] not in taken],
            key=lambda d: clean(d["name"]).lower(),
        )
        self.dev_list.delete(0, "end")
        for d in self.devices:
            self.dev_list.insert("end", f"  {clean(d['name'])}   [{d['address']}]")
        self.btn_refresh.state(["!disabled"])
        if self.devices:
            self.v_status.set("Click your phone in the list.")
        else:
            self.v_status.set("Nothing to show. Pair your phone in Windows Settings, then click Refresh.")

    def do_register(self):
        name, email, gender = self.v_name.get().strip(), self.v_email.get().strip(), self.v_gender.get()
        sel = self.dev_list.curselection()
        if not name:
            return messagebox.showwarning("Missing name", "Please enter your name.")
        if not EMAIL_RE.match(email):
            return messagebox.showwarning("Invalid email", "Please enter a valid email address.")
        if not gender:
            return messagebox.showwarning("Missing gender", "Please choose an option for gender.")
        if not sel:
            return messagebox.showwarning("Select your phone", "Please click your phone in the list.")

        device = self.devices[sel[0]]
        now = datetime.now().isoformat(timespec="seconds")
        users = bl.load_users()
        users[device["address"]] = {
            "user_id": name,
            "name": name,
            "email": email,
            "gender": gender,
            "device_name": clean(device["name"]),
            "created": now,
            "last_login": now,
        }
        bl.save_users(users)
        messagebox.showinfo("Done", f"Account created for {name}.")
        self.show_welcome(users[device["address"]])

    # ---------- page 3: welcome ----------
    def show_welcome(self, user: dict):
        self.clear()
        self.title_label(f"Hello, {self.display_name(user)}!", "You are logged in.")
        info = ttk.Frame(self.box)
        info.pack(fill="x", pady=10)
        rows = [("Email", user.get("email", "-")), ("Gender", user.get("gender", "-")),
                ("Phone", user.get("device_name", "-")),
                ("Account created", user.get("created", "-")),
                ("Last login", user.get("last_login", "-"))]
        for i, (k, v) in enumerate(rows):
            ttk.Label(info, text=k, foreground="#666").grid(row=i, column=0, sticky="w", pady=3)
            ttk.Label(info, text=v).grid(row=i, column=1, sticky="w", padx=(16, 0))
        ttk.Button(self.box, text="Log out", command=self.show_login).pack(fill="x", pady=24, ipady=4)


if __name__ == "__main__":
    App().mainloop()