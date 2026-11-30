"""MedStock - GUI version (Tkinter).

Run with:  python gui.py            (uses data/stock.json)
     or:   python gui.py -f other.json
"""

import argparse
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from stock import storage
from stock.inventory import SORT_KEYS, StockError
from stock.models import EXPIRY_WARNING_DAYS, money
from stock.storage import StorageError
from stock.validation import FIELDS, FormError, build_item, item_to_text, parse_expiry, parse_int

DEFAULT_FILE = Path(__file__).parent / "data" / "stock.json"
ALL_CATEGORIES = "All categories"

# (column id, heading, width, alignment) for the main table
COLUMNS = [
    ("code", "Code", 90, "w"),
    ("name", "Name", 230, "w"),
    ("category", "Category", 120, "w"),
    ("quantity", "Qty", 60, "e"),
    ("price", "Price", 80, "e"),
    ("expiry", "Expiry", 100, "center"),
    ("value", "Value", 100, "e"),
    ("status", "Status", 90, "w"),
]

ROW_COLOURS = {
    "EXPIRED": "#f6c6cb",
    "Expiring": "#fff1b8",
    "Low stock": "#ffd9b3",
}


def make_table(parent, columns, height=12):
    """Create a Treeview with a scrollbar. columns is a list of (id, heading, width, anchor)."""
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings",
                        height=height, selectmode="browse")
    for col, heading, width, anchor in columns:
        tree.heading(col, text=heading)
        tree.column(col, width=width, anchor=anchor, stretch=(col == "name"))
    scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    return frame, tree


def item_row(item):
    return (item.code, item.name, item.category, item.quantity, money(item.price),
            item.expiry.isoformat(), money(item.value), item.status())


class FormDialog(tk.Toplevel):
    """Small modal form used for add, edit, sale and restock.

    fields is a list of (key, label, starting text). on_submit gets a dict of
    the raw text; it can raise FormError to flag single fields, or
    StockError/ValueError for a general message. The dialog only closes
    once on_submit succeeds.
    """

    def __init__(self, parent, title, fields, on_submit, locked=(), choices=None, note=None):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)
        self.on_submit = on_submit
        self.entries = {}
        self.errors = {}

        body = ttk.Frame(self, padding=14)
        body.pack(fill="both", expand=True)

        row = 0
        if note:
            ttk.Label(body, text=note, foreground="#444").grid(row=row, column=0, columnspan=2,
                                                               sticky="w", pady=(0, 8))
            row += 1

        for key, label, start in fields:
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10))
            if choices and key in choices:
                entry = ttk.Combobox(body, values=choices[key], width=33)
            else:
                entry = ttk.Entry(body, width=36)
            entry.insert(0, start)
            if key in locked:
                entry.state(["disabled"])
            entry.grid(row=row, column=1, sticky="we")

            error = ttk.Label(body, text="", foreground="#b00020")
            error.grid(row=row + 1, column=1, sticky="w")
            self.entries[key] = entry
            self.errors[key] = error
            row += 2

        self.general_error = ttk.Label(body, text="", foreground="#b00020", wraplength=330)
        self.general_error.grid(row=row, column=0, columnspan=2, sticky="w")

        buttons = ttk.Frame(body)
        buttons.grid(row=row + 1, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="OK", command=self.submit).pack(side="right", padx=6)

        self.bind("<Return>", lambda e: self.submit())
        self.bind("<Escape>", lambda e: self.destroy())

        first = next((e for k, e in self.entries.items() if k not in locked), None)
        if first:
            first.focus_set()
        self.grab_set()
        parent.wait_window(self)

    def submit(self):
        for label in self.errors.values():
            label.config(text="")
        self.general_error.config(text="")

        values = {key: entry.get() for key, entry in self.entries.items()}
        try:
            self.on_submit(values)
        except FormError as e:
            for key, message in e.errors.items():
                self.errors[key].config(text=message)
            self.entries[next(iter(e.errors))].focus_set()
        except (StockError, ValueError) as e:
            self.general_error.config(text=str(e))
        else:
            self.destroy()


class MedStockApp:
    def __init__(self, root, path):
        self.root = root
        self.path = Path(path)
        self.inventory = storage.load(self.path)
        self.sort_field = "code"
        self.sort_desc = False

        root.title(f"MedStock - {self.path.name}")
        root.geometry("1000x560")
        root.minsize(820, 420)
        root.protocol("WM_DELETE_WINDOW", self.quit)

        self.build_menu()
        self.build_toolbar()
        self.build_table()
        self.build_buttons()
        self.build_status_bar()
        self.bind_keys()
        self.refresh()
        self.set_message(f"Loaded {len(self.inventory)} items from {self.path.name}")

    # ---- layout ----

    def build_menu(self):
        bar = tk.Menu(self.root)

        file_menu = tk.Menu(bar, tearoff=False)
        file_menu.add_command(label="Save", accelerator="Ctrl+S", command=self.save)
        file_menu.add_command(label="Export to CSV...", command=self.export)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.quit)
        bar.add_cascade(label="File", menu=file_menu)

        edit_menu = tk.Menu(bar, tearoff=False)
        edit_menu.add_command(label="Add item", accelerator="Ctrl+N", command=self.add)
        edit_menu.add_command(label="Edit item", command=self.edit)
        edit_menu.add_command(label="Delete item", accelerator="Del", command=self.delete)
        edit_menu.add_separator()
        edit_menu.add_command(label="Undo", accelerator="Ctrl+Z", command=self.undo)
        bar.add_cascade(label="Edit", menu=edit_menu)

        report_menu = tk.Menu(bar, tearoff=False)
        for index, name in enumerate(ReportWindow.TABS):
            report_menu.add_command(label=name, command=lambda i=index: self.show_reports(i))
        bar.add_cascade(label="Reports", menu=report_menu)

        self.root.config(menu=bar)

    def build_toolbar(self):
        bar = ttk.Frame(self.root, padding=(10, 10, 10, 4))
        bar.pack(fill="x")

        ttk.Label(bar, text="Search:").pack(side="left")
        self.search_text = tk.StringVar()
        self.search_text.trace_add("write", lambda *_: self.refresh())
        search = ttk.Entry(bar, textvariable=self.search_text, width=30)
        search.pack(side="left", padx=(4, 14))
        self.search_entry = search

        ttk.Label(bar, text="Category:").pack(side="left")
        self.category = tk.StringVar(value=ALL_CATEGORIES)
        self.category_box = ttk.Combobox(bar, textvariable=self.category, state="readonly", width=18)
        self.category_box.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.category_box.pack(side="left", padx=4)

        ttk.Button(bar, text="Clear", command=self.clear_filters).pack(side="left", padx=4)

        legend = ttk.Frame(bar)
        legend.pack(side="right")
        for status, colour in ROW_COLOURS.items():
            tk.Label(legend, text=f" {status} ", bg=colour).pack(side="left", padx=2)

    def build_table(self):
        frame, self.tree = make_table(self.root, COLUMNS, height=16)
        frame.pack(fill="both", expand=True, padx=10)
        for col, heading, _, _ in COLUMNS:
            if col in SORT_KEYS:
                self.tree.heading(col, command=lambda c=col: self.sort_by(c))
        for status, colour in ROW_COLOURS.items():
            self.tree.tag_configure(status, background=colour)
        self.tree.bind("<Double-1>", lambda e: self.edit())

    def build_buttons(self):
        bar = ttk.Frame(self.root, padding=(10, 8))
        bar.pack(fill="x")
        actions = [
            ("Add", self.add), ("Edit", self.edit), ("Delete", self.delete),
            ("Record sale", self.sell), ("Restock", self.restock),
            ("Reports", lambda: self.show_reports(0)),
        ]
        for text, command in actions:
            ttk.Button(bar, text=text, command=command).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Save", command=self.save).pack(side="right")
        self.undo_button = ttk.Button(bar, text="Undo", command=self.undo)
        self.undo_button.pack(side="right", padx=6)

    def build_status_bar(self):
        bar = ttk.Frame(self.root, relief="sunken", padding=(8, 3))
        bar.pack(fill="x", side="bottom")
        self.message = ttk.Label(bar, text="")
        self.message.pack(side="left")
        self.totals = ttk.Label(bar, text="")
        self.totals.pack(side="right")

    def bind_keys(self):
        self.root.bind("<Control-s>", lambda e: self.save())
        self.root.bind("<Control-z>", lambda e: self.undo())
        self.root.bind("<Control-n>", lambda e: self.add())
        self.root.bind("<Control-f>", lambda e: self.search_entry.focus_set())
        self.tree.bind("<Delete>", lambda e: self.delete())

    # ---- display ----

    def refresh(self):
        selected = self.selected_code()
        category = self.category.get()
        items = self.inventory.search(self.search_text.get(),
                                      None if category == ALL_CATEGORIES else category)
        items = self.inventory.sorted_by(self.sort_field, self.sort_desc, items)

        self.tree.delete(*self.tree.get_children())
        for item in items:
            status = item.status()
            self.tree.insert("", "end", iid=item.code, values=item_row(item),
                             tags=(status,) if status in ROW_COLOURS else ())
        if selected and self.tree.exists(selected):
            self.tree.selection_set(selected)
            self.tree.see(selected)

        self.category_box["values"] = [ALL_CATEGORIES] + self.inventory.categories()
        if category != ALL_CATEGORIES and category not in self.inventory.categories():
            self.category.set(ALL_CATEGORIES)

        self.update_headings()
        self.update_totals(len(items))
        self.undo_button.state(["!disabled"] if self.inventory.can_undo() else ["disabled"])
        title = f"MedStock - {self.path.name}"
        self.root.title(title + (" *" if self.inventory.unsaved else ""))

    def update_headings(self):
        for col, heading, _, _ in COLUMNS:
            if col == self.sort_field:
                heading += " ▼" if self.sort_desc else " ▲"
            self.tree.heading(col, text=heading)

    def update_totals(self, shown):
        low = len(self.inventory.low_stock())
        expiring = len(self.inventory.expiring_within(EXPIRY_WARNING_DAYS))
        self.totals.config(
            text=f"Showing {shown} of {len(self.inventory)}  |  Low: {low}  |  "
                 f"Expired/expiring: {expiring}  |  Value: {money(self.inventory.total_value())}")

    def set_message(self, text):
        self.message.config(text=text)

    def selected_code(self):
        selection = self.tree.selection()
        return selection[0] if selection else None

    def selected_item(self):
        code = self.selected_code()
        if code is None:
            messagebox.showinfo("No item selected", "Select an item in the table first.",
                                parent=self.root)
            return None
        return self.inventory.get(code)

    def sort_by(self, field):
        # clicking the same heading again flips the order
        if field == self.sort_field:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_field, self.sort_desc = field, False
        self.refresh()

    def clear_filters(self):
        self.search_text.set("")
        self.category.set(ALL_CATEGORIES)
        self.refresh()

    def after_change(self, message, code=None):
        self.refresh()
        if code and self.tree.exists(code):
            self.tree.selection_set(code)
            self.tree.see(code)
        self.set_message(message)

    # ---- actions ----

    def add(self):
        def submit(values):
            item = build_item(values)
            try:
                self.inventory.add(item)
            except StockError as e:
                raise FormError({"code": str(e)})
            self.after_change(f"Added {item.name}", item.code)

        fields = [(key, label, "") for key, label, _ in FIELDS]
        FormDialog(self.root, "Add item", fields, submit,
                   choices={"category": self.inventory.categories()},
                   note="Expiry date format: YYYY-MM-DD")

    def edit(self):
        item = self.selected_item()
        if item is None:
            return

        def submit(values):
            values["code"] = item.code
            updated = build_item(values, is_new=False)
            self.inventory.update(updated)
            self.after_change(f"Updated {updated.name}", updated.code)

        text = item_to_text(item)
        fields = [(key, label, text[key]) for key, label, _ in FIELDS]
        FormDialog(self.root, f"Edit {item.code}", fields, submit, locked=("code",),
                   choices={"category": self.inventory.categories()})

    def delete(self):
        item = self.selected_item()
        if item and messagebox.askyesno("Delete item", f"Delete {item.code} {item.name}?",
                                        parent=self.root):
            self.inventory.remove(item.code)
            self.after_change(f"Deleted {item.name} (Ctrl+Z to undo)")

    def sell(self):
        item = self.selected_item()
        if item is None:
            return

        def submit(values):
            try:
                quantity = parse_int(values["quantity"], "Quantity", low=1)
            except ValueError as e:
                raise FormError({"quantity": str(e)})
            sale = self.inventory.sell(item.code, quantity)
            message = f"Sold {sale.quantity} x {sale.name} for {money(sale.total)}"
            if self.inventory.get(item.code).is_low():
                message += "  -  now at or below reorder level"
            self.after_change(message, item.code)

        FormDialog(self.root, "Record sale", [("quantity", "Quantity sold", "1")], submit,
                   note=f"{item.name}\n{item.quantity} in stock at {money(item.price)} each")

    def restock(self):
        item = self.selected_item()
        if item is None:
            return

        def submit(values):
            errors = {}
            try:
                quantity = parse_int(values["quantity"], "Quantity", low=1)
            except ValueError as e:
                errors["quantity"] = str(e)
            try:
                expiry = parse_expiry(values["expiry"])
            except ValueError as e:
                errors["expiry"] = str(e)
            if errors:
                raise FormError(errors)
            self.inventory.restock(item.code, quantity, expiry)
            self.after_change(f"Restocked {item.name} (+{quantity})", item.code)

        fields = [("quantity", "Quantity received", ""), ("expiry", "Expiry date", "")]
        FormDialog(self.root, "Restock", fields, submit,
                   note=f"{item.name}\nCurrent stock {item.quantity}, expires {item.expiry}")

    def undo(self):
        try:
            message = self.inventory.undo()
        except StockError as e:
            self.set_message(str(e))
            return
        self.after_change(message)

    def save(self):
        try:
            storage.save(self.inventory, self.path)
        except StorageError as e:
            messagebox.showerror("Save failed", str(e), parent=self.root)
            return False
        self.refresh()
        self.set_message(f"Saved to {self.path.name}")
        return True

    def export(self):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".csv",
                                            initialfile="stock_report.csv",
                                            filetypes=[("CSV files", "*.csv")])
        if not path:
            return
        try:
            storage.export_csv(self.inventory.sorted_by("code"), path)
        except StorageError as e:
            messagebox.showerror("Export failed", str(e), parent=self.root)
            return
        self.set_message(f"Exported {len(self.inventory)} items to {Path(path).name}")

    def show_reports(self, tab=0):
        ReportWindow(self.root, self.inventory, tab)

    def quit(self):
        if self.inventory.unsaved:
            answer = messagebox.askyesnocancel("Unsaved changes", "Save changes before closing?",
                                               parent=self.root)
            if answer is None:
                return
            if answer and not self.save():
                return
        self.root.destroy()


class ReportWindow(tk.Toplevel):
    """Read-only window with one tab per report."""

    TABS = ["Low stock", "Expiring soon", "Value by category", "Sales summary"]

    def __init__(self, parent, inventory, tab=0):
        super().__init__(parent)
        self.title("MedStock reports")
        self.geometry("720x420")
        self.inventory = inventory

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=10, pady=10)
        builders = [self.low_stock_tab, self.expiring_tab, self.category_tab, self.sales_tab]
        for name, build in zip(self.TABS, builders):
            page = ttk.Frame(notebook, padding=8)
            build(page)
            notebook.add(page, text=name)
        notebook.select(tab)
        ttk.Button(self, text="Close", command=self.destroy).pack(anchor="e", padx=10, pady=(0, 10))

    def low_stock_tab(self, page):
        columns = [("code", "Code", 90, "w"), ("name", "Name", 250, "w"),
                   ("qty", "In stock", 80, "e"), ("level", "Reorder level", 100, "e"),
                   ("order", "Order at least", 110, "e")]
        frame, tree = make_table(page, columns)
        frame.pack(fill="both", expand=True)
        for item in self.inventory.low_stock():
            tree.insert("", "end", values=(item.code, item.name, item.quantity,
                                           item.reorder_level,
                                           item.reorder_level - item.quantity + 1))

    def expiring_tab(self, page):
        top = ttk.Frame(page)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text="Expired or expiring within").pack(side="left")
        days = tk.StringVar(value=str(EXPIRY_WARNING_DAYS))
        ttk.Spinbox(top, from_=0, to=3650, textvariable=days, width=6).pack(side="left", padx=4)
        ttk.Label(top, text="days").pack(side="left")
        error = ttk.Label(top, text="", foreground="#b00020")

        columns = [("code", "Code", 90, "w"), ("name", "Name", 250, "w"),
                   ("expiry", "Expiry", 100, "center"), ("days", "Days left", 80, "e"),
                   ("qty", "Qty", 60, "e")]
        frame, tree = make_table(page, columns)
        frame.pack(fill="both", expand=True)

        def show():
            error.config(text="")
            try:
                limit = parse_int(days.get(), "Days", 0, 3650)
            except ValueError as e:
                error.config(text=str(e))
                return
            tree.delete(*tree.get_children())
            for item in self.inventory.expiring_within(limit):
                left = item.days_left()
                tree.insert("", "end", tags=("bad",) if left < 0 else (),
                            values=(item.code, item.name, item.expiry,
                                    "expired" if left < 0 else left, item.quantity))

        tree.tag_configure("bad", background=ROW_COLOURS["EXPIRED"])
        ttk.Button(top, text="Show", command=show).pack(side="left", padx=8)
        error.pack(side="left")
        show()

    def category_tab(self, page):
        columns = [("cat", "Category", 200, "w"), ("lines", "Lines", 80, "e"),
                   ("units", "Units", 100, "e"), ("value", "Value", 140, "e")]
        frame, tree = make_table(page, columns)
        frame.pack(fill="both", expand=True)
        for category, (lines, units, value) in self.inventory.category_summary().items():
            tree.insert("", "end", values=(category, lines, units, money(value)))
        ttk.Label(page, text=f"Total stock value: {money(self.inventory.total_value())}",
                  font=("TkDefaultFont", 10, "bold")).pack(anchor="e", pady=(6, 0))

    def sales_tab(self, page):
        sales = self.inventory.sales
        ttk.Label(page, text=f"{len(sales)} sales recorded, total revenue "
                             f"{money(self.inventory.total_revenue())}",
                  font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=(0, 6))
        ttk.Label(page, text="Best sellers").pack(anchor="w")
        columns = [("rank", "#", 40, "center"), ("name", "Name", 280, "w"),
                   ("units", "Units sold", 100, "e"), ("revenue", "Revenue", 120, "e")]
        frame, tree = make_table(page, columns, height=8)
        frame.pack(fill="both", expand=True)
        for rank, (name, units, revenue) in enumerate(self.inventory.best_sellers(10), start=1):
            tree.insert("", "end", values=(rank, name, units, money(revenue)))


def main():
    parser = argparse.ArgumentParser(description="MedStock pharmacy stock manager (GUI version)")
    parser.add_argument("-f", "--file", default=DEFAULT_FILE, help="JSON data file to use")
    args = parser.parse_args()

    root = tk.Tk()
    ttk.Style(root).theme_use("clam")
    try:
        MedStockApp(root, args.file)
    except StorageError as e:
        # don't open with an empty list, or saving would wipe the real file
        root.withdraw()
        messagebox.showerror("Could not load data", str(e))
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
