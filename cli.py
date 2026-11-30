"""MedStock - text-based version.

Run with:  python cli.py            (uses data/stock.json)
     or:   python cli.py -f other.json
"""

import argparse
from pathlib import Path

from stock import storage
from stock.inventory import SORT_KEYS, StockError
from stock.models import EXPIRY_WARNING_DAYS, Item, money
from stock.storage import StorageError
from stock.validation import FIELDS, clean_code, item_to_text, parse_date, parse_expiry, parse_int

DEFAULT_FILE = Path(__file__).parent / "data" / "stock.json"
LINE = "-" * 92


class Cancelled(Exception):
    """User left a prompt blank to back out."""


def ask(prompt, parse=None, keep=None):
    """Ask until the answer passes `parse`.

    A blank answer returns `keep` if one was given, otherwise cancels.
    """
    while True:
        text = input(prompt).strip()
        if not text:
            if keep is not None:
                return keep
            raise Cancelled
        if parse is None:
            return text
        try:
            return parse(text)
        except ValueError as e:
            print(f"  ! {e}")


def confirm(prompt):
    return input(f"{prompt} (y/n): ").strip().lower() in ("y", "yes")


def print_items(items, title=None):
    if title:
        print(f"\n{title}")
    if not items:
        print("  (nothing to show)")
        return
    print(LINE)
    print(f"{'Code':<10}{'Name':<28}{'Category':<14}{'Qty':>6}{'Price':>10}"
          f"{'Expiry':>12}  {'Status':<10}")
    print(LINE)
    for item in items:
        name = item.name if len(item.name) <= 27 else item.name[:24] + "..."
        print(f"{item.code:<10}{name:<28}{item.category[:13]:<14}{item.quantity:>6}"
              f"{money(item.price):>10}{item.expiry.isoformat():>12}  {item.status():<10}")
    print(LINE)
    print(f"{len(items)} item(s)")


def pick_item(inventory):
    """Ask for a code until it matches an item in stock."""
    while True:
        code = ask("Item code (blank to cancel): ", clean_code)
        if code in inventory:
            return inventory.get(code)
        print(f"  ! No item with code {code}.")


class TextApp:
    def __init__(self, path):
        self.path = Path(path)
        self.inventory = storage.load(self.path)
        self.menu = [
            ("View all items", self.view_all),
            ("Search", self.search),
            ("Sort items", self.sort),
            ("Add item", self.add),
            ("Edit item", self.edit),
            ("Delete item", self.delete),
            ("Record a sale", self.sell),
            ("Restock item", self.restock),
            ("Reports", self.reports),
            ("Undo last change", self.undo),
            ("Save", self.save),
        ]

    def run(self):
        print(f"\nMedStock  |  {len(self.inventory)} items loaded from {self.path.name}")
        while True:
            print("\nMain menu")
            for number, (label, _) in enumerate(self.menu, start=1):
                print(f"  {number:>2}. {label}")
            print("   0. Exit")

            choice = input("Choose an option: ").strip()
            if choice == "0":
                if self.exit_ok():
                    print("Goodbye.")
                    return
                continue
            if not choice.isdigit() or not 1 <= int(choice) <= len(self.menu):
                print(f"  ! Please enter a number from 0 to {len(self.menu)}.")
                continue

            _, action = self.menu[int(choice) - 1]
            try:
                action()
            except Cancelled:
                print("  Cancelled.")
            except (StockError, StorageError) as e:
                print(f"  ! {e}")

    def exit_ok(self):
        if not self.inventory.unsaved:
            return True
        answer = input("You have unsaved changes. Save before exiting? (y/n/c to cancel): ")
        answer = answer.strip().lower()
        if answer in ("y", "yes"):
            self.save()
            return True
        return answer in ("n", "no")

    # ---- menu actions ----

    def view_all(self):
        print_items(self.inventory.sorted_by("code"), "All items")
        print(f"Total stock value: {money(self.inventory.total_value())}")

    def search(self):
        text = ask("Search for (code, name or category): ")
        print_items(self.inventory.sorted_by("name", items=self.inventory.search(text)),
                    f"Results for '{text}'")

    def sort(self):
        fields = list(SORT_KEYS)
        print("Sort by: " + ", ".join(f"{n}. {f}" for n, f in enumerate(fields, start=1)))
        number = ask("Field number: ", lambda t: parse_int(t, "Field number", 1, len(fields)))
        descending = confirm("Highest/latest first?")
        field = fields[number - 1]
        order = "descending" if descending else "ascending"
        print_items(self.inventory.sorted_by(field, descending), f"Sorted by {field} ({order})")

    def add(self):
        print("\nNew item (leave any field blank to cancel)")
        while True:
            code = ask("  Code: ", clean_code)
            if code not in self.inventory:
                break
            print(f"  ! Code {code} is already used by {self.inventory.get(code).name}.")

        values = {"code": code}
        for field, label, parse in FIELDS[1:]:
            values[field] = ask(f"  {label}: ", parse)
        item = Item(**values)
        self.inventory.add(item)
        print(f"  Added {item.name}.")

    def edit(self):
        item = pick_item(self.inventory)
        print(f"\nEditing {item.code} - press Enter to keep the current value")
        shown = item_to_text(item)
        values = {"code": item.code}
        for field, label, parse in FIELDS[1:]:
            if field == "expiry":
                parse = parse_date  # allow correcting a past date on an existing item
            values[field] = ask(f"  {label} [{shown[field]}]: ", parse, keep=getattr(item, field))
        self.inventory.update(Item(**values))
        print("  Item updated.")

    def delete(self):
        item = pick_item(self.inventory)
        if confirm(f"Delete {item.code} {item.name}?"):
            self.inventory.remove(item.code)
            print("  Deleted.")

    def sell(self):
        item = pick_item(self.inventory)
        print(f"  {item.name}: {item.quantity} in stock at {money(item.price)}")
        quantity = ask("  Quantity sold: ", lambda t: parse_int(t, "Quantity", 1))
        sale = self.inventory.sell(item.code, quantity)
        print(f"  Sale recorded: {sale.quantity} x {sale.name} = {money(sale.total)}")
        if self.inventory.get(item.code).is_low():
            print("  Note: this item is now at or below its reorder level.")

    def restock(self):
        item = pick_item(self.inventory)
        quantity = ask("  Quantity received: ", lambda t: parse_int(t, "Quantity", 1))
        expiry = ask(f"  New expiry date [{item.expiry}]: ", parse_expiry, keep=item.expiry)
        self.inventory.restock(item.code, quantity, expiry)
        print(f"  {item.name} now has {item.quantity + quantity} in stock.")

    def undo(self):
        print(f"  {self.inventory.undo()}.")

    def save(self):
        storage.save(self.inventory, self.path)
        print(f"  Saved to {self.path}.")

    # ---- reports ----

    def reports(self):
        options = [
            ("Low stock", self.report_low),
            ("Expiring soon", self.report_expiring),
            ("Stock value by category", self.report_categories),
            ("Sales summary", self.report_sales),
            ("Export all items to CSV", self.export),
        ]
        print("\nReports")
        for number, (label, _) in enumerate(options, start=1):
            print(f"  {number}. {label}")
        number = ask("Choose a report (blank to go back): ",
                     lambda t: parse_int(t, "Report number", 1, len(options)))
        options[number - 1][1]()

    def report_low(self):
        items = self.inventory.low_stock()
        print_items(items, "Items at or below reorder level")
        for item in items:
            print(f"  {item.code}: order at least {item.reorder_level - item.quantity + 1}")

    def report_expiring(self):
        days = ask(f"Within how many days? [{EXPIRY_WARNING_DAYS}]: ",
                   lambda t: parse_int(t, "Days", 0, 3650), keep=EXPIRY_WARNING_DAYS)
        print_items(self.inventory.expiring_within(days),
                    f"Expired or expiring within {days} days")

    def report_categories(self):
        summary = self.inventory.category_summary()
        print(f"\n{'Category':<20}{'Lines':>8}{'Units':>10}{'Value':>14}")
        print("-" * 52)
        for category, (lines, units, value) in summary.items():
            print(f"{category:<20}{lines:>8}{units:>10}{money(value):>14}")
        print("-" * 52)
        print(f"{'Total':<38}{money(self.inventory.total_value()):>14}")

    def report_sales(self):
        sales = self.inventory.sales
        if not sales:
            print("  No sales recorded yet.")
            return
        print(f"\n{len(sales)} sales, total revenue {money(self.inventory.total_revenue())}")
        print("\nBest sellers:")
        for rank, (name, units, revenue) in enumerate(self.inventory.best_sellers(), start=1):
            print(f"  {rank}. {name:<30}{units:>6} sold{money(revenue):>12}")

    def export(self):
        path = ask("File name [stock_report.csv]: ", keep="stock_report.csv")
        if not path.lower().endswith(".csv"):
            path += ".csv"
        storage.export_csv(self.inventory.sorted_by("code"), path)
        print(f"  Exported to {path}.")


def main():
    parser = argparse.ArgumentParser(description="MedStock pharmacy stock manager (text version)")
    parser.add_argument("-f", "--file", default=DEFAULT_FILE, help="JSON data file to use")
    args = parser.parse_args()

    try:
        app = TextApp(args.file)
    except StorageError as e:
        print(f"Error: {e}")
        return

    try:
        app.run()
    except (KeyboardInterrupt, EOFError):
        # Ctrl+C or end of input - don't lose work silently
        print()
        if app.inventory.unsaved:
            storage.save(app.inventory, app.path.with_name(app.path.stem + "_autosave.json"))
            print("Unsaved changes were written to an autosave file.")


if __name__ == "__main__":
    main()
