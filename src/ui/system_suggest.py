"""Les suggestions sous une case de nom de système.

Existe à part parce que le Scout et le Planner demandent la même chose, et que
8 490 noms ne se tapent pas de mémoire : les deux écrans proposent la même
liste. Miroir de `SystemNameField` (outil web, 2026-12-12).
"""
import tkinter as tk

# Rien n'est proposé avant deux caractères, sinon la liste afficherait des
# centaines de systèmes.
_MIN_CHARS = 2


class SystemSuggestions:
    """La liste déroulante d'une case, posée par-dessus `host`.

    `suggest(texte)` rend les noms à proposer ; `on_pick(nom)` est appelé une
    fois le nom choisi écrit dans la case.
    """

    def __init__(self, entry, var, host, suggest, on_pick=None):
        """Branche la liste sur la case ; elle reste cachée jusqu'à la frappe."""
        import PI
        EVE, _fs = PI.EVE, PI._fs
        self.entry, self.var, self.host = entry, var, host
        self.suggest, self.on_pick = suggest, on_pick
        self._seen = var.get()
        self.frame = tk.Frame(host, bg=EVE["bg_card"], highlightthickness=1,
                              highlightbackground=EVE["accent"])
        self.listbox = tk.Listbox(self.frame, bg=EVE["bg_input"], fg=EVE["fg_bright"],
                                  selectbackground=EVE["accent_dim"], selectforeground="white",
                                  font=("Segoe UI", _fs(10)), relief=tk.FLAT, height=6,
                                  activestyle="none", borderwidth=0)
        self.listbox.pack(fill=tk.BOTH, expand=True)
        entry.bind("<KeyRelease>", self._typed, add="+")
        entry.bind("<Down>", self._enter_list, add="+")
        entry.bind("<Escape>", lambda _e: self.hide(), add="+")
        entry.bind("<FocusOut>", self._left, add="+")
        self.listbox.bind("<FocusOut>", self._left)
        self.listbox.bind("<ButtonRelease-1>", self._pick)
        self.listbox.bind("<Return>", self._pick)
        self.listbox.bind("<Escape>", lambda _e: (self.hide(), entry.focus_set()))

    def hide(self):
        """Cache la liste."""
        self.frame.place_forget()

    def _typed(self, _event=None):
        """Remplit la liste d'après la case.

        Seulement si le texte a changé : relâcher Entrée ou Échap rouvrait la
        liste qu'on venait de fermer.
        """
        text = self.var.get()
        if text == self._seen:
            return
        self._seen = text
        query = text.strip()
        matches = self.suggest(query) if len(query) >= _MIN_CHARS else []
        if not matches:
            self.hide()
            return
        self.listbox.delete(0, tk.END)
        self.listbox.insert(tk.END, *matches)
        self.host.update_idletasks()
        self.frame.place(x=self.entry.winfo_rootx() - self.host.winfo_rootx(),
                         y=(self.entry.winfo_rooty() - self.host.winfo_rooty()
                            + self.entry.winfo_height()),
                         width=max(180, self.entry.winfo_width()))
        self.frame.lift()

    def _enter_list(self, _event=None):
        """Flèche bas : passe dans la liste, pour choisir sans la souris."""
        if self.frame.winfo_manager():
            self.listbox.focus_set()
            self.listbox.selection_clear(0, tk.END)
            self.listbox.selection_set(0)
            self.listbox.activate(0)
        return "break"

    def _left(self, _event=None):
        """Cache la liste quand le focus quitte la case et la liste."""
        def check():
            """Relit le focus une fois qu'il s'est posé quelque part."""
            try:
                if self.host.focus_get() not in (self.entry, self.listbox):
                    self.hide()
            except (KeyError, tk.TclError):
                # Fenêtre fermée entre-temps, ou focus sur la liste d'une ttk.Combobox,
                # que tkinter ne sait pas nommer.
                pass
        self.host.after(50, check)

    def _pick(self, _event=None):
        """Écrit le nom choisi dans la case et ferme la liste."""
        chosen = self.listbox.curselection()
        self.hide()
        self.entry.focus_set()
        if chosen:
            name = self.listbox.get(chosen[0])
            self._seen = name
            self.var.set(name)
            if self.on_pick is not None:
                self.on_pick(name)
