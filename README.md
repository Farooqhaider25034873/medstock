# MedStock

MedStock is a stock manager for a small pharmacy, written in Python. It keeps track of
what is on the shelves, how much of it there is, when it expires and what has been sold.

The application comes in two versions with the same features:

- **Text version** (`cli.py`), a menu-driven program that runs in the terminal
- **GUI version** (`gui.py`), a desktop window built with Tkinter

Both versions are front ends over the same core package (`stock/`), so all the rules for
validation, sales, sorting and reports live in one place.

![Main window](docs/screenshots/main.png)

## Features

- View all stock in a table with a status for each item (OK, Low stock, Expiring, EXPIRED)
- Search by code, name or category (partial and case-insensitive), with a category filter in the GUI
- Sort by code, name, category, quantity, price, expiry date or stock value, ascending or descending
- Add, edit and delete items, with every field validated
- Record sales (blocks overselling and selling expired stock) and restock items
- Undo the last change, up to 50 steps
- Reports: low stock with suggested order amounts, items expired or expiring within N days,
  stock value by category, and a sales summary with best sellers
- Save and load data as JSON, and export the stock list to CSV
- Warns about unsaved changes on exit

## Requirements

- Python 3.9 or newer
- Tkinter for the GUI version. It ships with the standard Python installers for Windows and
  macOS. On some Linux distributions it is a separate package, e.g. `sudo apt install python3-tk`.

No other packages are needed. You can check that Tkinter works with:

```
python -m tkinter
```

## Installing and running

```
git clone https://github.com/Farooqhaider25034873/medstock.git
cd medstock
```

Text version:

```
python cli.py
```

GUI version:

```
python gui.py
```

Both load `data/stock.json` by default. To use a different data file:

```
python cli.py -f path/to/file.json
python gui.py -f path/to/file.json
```

If the file does not exist yet, the app starts with an empty stock list and creates the
file the first time you save.

On macOS or Linux you may need to use `python3` instead of `python`.

## Using the app

**Text version.** Choose options by number from the main menu. Leaving a prompt blank
cancels the current action. When editing, pressing Enter keeps the current value.

**GUI version.** Select a row, then use the buttons along the bottom. You can also
double-click a row to edit it. Click a column heading to sort by it, and click it again to
reverse the order. Keyboard shortcuts:

| Shortcut | Action |
|---|---|
| Ctrl+N | Add item |
| Ctrl+F | Jump to search box |
| Ctrl+Z | Undo |
| Ctrl+S | Save |
| Delete | Delete selected item |

Item codes use the format `ABC-123`, i.e. 2 to 4 letters, a dash, then 3 to 5 digits.
Dates use `YYYY-MM-DD`.

## Running the tests

```
python -m unittest discover -s tests -t .
```

There are 58 unit tests covering validation, the merge sort, inventory rules, undo,
reports and file handling.

## Project structure

```
medstock/
├── cli.py              text version
├── gui.py              GUI version (Tkinter)
├── stock/              shared core logic
│   ├── models.py       Item and Sale data classes
│   ├── validation.py   input checks used by both versions
│   ├── sorting.py      merge sort
│   ├── inventory.py    Inventory class: changes, undo, search, reports
│   └── storage.py      JSON save/load and CSV export
├── data/stock.json     sample data
├── tests/              unit tests
└── docs/screenshots/
```

## Data

The sample data in `data/stock.json` is made up for testing. It contains no real customer
or personal information.

## Use of generative AI
Generative AI (claude) was used during this project to help
choose the topic. While I was facing issues in files cli.py and gui.py and I took its help honestly. I reviewed, ran and tested the code myself, committed it to
this repository, and recorded the demo.
