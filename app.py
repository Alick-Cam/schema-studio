"""Local logical data modeler with a one-time PostgreSQL schema import."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import font as tkfont
from tkinter import filedialog, messagebox, scrolledtext, ttk

from layout import auto_layout as arrange_diagram, bridged_segment, segment_crossing
from model import Attribute, Diagram, Entity, Relationship
from postgres_import import import_postgres


MIN_CARD_WIDTH = 180
HEADER_HEIGHT = 38
ROW_HEIGHT = 23
CARD_PADDING = 15


def minimum_card_height(entity: Entity) -> int:
    return HEADER_HEIGHT + max(1, len(entity.attributes)) * ROW_HEIGHT + CARD_PADDING


def card_height(entity: Entity) -> float:
    return max(minimum_card_height(entity), entity.height or 0)


class AttributeDialog(tk.Toplevel):
    def __init__(self, parent: tk.Misc, attribute: Attribute | None = None) -> None:
        super().__init__(parent)
        self.title("Edit attribute" if attribute else "Add attribute")
        self.resizable(False, False)
        self.result: Attribute | None = None
        self.original = attribute
        self.name = tk.StringVar(value=attribute.name if attribute else "")
        self.data_type = tk.StringVar(value=attribute.data_type if attribute else "text")
        self.default = tk.StringVar(value=attribute.default if attribute else "")
        self.nullable = tk.BooleanVar(value=attribute.nullable if attribute else True)
        self.primary = tk.BooleanVar(value=attribute.primary_key if attribute else False)
        form = ttk.Frame(self, padding=16)
        form.grid(sticky="nsew")
        for row, (label, variable) in enumerate((("Name", self.name), ("Type", self.data_type), ("Default", self.default))):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="w", pady=4)
            ttk.Entry(form, textvariable=variable, width=35).grid(row=row, column=1, sticky="ew", padx=(12, 0), pady=4)
        ttk.Checkbutton(form, text="Nullable", variable=self.nullable).grid(row=3, column=1, sticky="w", pady=3)
        ttk.Checkbutton(form, text="Primary key", variable=self.primary).grid(row=4, column=1, sticky="w", pady=3)
        actions = ttk.Frame(form)
        actions.grid(row=5, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(actions, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(actions, text="Save", command=self._save).pack(side="right", padx=(0, 8))
        self.bind("<Return>", lambda _e: self._save())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.transient(parent)
        self.grab_set()
        self.wait_visibility()
        self.focus_set()

    def _save(self) -> None:
        if not self.name.get().strip():
            messagebox.showerror("Attribute name", "Enter an attribute name.", parent=self)
            return
        self.result = Attribute(
            id=self.original.id if self.original else Attribute().id,
            name=self.name.get().strip(), data_type=self.data_type.get().strip() or "text",
            default=self.default.get().strip(), nullable=self.nullable.get(),
            primary_key=self.primary.get(),
        )
        self.destroy()


class ImportDialog(tk.Toplevel):
    def __init__(self, parent: "ModelerApp") -> None:
        super().__init__(parent.root)
        self.parent_app = parent
        self.title("Import PostgreSQL schema")
        self.resizable(False, False)
        self.vars = {
            "host": tk.StringVar(value="localhost"),
            "port": tk.StringVar(value="5432"),
            "dbname": tk.StringVar(),
            "user": tk.StringVar(),
            "password": tk.StringVar(),
            "sslmode": tk.StringVar(value="prefer"),
            "schemas": tk.StringVar(),
        }
        frame = ttk.Frame(self, padding=18)
        frame.grid(sticky="nsew")
        labels = (
            ("Host", "host"), ("Port", "port"), ("Database", "dbname"),
            ("User", "user"), ("Password", "password"),
            ("SSL mode", "sslmode"), ("Schemas (optional, comma separated)", "schemas"),
        )
        for row, (label, key) in enumerate(labels):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=5)
            if key == "sslmode":
                widget = ttk.Combobox(frame, textvariable=self.vars[key], width=32,
                                      values=("prefer", "require", "verify-ca", "verify-full", "disable"),
                                      state="readonly")
            else:
                widget = ttk.Entry(frame, textvariable=self.vars[key], width=35,
                                   show="•" if key == "password" else "")
            widget.grid(row=row, column=1, sticky="ew", padx=(12, 0), pady=5)
        note = "Imports tables, columns, primary keys and foreign keys once.\nThe connection closes after import; edits never change the database."
        ttk.Label(frame, text=note, foreground="#55657a").grid(row=7, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.status = ttk.Label(frame, text="")
        self.status.grid(row=8, column=0, columnspan=2, sticky="w", pady=(8, 0))
        actions = ttk.Frame(frame)
        actions.grid(row=9, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(actions, text="Cancel", command=self.destroy).pack(side="right")
        self.import_button = ttk.Button(actions, text="Import snapshot", command=self._import)
        self.import_button.pack(side="right", padx=(0, 8))
        self.transient(parent.root)
        self.grab_set()
        self.wait_visibility()
        self.focus_set()

    def _import(self) -> None:
        values = {name: var.get().strip() for name, var in self.vars.items()}
        if not values["dbname"] or not values["user"]:
            messagebox.showerror("Missing connection details", "Enter a database and user.", parent=self)
            return
        if not values["port"].isdigit() or not 1 <= int(values["port"]) <= 65535:
            messagebox.showerror("Invalid port", "Enter a port from 1 to 65535.", parent=self)
            return
        schemas = {part.strip() for part in values.pop("schemas").split(",") if part.strip()} or None
        self.import_button.configure(state="disabled")
        self.status.configure(text="Reading PostgreSQL catalog…")
        self.update_idletasks()
        try:
            diagram = import_postgres(**values, schemas=schemas)
        except Exception as exc:
            self.status.configure(text="Import failed")
            self.import_button.configure(state="normal")
            messagebox.showerror("PostgreSQL import failed", str(exc), parent=self)
            return
        self.vars["password"].set("")
        self.parent_app.size_imported_diagram(diagram)
        self.parent_app.replace_diagram(diagram)
        self.destroy()
        messagebox.showinfo("Import complete", f"Imported {len(diagram.entities)} tables and "
                            f"{len(diagram.relationships)} foreign keys. The database connection is closed.",
                            parent=self.parent_app.root)


class ModelerApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Schema Studio")
        self.root.geometry("1380x850")
        self.root.minsize(950, 600)
        self.diagram = Diagram()
        self.file_path: Path | None = None
        self.dirty = False
        self.selected_entity: str | None = None
        self.selected_relationship: str | None = None
        self.zoom = 1.0
        self.drag_entity: str | None = None
        self.drag_origin: tuple[float, float, float, float] | None = None
        self.drag_snapshot: str | None = None
        self.resize_entity: str | None = None
        self.resize_origin: tuple[float, float, float, float] | None = None
        self.resize_snapshot: str | None = None
        self.drag_vertex: tuple[str, int] | None = None
        self.drag_vertex_snapshot: str | None = None
        self.pending_bend: tuple[str, int, int, int] | None = None
        self.pending_bend_snapshot: str | None = None
        self.relation_start: str | None = None
        self.relation_mode = False
        self.preview_line: int | None = None
        self.panning = False
        self.palette_drag = False
        self.undo_stack: list[str] = []
        self.redo_stack: list[str] = []
        self.header_font = tkfont.Font(root=root, family="Segoe UI", size=11, weight="bold")
        self.attribute_font = tkfont.Font(root=root, family="Segoe UI", size=9)
        self.type_font = tkfont.Font(root=root, family="Segoe UI", size=8)
        self.font_cache = {(11, "bold"): self.header_font, (9, "normal"): self.attribute_font,
                           (8, "normal"): self.type_font}
        self._build_ui()
        self._bind_shortcuts()
        self.render()

    def _build_ui(self) -> None:
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
        self._make_menu()
        toolbar = ttk.Frame(self.root, padding=(10, 7))
        toolbar.pack(fill="x")
        for label, command in (("New", self.new_model), ("Open", self.open_model),
                               ("Save", self.save_model), ("Import PostgreSQL", self.import_schema),
                               ("Add entity", self.add_entity), ("Add relationship", self.start_relationship)):
            ttk.Button(toolbar, text=label, command=command).pack(side="left", padx=(0, 6))
        ttk.Button(toolbar, text="−", width=3, command=lambda: self.set_zoom(self.zoom / 1.2)).pack(side="right", padx=2)
        self.zoom_label = ttk.Label(toolbar, text="100%", width=5, anchor="center")
        self.zoom_label.pack(side="right")
        ttk.Button(toolbar, text="+", width=3, command=lambda: self.set_zoom(self.zoom * 1.2)).pack(side="right", padx=2)
        ttk.Button(toolbar, text="Fit", command=self.fit_view).pack(side="right", padx=8)
        ttk.Button(toolbar, text="Auto Layout", command=self.auto_layout).pack(side="right", padx=(0, 4))

        body = ttk.PanedWindow(self.root, orient="horizontal")
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body, width=220, padding=10)
        body.add(left, weight=0)
        ttk.Label(left, text="ELEMENTS", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(3, 12))
        self.palette = ttk.Label(left, text="▦  Entity / table", padding=12, relief="solid", cursor="hand2")
        self.palette.pack(fill="x")
        self.palette.bind("<ButtonPress-1>", self._palette_press)
        self.palette.bind("<ButtonRelease-1>", self._palette_release)
        ttk.Label(left, text="Drag onto the canvas or click to add.", wraplength=185,
                  foreground="#617187").pack(anchor="w", pady=(8, 20))
        ttk.Label(left, text="MODEL", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 8))
        self.tree = ttk.Treeview(left, show="tree", selectmode="browse")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._tree_select)

        canvas_frame = ttk.Frame(body)
        body.add(canvas_frame, weight=1)
        self.canvas = tk.Canvas(canvas_frame, bg="#f5f8fc", highlightthickness=0,
                                xscrollincrement=1, yscrollincrement=1)
        hbar = ttk.Scrollbar(canvas_frame, orient="horizontal", command=self.canvas.xview)
        vbar = ttk.Scrollbar(canvas_frame, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=hbar.set, yscrollcommand=vbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        canvas_frame.rowconfigure(0, weight=1)
        canvas_frame.columnconfigure(0, weight=1)
        self.canvas.bind("<ButtonPress-1>", self._canvas_press)
        self.canvas.bind("<B1-Motion>", self._canvas_motion)
        self.canvas.bind("<ButtonRelease-1>", self._canvas_release)
        self.canvas.bind("<Double-Button-1>", self._canvas_double_click)
        self.canvas.bind("<Motion>", self._canvas_hover)
        self.canvas.bind("<Button-3>", self._context_menu)
        self.canvas.bind("<ButtonPress-2>", self._pan_press)
        self.canvas.bind("<B2-Motion>", self._pan_motion)
        self.canvas.bind("<ButtonRelease-2>", self._pan_release)
        self.canvas.bind("<MouseWheel>", self._wheel_zoom)
        self.canvas.bind("<Button-4>", lambda event: self._wheel_zoom(event, 1))
        self.canvas.bind("<Button-5>", lambda event: self._wheel_zoom(event, -1))

        self.inspector = ttk.Frame(body, width=285, padding=12)
        body.add(self.inspector, weight=0)
        self.inspector_header = ttk.Label(self.inspector, text="PROPERTIES", font=("Segoe UI", 10, "bold"))
        self.inspector_header.pack(anchor="w", pady=(3, 12))
        self.inspector_content = ttk.Frame(self.inspector)
        self.inspector_content.pack(fill="both", expand=True)
        self.status = ttk.Label(self.root, text="Ready", padding=(10, 5), anchor="w")
        self.status.pack(fill="x")

    def _make_menu(self) -> None:
        menu = tk.Menu(self.root)
        file_menu = tk.Menu(menu, tearoff=False)
        for label, command in (("New", self.new_model), ("Open…", self.open_model),
                               ("Save", self.save_model), ("Save as…", self.save_model_as),
                               ("Import PostgreSQL…", self.import_schema)):
            file_menu.add_command(label=label, command=command)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self._exit)
        menu.add_cascade(label="File", menu=file_menu)
        edit_menu = tk.Menu(menu, tearoff=False)
        for label, command in (("Undo", self.undo), ("Redo", self.redo),
                               ("Add entity", self.add_entity), ("Add relationship", self.start_relationship),
                               ("Delete selected", self.delete_selected)):
            edit_menu.add_command(label=label, command=command)
        menu.add_cascade(label="Edit", menu=edit_menu)
        help_menu = tk.Menu(menu, tearoff=False)
        help_menu.add_command(label="License", command=self.show_license)
        menu.add_cascade(label="Help", menu=help_menu)
        self.root.config(menu=menu)

    def show_license(self) -> None:
        window = tk.Toplevel(self.root)
        window.title("MIT License")
        window.geometry("680x440")
        window.transient(self.root)
        text = scrolledtext.ScrolledText(window, wrap="word", padx=12, pady=12)
        text.pack(fill="both", expand=True)
        text.insert("1.0", Path(__file__).resolve().with_name("LICENSE").read_text(encoding="utf-8"))
        text.configure(state="disabled")

    def _bind_shortcuts(self) -> None:
        self.root.bind_all("<Control-s>", lambda _e: self.save_model())
        self.root.bind_all("<Control-o>", lambda _e: self.open_model())
        self.root.bind_all("<Control-n>", lambda _e: self.new_model())
        self.root.bind_all("<Control-z>", lambda _e: self.undo())
        self.root.bind_all("<Control-y>", lambda _e: self.redo())
        self.root.bind_all("<Delete>", lambda _e: self.delete_selected()
                           if self.root.focus_get() == self.canvas else None)
        self.root.bind_all("<Escape>", lambda _e: self._cancel_relation())
        self.root.protocol("WM_DELETE_WINDOW", self._exit)

    def _snapshot(self) -> str:
        return json.dumps(self.diagram.to_dict(), ensure_ascii=False)

    def _record(self, before: str | None = None) -> None:
        self.undo_stack.append(before or self._snapshot())
        self.undo_stack = self.undo_stack[-60:]
        self.redo_stack.clear()
        self.dirty = True

    def undo(self) -> None:
        if not self.undo_stack:
            return
        self.redo_stack.append(self._snapshot())
        self.diagram = Diagram.from_dict(json.loads(self.undo_stack.pop()))
        self.dirty = True
        self.selected_entity = None
        self.selected_relationship = None
        self.render()

    def redo(self) -> None:
        if not self.redo_stack:
            return
        self.undo_stack.append(self._snapshot())
        self.diagram = Diagram.from_dict(json.loads(self.redo_stack.pop()))
        self.dirty = True
        self.selected_entity = None
        self.selected_relationship = None
        self.render()

    def _confirm_discard(self) -> bool:
        return not self.dirty or messagebox.askyesno("Unsaved changes", "Discard unsaved model changes?", parent=self.root)

    def _exit(self) -> None:
        if self._confirm_discard():
            self.root.destroy()

    def new_model(self) -> None:
        if not self._confirm_discard():
            return
        self.replace_diagram(Diagram())

    def replace_diagram(self, diagram: Diagram) -> None:
        self.diagram = diagram
        self.file_path = None
        self.dirty = bool(diagram.entities)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.selected_entity = None
        self.selected_relationship = None
        self.render()
        self.root.after(100, self.fit_view)

    def open_model(self) -> None:
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(parent=self.root, title="Open model",
                                          filetypes=[("Schema Studio model", "*.schema.json"), ("JSON", "*.json")])
        if not path:
            return
        try:
            diagram = Diagram.load(path)
        except Exception as exc:
            messagebox.showerror("Open failed", str(exc), parent=self.root)
            return
        self.replace_diagram(diagram)
        self.file_path = Path(path)
        self.dirty = False
        self.render()

    def save_model(self) -> None:
        if not self.file_path:
            self.save_model_as()
            return
        try:
            self.diagram.save(self.file_path)
            self.dirty = False
            self.render()
        except Exception as exc:
            messagebox.showerror("Save failed", str(exc), parent=self.root)

    def save_model_as(self) -> None:
        path = filedialog.asksaveasfilename(parent=self.root, title="Save model",
                                            defaultextension=".schema.json",
                                            filetypes=[("Schema Studio model", "*.schema.json")])
        if path:
            self.file_path = Path(path)
            self.save_model()

    def import_schema(self) -> None:
        if self._confirm_discard():
            ImportDialog(self)

    def _world(self, event) -> tuple[float, float]:
        return self.canvas.canvasx(event.x) / self.zoom, self.canvas.canvasy(event.y) / self.zoom

    def _screen(self, x: float, y: float) -> tuple[float, float]:
        return x * self.zoom, y * self.zoom

    def preferred_card_width(self, entity: Entity) -> int:
        heading_width = 45 + self.header_font.measure(entity.display_name)
        attribute_width = max((62 + self.attribute_font.measure(attr.name) +
                               self.type_font.measure(attr.data_type)
                               for attr in entity.attributes), default=0)
        return max(MIN_CARD_WIDTH, math.ceil(max(heading_width, attribute_width)))

    def size_imported_diagram(self, diagram: Diagram) -> None:
        next_y = 60
        for start in range(0, len(diagram.entities), 4):
            row = diagram.entities[start:start + 4]
            next_x = 60
            for entity in row:
                entity.auto_width = True
                entity.width = self.preferred_card_width(entity)
                entity.x, entity.y = next_x, next_y
                next_x += entity.width + 60
            next_y += max(card_height(entity) for entity in row) + 90

    @staticmethod
    def _entity_anchor(entity: Entity, toward: tuple[float, float]) -> tuple[float, float]:
        height = card_height(entity)
        cx = entity.x + entity.width / 2
        cy = entity.y + height / 2
        dx, dy = toward[0] - cx, toward[1] - cy
        if abs(dx) * height >= abs(dy) * entity.width:
            return (entity.x + entity.width if dx >= 0 else entity.x, cy)
        return (cx, entity.y + height if dy >= 0 else entity.y)

    def _relation_path(self, relation: Relationship) -> list[tuple[float, float]]:
        source = self.diagram.entity(relation.source_id)
        target = self.diagram.entity(relation.target_id)
        if not source or not target:
            return []
        vertices = [tuple(point) for point in relation.vertices]
        source_center = (source.x + source.width / 2, source.y + card_height(source) / 2)
        target_center = (target.x + target.width / 2, target.y + card_height(target) / 2)
        return [self._entity_anchor(source, vertices[0] if vertices else target_center),
                *vertices,
                self._entity_anchor(target, vertices[-1] if vertices else source_center)]

    def _nearest_segment(self, relation: Relationship, x: float, y: float) -> int:
        points = self._relation_path(relation)
        distances = []
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            length_squared = (bx - ax) ** 2 + (by - ay) ** 2
            fraction = 0 if not length_squared else max(0, min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / length_squared))
            distances.append((x - ax - fraction * (bx - ax)) ** 2 +
                             (y - ay - fraction * (by - ay)) ** 2)
        return min(range(len(distances)), key=distances.__getitem__) if distances else 0

    def _tag_at(self, event) -> tuple[str | None, str | None]:
        items = self.canvas.find_overlapping(self.canvas.canvasx(event.x) - 2,
                                             self.canvas.canvasy(event.y) - 2,
                                             self.canvas.canvasx(event.x) + 2,
                                             self.canvas.canvasy(event.y) + 2)
        for item in reversed(items):
            for tag in self.canvas.gettags(item):
                if tag.startswith("connector:"):
                    return "connector", tag.split(":", 1)[1]
                if tag.startswith("resize:"):
                    return "resize", tag.split(":", 1)[1]
                if tag.startswith("vertex:"):
                    return "vertex", tag.split(":", 1)[1]
                if tag.startswith("entity:"):
                    return "entity", tag.split(":", 1)[1]
                if tag.startswith("relation:"):
                    return "relation", tag.split(":", 1)[1]
        return None, None

    def _palette_press(self, _event) -> None:
        self.palette_drag = True

    def _palette_release(self, event) -> None:
        if not self.palette_drag:
            return
        self.palette_drag = False
        x = event.x_root - self.canvas.winfo_rootx()
        y = event.y_root - self.canvas.winfo_rooty()
        if 0 <= x < self.canvas.winfo_width() and 0 <= y < self.canvas.winfo_height():
            world_x = self.canvas.canvasx(x) / self.zoom
            world_y = self.canvas.canvasy(y) / self.zoom
            self.add_entity(world_x, world_y)
        else:
            self.add_entity()

    def add_entity(self, x: float | None = None, y: float | None = None) -> None:
        self._record()
        if x is None or y is None:
            x = self.canvas.canvasx(self.canvas.winfo_width() / 2) / self.zoom
            y = self.canvas.canvasy(self.canvas.winfo_height() / 2) / self.zoom
        names = {e.name for e in self.diagram.entities}
        base = "New entity"
        name = base
        number = 2
        while name in names:
            name = f"{base} {number}"
            number += 1
        entity = Entity(name=name, y=max(0, y - 35), auto_width=True)
        entity.attributes.append(Attribute(name="id", data_type="integer", nullable=False, primary_key=True))
        entity.width = self.preferred_card_width(entity)
        entity.x = max(0, x - entity.width / 2)
        self.diagram.entities.append(entity)
        self.selected_entity = entity.id
        self.selected_relationship = None
        self.render()

    def start_relationship(self) -> None:
        self.relation_mode = True
        self.relation_start = self.selected_entity
        self.status.configure(text="Drag from an entity connector to another entity, or click the first entity then the second.")

    def _cancel_relation(self) -> None:
        self.relation_mode = False
        self.relation_start = None
        if self.preview_line:
            self.canvas.delete(self.preview_line)
            self.preview_line = None
        self.render()

    def _canvas_press(self, event) -> None:
        self.canvas.focus_set()
        kind, item_id = self._tag_at(event)
        if kind == "resize":
            entity = self.diagram.entity(item_id)
            if not entity:
                return
            self.selected_entity = item_id
            self.selected_relationship = None
            self.relation_mode = False
            self.relation_start = None
            self.preview_line = None
            x, y = self._world(event)
            self.resize_entity = item_id
            self.resize_origin = (x, y, entity.width, card_height(entity))
            self.resize_snapshot = self._snapshot()
            self.render()
            return
        if kind == "vertex":
            relation_id, index = item_id.rsplit(":", 1)
            self.selected_entity = None
            self.selected_relationship = relation_id
            self.relation_mode = False
            self.relation_start = None
            self.preview_line = None
            self.drag_vertex = (relation_id, int(index))
            self.drag_vertex_snapshot = self._snapshot()
            self.render()
            return
        if kind == "connector":
            self.relation_mode = True
            self.relation_start = item_id
            return
        if self.relation_mode and not self.relation_start and kind == "entity":
            self.relation_start = item_id
            self.status.configure(text="Select the second entity to complete the relationship.")
            return
        if self.relation_start and kind == "entity" and item_id != self.relation_start:
            self._add_relation(self.relation_start, item_id)
            self.relation_mode = False
            self.relation_start = None
            return
        if kind == "entity":
            entity = self.diagram.entity(item_id)
            if not entity:
                return
            self.selected_entity = item_id
            self.selected_relationship = None
            x, y = self._world(event)
            self.drag_entity = item_id
            self.drag_origin = (x, y, entity.x, entity.y)
            self.drag_snapshot = self._snapshot()
            self.render()
        elif kind == "relation":
            self.selected_entity = None
            self.selected_relationship = item_id
            self.relation_mode = False
            self.relation_start = None
            self.preview_line = None
            relation = next((r for r in self.diagram.relationships if r.id == item_id), None)
            if relation:
                x, y = self._world(event)
                self.pending_bend = (item_id, self._nearest_segment(relation, x, y), event.x, event.y)
                self.pending_bend_snapshot = self._snapshot()
            self.render()
        else:
            self.selected_entity = None
            self.selected_relationship = None
            self.relation_mode = False
            self.relation_start = None
            if self.preview_line:
                self.canvas.delete(self.preview_line)
                self.preview_line = None
            self.render()
            self._pan_press(event)

    def _canvas_motion(self, event) -> None:
        if self.resize_entity and self.resize_origin:
            entity = self.diagram.entity(self.resize_entity)
            if entity:
                x, y = self._world(event)
                start_x, start_y, start_width, start_height = self.resize_origin
                entity.width = max(MIN_CARD_WIDTH, start_width + x - start_x)
                if entity.width != start_width:
                    entity.auto_width = False
                entity.height = max(minimum_card_height(entity), start_height + y - start_y)
                self.render(update_inspector=False)
                self.canvas.configure(cursor="size_nw_se")
            return
        if self.pending_bend:
            relation_id, index, start_x, start_y = self.pending_bend
            if (event.x - start_x) ** 2 + (event.y - start_y) ** 2 >= 25:
                relation = next((r for r in self.diagram.relationships if r.id == relation_id), None)
                if relation:
                    x, y = self._world(event)
                    relation.vertices.insert(index, [max(0, x), max(0, y)])
                    self.drag_vertex = (relation_id, index)
                    self.drag_vertex_snapshot = self.pending_bend_snapshot
                    self.render(update_inspector=False)
                self.pending_bend = None
                self.pending_bend_snapshot = None
            return
        if self.drag_vertex:
            relation_id, index = self.drag_vertex
            relation = next((r for r in self.diagram.relationships if r.id == relation_id), None)
            if relation and index < len(relation.vertices):
                x, y = self._world(event)
                relation.vertices[index] = [max(0, x), max(0, y)]
                self.render(update_inspector=False)
            return
        if self.relation_start:
            source = self.diagram.entity(self.relation_start)
            if source:
                if self.preview_line:
                    self.canvas.delete(self.preview_line)
                sx, sy = self._screen(source.x + source.width, source.y + HEADER_HEIGHT / 2)
                self.preview_line = self.canvas.create_line(sx, sy, self.canvas.canvasx(event.x),
                                                            self.canvas.canvasy(event.y), fill="#4677d4",
                                                            width=2, dash=(5, 3), arrow=tk.LAST)
            return
        if self.drag_entity and self.drag_origin:
            entity = self.diagram.entity(self.drag_entity)
            if entity:
                x, y = self._world(event)
                start_x, start_y, entity_x, entity_y = self.drag_origin
                entity.x = max(0, entity_x + x - start_x)
                entity.y = max(0, entity_y + y - start_y)
                self.render(update_inspector=False)
        elif self.panning:
            self.canvas.scan_dragto(event.x, event.y, gain=1)

    def _canvas_release(self, event) -> None:
        if self.resize_entity:
            if self.resize_snapshot and self._snapshot() != self.resize_snapshot:
                self._record(self.resize_snapshot)
            self.resize_entity = None
            self.resize_origin = None
            self.resize_snapshot = None
            self.render()
            self._canvas_hover(event)
            return
        if self.drag_vertex:
            if self.drag_vertex_snapshot and self._snapshot() != self.drag_vertex_snapshot:
                self._record(self.drag_vertex_snapshot)
            self.drag_vertex = None
            self.drag_vertex_snapshot = None
            self.render()
            self._canvas_hover(event)
            return
        if self.pending_bend:
            self.pending_bend = None
            self.pending_bend_snapshot = None
            return
        if self.relation_start:
            kind, item_id = self._tag_at(event)
            if kind in ("entity", "connector") and item_id != self.relation_start:
                self._add_relation(self.relation_start, item_id)
                self.relation_mode = False
                self.relation_start = None
            if self.preview_line:
                self.canvas.delete(self.preview_line)
                self.preview_line = None
            self.render()
        if self.drag_entity and self.drag_snapshot and self._snapshot() != self.drag_snapshot:
            self._record(self.drag_snapshot)
        self.drag_entity = None
        self.drag_origin = None
        self.drag_snapshot = None
        self.panning = False
        self._canvas_hover(event)

    def _canvas_double_click(self, event) -> None:
        kind, item_id = self._tag_at(event)
        if kind == "relation":
            self.pending_bend = None
            self.pending_bend_snapshot = None
            x, y = self._world(event)
            self.add_vertex(item_id, x, y)

    def add_vertex(self, relation_id: str, x: float, y: float) -> None:
        relation = next((r for r in self.diagram.relationships if r.id == relation_id), None)
        if not relation:
            return
        index = self._nearest_segment(relation, x, y)
        self._record()
        relation.vertices.insert(index, [max(0, x), max(0, y)])
        self.selected_entity = None
        self.selected_relationship = relation_id
        self.render()

    def remove_vertex(self, relation_id: str, index: int) -> None:
        relation = next((r for r in self.diagram.relationships if r.id == relation_id), None)
        if not relation or index >= len(relation.vertices):
            return
        self._record()
        relation.vertices.pop(index)
        self.selected_entity = None
        self.selected_relationship = relation_id
        self.render()

    def _add_relation(self, source_id: str, target_id: str) -> None:
        if not self.diagram.entity(source_id) or not self.diagram.entity(target_id):
            return
        self._record()
        relation = Relationship(source_id=source_id, target_id=target_id,
                                name=f"{self.diagram.entity(source_id).name} → {self.diagram.entity(target_id).name}")
        self.diagram.relationships.append(relation)
        self.selected_relationship = relation.id
        self.selected_entity = None
        self.render()

    def _context_menu(self, event) -> None:
        kind, item_id = self._tag_at(event)
        if kind == "entity":
            self.selected_entity = item_id
            self.selected_relationship = None
        elif kind in ("relation", "vertex"):
            self.selected_entity = None
            self.selected_relationship = item_id if kind == "relation" else item_id.rsplit(":", 1)[0]
        menu = tk.Menu(self.root, tearoff=False)
        x, y = self._world(event)
        if kind == "vertex":
            relation_id, index = item_id.rsplit(":", 1)
            menu.add_command(label="Remove bend", command=lambda: self.remove_vertex(relation_id, int(index)))
        elif kind == "relation":
            menu.add_command(label="Add bend here", command=lambda: self.add_vertex(item_id, x, y))
            menu.add_command(label="Delete relationship", command=self.delete_selected)
        else:
            menu.add_command(label="Add entity here", command=lambda: self.add_entity(x, y))
        if kind == "entity":
            menu.add_command(label="Add attribute", command=self.add_attribute)
            menu.add_command(label="Start relationship", command=self.start_relationship)
            menu.add_separator()
            menu.add_command(label="Delete entity", command=self.delete_selected)
        self.render()
        menu.tk_popup(event.x_root, event.y_root)

    def delete_selected(self) -> None:
        if self.selected_entity:
            self._record()
            self.diagram.remove_entity(self.selected_entity)
            self.selected_entity = None
        elif self.selected_relationship:
            self._record()
            self.diagram.relationships = [r for r in self.diagram.relationships
                                          if r.id != self.selected_relationship]
            self.selected_relationship = None
        else:
            return
        self.render()

    def _tree_select(self, _event) -> None:
        selected = self.tree.selection()
        if selected:
            self.selected_entity = selected[0]
            self.selected_relationship = None
            self.render(update_tree=False)

    def _canvas_hover(self, event) -> None:
        if self.resize_entity:
            cursor = "size_nw_se"
        elif self.drag_vertex or self.panning:
            cursor = "fleur"
        else:
            kind, _ = self._tag_at(event)
            cursor = "size_nw_se" if kind == "resize" else "fleur" if kind in ("entity", "vertex") else "hand2" if kind == "relation" else "fleur"
        self.canvas.configure(cursor=cursor)

    def _pan_press(self, event) -> None:
        self.panning = True
        self.canvas.scan_mark(event.x, event.y)
        self.canvas.configure(cursor="fleur")

    def _pan_motion(self, event) -> None:
        if self.panning:
            self.canvas.scan_dragto(event.x, event.y, gain=1)

    def _pan_release(self, event) -> None:
        self.panning = False
        self._canvas_hover(event)

    def _wheel_zoom(self, event, direction: int | None = None) -> str:
        steps = direction if direction is not None else event.delta / 120
        if steps:
            self._zoom_at(self.zoom * 1.12 ** steps, event.x, event.y)
        return "break"

    def _zoom_at(self, value: float, x: float, y: float) -> None:
        new_zoom = max(0.35, min(2.5, value))
        if new_zoom == self.zoom:
            return
        world_x = self.canvas.canvasx(x) / self.zoom
        world_y = self.canvas.canvasy(y) / self.zoom
        self.zoom = new_zoom
        self.render(update_inspector=False)
        left, top, right, bottom = map(float, self.canvas.cget("scrollregion").split())
        self.canvas.xview_moveto((world_x * new_zoom - x - left) / (right - left))
        self.canvas.yview_moveto((world_y * new_zoom - y - top) / (bottom - top))

    def set_zoom(self, value: float) -> None:
        self._zoom_at(value, self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2)

    def auto_layout(self) -> None:
        if not self.diagram.entities:
            return
        before = self._snapshot()
        arrange_diagram(self.diagram, card_height)
        if self._snapshot() != before:
            self._record(before)
        self.fit_view()
        self.render()

    def fit_view(self) -> None:
        if not self.diagram.entities:
            self.canvas.xview_moveto(0)
            self.canvas.yview_moveto(0)
            return
        max_x = max([e.x + e.width for e in self.diagram.entities] +
                    [point[0] for relation in self.diagram.relationships for point in relation.vertices]) + 80
        max_y = max([e.y + card_height(e) for e in self.diagram.entities] +
                    [point[1] for relation in self.diagram.relationships for point in relation.vertices]) + 80
        self.zoom = max(0.35, min(1.3, self.canvas.winfo_width() / max_x,
                                  self.canvas.winfo_height() / max_y))
        self.render(update_inspector=False)
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

    def render(self, *, update_inspector: bool = True, update_tree: bool = True) -> None:
        self.canvas.delete("all")
        extent_x = max([e.x + e.width for e in self.diagram.entities] +
                       [point[0] for relation in self.diagram.relationships for point in relation.vertices] + [1000]) + 400
        extent_y = max([e.y + card_height(e) for e in self.diagram.entities] +
                       [point[1] for relation in self.diagram.relationships for point in relation.vertices] + [500]) + 400
        width = max(1400, extent_x) * self.zoom
        height = max(900, extent_y) * self.zoom
        step = max(16, int(24 * self.zoom))
        for x in range(0, int(width), step):
            self.canvas.create_line(x, 0, x, height, fill="#eaf0f7")
        for y in range(0, int(height), step):
            self.canvas.create_line(0, y, width, y, fill="#eaf0f7")
        self.canvas.configure(scrollregion=(0, 0, width, height))
        previous_paths: list[list[tuple[float, float]]] = []
        for relation in self.diagram.relationships:
            points = [self._screen(x, y) for x, y in self._relation_path(relation)]
            if len(points) < 2:
                continue
            color = "#2563c9" if relation.id == self.selected_relationship else "#7b8ca5"
            tag = f"relation:{relation.id}"
            for start, end in zip(points, points[1:]):
                crossings = [fraction for path in previous_paths
                             for other_start, other_end in zip(path, path[1:])
                             if (fraction := segment_crossing(start, end, other_start, other_end)) is not None]
                for piece in bridged_segment(start, end, crossings, max(6, 8 * self.zoom)):
                    if len(piece) > 2:
                        self.canvas.create_line(*piece[0], *piece[-1], fill="#f5f8fc",
                                                width=9, capstyle=tk.ROUND, tags=(tag,))
                    self.canvas.create_line(*(coordinate for point in piece for coordinate in point),
                                            fill=color, width=4 if relation.id == self.selected_relationship else 3,
                                            joinstyle=tk.ROUND, capstyle=tk.ROUND, tags=(tag,))
            previous_paths.append(points)
            self._draw_cardinality(points[0], points[1], relation.source_cardinality, color, tag)
            self._draw_cardinality(points[-1], points[-2], relation.target_cardinality, color, tag)
            lengths = [math.dist(start, end) for start, end in zip(points, points[1:])]
            halfway = sum(lengths) / 2
            mid_x, mid_y = points[0]
            for (ax, ay), (bx, by), length in zip(points, points[1:], lengths):
                if halfway <= length:
                    fraction = halfway / length if length else 0
                    mid_x, mid_y = ax + fraction * (bx - ax), ay + fraction * (by - ay)
                    break
                halfway -= length
            source_mark = "1" if relation.source_cardinality == "one" else "N"
            target_mark = "1" if relation.target_cardinality == "one" else "N"
            label = f"{relation.name[:22]}  ({source_mark}:{target_mark})" if relation.name else f"{source_mark}:{target_mark}"
            self.canvas.create_text(mid_x, mid_y - 12, text=label,
                                    fill="#52657f", font=("Segoe UI", max(8, int(9 * self.zoom))), tags=(tag,))
        for entity in self.diagram.entities:
            self._draw_entity(entity)
        if self.selected_relationship:
            relation = next((r for r in self.diagram.relationships if r.id == self.selected_relationship), None)
            if relation:
                for index, (x, y) in enumerate(relation.vertices):
                    sx, sy = self._screen(x, y)
                    radius = max(6, 7 * self.zoom)
                    self.canvas.create_oval(sx - radius, sy - radius, sx + radius, sy + radius,
                                            fill="#ffffff", outline="#2563c9", width=2,
                                            tags=(f"vertex:{relation.id}:{index}",))
        if not self.diagram.entities:
            self.canvas.create_text(self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2,
                                    text="Add an entity or import a PostgreSQL schema to begin",
                                    fill="#71849d", font=("Segoe UI", 14))
        if update_tree:
            self._refresh_tree()
        if update_inspector:
            self._refresh_inspector()
        self.zoom_label.configure(text=f"{int(self.zoom * 100)}%")
        self.root.title(f"Schema Studio — {self.diagram.title}{' *' if self.dirty else ''}")
        self.status.configure(text=f"{len(self.diagram.entities)} entities  •  {len(self.diagram.relationships)} relationships"
                              + (f"  •  {self.diagram.imported_from}" if self.diagram.imported_from else ""))

    def _draw_cardinality(self, endpoint: tuple[float, float], neighbor: tuple[float, float],
                          cardinality: str, color: str, tag: str) -> None:
        ex, ey = endpoint
        dx, dy = neighbor[0] - ex, neighbor[1] - ey
        length = math.hypot(dx, dy) or 1
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        size = max(7, 9 * self.zoom)
        if cardinality == "one":
            cx, cy = ex + ux * size, ey + uy * size
            self.canvas.create_line(cx - px * size * 0.7, cy - py * size * 0.7,
                                    cx + px * size * 0.7, cy + py * size * 0.7,
                                    fill=color, width=2, tags=(tag,))
        else:
            base_x, base_y = ex + ux * size * 1.5, ey + uy * size * 1.5
            for offset in (-1, 0, 1):
                self.canvas.create_line(base_x, base_y,
                                        ex + px * size * 0.8 * offset,
                                        ey + py * size * 0.8 * offset,
                                        fill=color, width=2, tags=(tag,))

    @staticmethod
    def _fit_text(value: str, width: float, font: tkfont.Font) -> str:
        if font.measure(value) <= width:
            return value
        ellipsis = "…"
        if font.measure(ellipsis) > width:
            return ""
        low, high = 0, len(value)
        while low < high:
            middle = (low + high + 1) // 2
            if font.measure(value[:middle] + ellipsis) <= width:
                low = middle
            else:
                high = middle - 1
        return value[:low] + ellipsis

    def _scaled_font(self, base_size: int, minimum: int, weight: str = "normal") -> tkfont.Font:
        key = (max(minimum, int(base_size * self.zoom)), weight)
        if key not in self.font_cache:
            self.font_cache[key] = tkfont.Font(root=self.root, family="Segoe UI", size=key[0], weight=weight)
        return self.font_cache[key]

    def _draw_entity(self, entity: Entity) -> None:
        x1, y1 = self._screen(entity.x, entity.y)
        x2, y2 = self._screen(entity.x + entity.width, entity.y + card_height(entity))
        header_y = y1 + HEADER_HEIGHT * self.zoom
        selected = entity.id == self.selected_entity
        header_font = self._scaled_font(11, 8, "bold")
        attribute_font = self._scaled_font(9, 7)
        type_font = self._scaled_font(8, 7)
        tag = f"entity:{entity.id}"
        self.canvas.create_rectangle(x1 + 3, y1 + 4, x2 + 3, y2 + 4,
                                     fill="#dce5f0", outline="", tags=(tag,))
        self.canvas.create_rectangle(x1, y1, x2, y2, fill="#ffffff",
                                     outline="#2e6dd8" if selected else "#b9c9dc",
                                     width=2 if selected else 1, tags=(tag,))
        self.canvas.create_rectangle(x1, y1, x2, header_y, fill="#174b8c" if selected else "#315b90",
                                     outline="", tags=(tag,))
        self.canvas.create_text(x1 + 13 * self.zoom, y1 + 19 * self.zoom,
                                text=self._fit_text(entity.display_name, (entity.width - 45) * self.zoom, header_font),
                                anchor="w", fill="white",
                                font=header_font, tags=(tag,))
        if not entity.attributes:
            self.canvas.create_text(x1 + 13 * self.zoom, header_y + 15 * self.zoom,
                                    text="No attributes", anchor="w", fill="#8a9ab0",
                                    font=("Segoe UI", max(7, int(9 * self.zoom))), tags=(tag,))
        for index, attr in enumerate(entity.attributes):
            y = header_y + (index + 0.5) * ROW_HEIGHT * self.zoom
            if index % 2 == 1:
                self.canvas.create_rectangle(x1 + 1, header_y + index * ROW_HEIGHT * self.zoom,
                                             x2 - 1, header_y + (index + 1) * ROW_HEIGHT * self.zoom,
                                             fill="#f6f9fd", outline="", tags=(tag,))
            marker = "◆" if attr.primary_key else "·"
            self.canvas.create_text(x1 + 12 * self.zoom, y, text=marker, anchor="w",
                                    fill="#d69924" if attr.primary_key else "#9caabd",
                                    font=("Segoe UI", max(8, int(10 * self.zoom))), tags=(tag,))
            available = max(0, (entity.width - 62) * self.zoom)
            name_width = attribute_font.measure(attr.name)
            type_width = type_font.measure(attr.data_type)
            if name_width + type_width <= available:
                name_limit, type_limit = name_width, type_width
            else:
                type_limit = min(type_width, max(45, available * 0.42))
                name_limit = max(0, available - type_limit)
            self.canvas.create_text(x1 + 30 * self.zoom, y,
                                    text=self._fit_text(attr.name, name_limit, attribute_font), anchor="w",
                                    fill="#27384f", font=attribute_font, tags=(tag,))
            self.canvas.create_text(x2 - 10 * self.zoom, y,
                                    text=self._fit_text(attr.data_type, type_limit, type_font), anchor="e",
                                    fill="#6e7f96", font=type_font, tags=(tag,))
        cx = x2
        cy = y1 + 19 * self.zoom
        radius = 7 * self.zoom
        self.canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius,
                                fill="#ffffff", outline="#2e6dd8", width=2,
                                tags=(f"connector:{entity.id}",))
        if selected:
            grip = max(6, 8 * self.zoom)
            self.canvas.create_rectangle(x2 - grip, y2 - grip, x2 + 2, y2 + 2,
                                         fill="#ffffff", outline="#2e6dd8", width=2,
                                         tags=(f"resize:{entity.id}",))

    def _refresh_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for entity in self.diagram.entities:
            self.tree.insert("", "end", iid=entity.id, text=entity.display_name)
        if self.selected_entity and self.tree.exists(self.selected_entity):
            self.tree.selection_set(self.selected_entity)

    def _refresh_inspector(self) -> None:
        for widget in self.inspector_content.winfo_children():
            widget.destroy()
        if self.selected_entity:
            entity = self.diagram.entity(self.selected_entity)
            if entity:
                self._entity_inspector(entity)
                return
        if self.selected_relationship:
            relation = next((r for r in self.diagram.relationships if r.id == self.selected_relationship), None)
            if relation:
                self._relationship_inspector(relation)
                return
        ttk.Label(self.inspector_content, text="Select an entity or relationship\nto edit its properties.",
                  foreground="#66788f").pack(anchor="w")
        ttk.Label(self.inspector_content,
                  text="Tip: drag empty space to pan and scroll to zoom. Drag an entity to move it, or its blue connector to link it.",
                  wraplength=245, foreground="#66788f").pack(anchor="w", pady=(20, 0))

    def _entity_inspector(self, entity: Entity) -> None:
        ttk.Label(self.inspector_content, text="ENTITY", foreground="#617187").pack(anchor="w")
        name_var = tk.StringVar(value=entity.name)
        schema_var = tk.StringVar(value=entity.schema)
        note_var = tk.StringVar(value=entity.note)
        width_var = tk.StringVar(value=f"{entity.width:g}")
        height_var = tk.StringVar(value=f"{card_height(entity):g}")
        for label, variable in (("Name", name_var), ("Schema", schema_var), ("Note", note_var)):
            ttk.Label(self.inspector_content, text=label).pack(anchor="w", pady=(10, 2))
            ttk.Entry(self.inspector_content, textvariable=variable).pack(fill="x")
        dimensions = ttk.Frame(self.inspector_content)
        dimensions.pack(fill="x", pady=(10, 0))
        for column, (label, variable) in enumerate((("Width", width_var), ("Height", height_var))):
            group = ttk.Frame(dimensions)
            group.pack(side="left", fill="x", expand=True, padx=(0, 6) if column == 0 else (6, 0))
            ttk.Label(group, text=label).pack(anchor="w", pady=(0, 2))
            ttk.Entry(group, textvariable=variable).pack(fill="x")
        def apply_details() -> None:
            new_name = name_var.get().strip()
            new_schema = schema_var.get().strip()
            new_note = note_var.get().strip()
            if not new_name:
                messagebox.showerror("Entity name", "Enter an entity name.", parent=self.root)
                return
            try:
                width = float(width_var.get())
                height = float(height_var.get())
            except ValueError:
                messagebox.showerror("Entity size", "Enter numeric width and height values.", parent=self.root)
                return
            minimum_height = minimum_card_height(entity)
            if not math.isfinite(width) or not math.isfinite(height) or width < MIN_CARD_WIDTH or height < minimum_height:
                messagebox.showerror("Entity size", f"Width must be at least {MIN_CARD_WIDTH} and height at least {minimum_height}.", parent=self.root)
                return
            auto_width = entity.auto_width and width == entity.width
            if auto_width:
                width = self.preferred_card_width(replace(entity, name=new_name, schema=new_schema))
            changed = ((entity.name, entity.schema, entity.note, entity.width, entity.auto_width, card_height(entity)) !=
                       (new_name, new_schema, new_note, width, auto_width, height))
            if changed:
                self._record()
                entity.name = new_name
                entity.schema = new_schema
                entity.note = new_note
                entity.width = width
                entity.auto_width = auto_width
                if height != card_height(entity):
                    entity.height = height
                self.render()
        ttk.Button(self.inspector_content, text="Apply details", command=apply_details).pack(anchor="e", pady=(10, 20))
        ttk.Label(self.inspector_content, text="ATTRIBUTES", foreground="#617187").pack(anchor="w")
        attributes = ttk.Treeview(self.inspector_content, columns=("type",), show="tree headings", height=10)
        attributes.heading("#0", text="Name")
        attributes.heading("type", text="Type")
        attributes.column("#0", width=125)
        attributes.column("type", width=100)
        attributes.pack(fill="both", expand=True, pady=(8, 8))
        for attr in entity.attributes:
            attributes.insert("", "end", iid=attr.id, text=("◆ " if attr.primary_key else "") + attr.name,
                              values=(attr.data_type,))
        attributes.bind("<Double-1>", lambda _e: self.edit_attribute(attributes))
        actions = ttk.Frame(self.inspector_content)
        actions.pack(fill="x")
        ttk.Button(actions, text="Add", command=self.add_attribute).pack(side="left")
        ttk.Button(actions, text="Edit", command=lambda: self.edit_attribute(attributes)).pack(side="left", padx=4)
        ttk.Button(actions, text="Remove", command=lambda: self.remove_attribute(attributes)).pack(side="left")
        ttk.Button(self.inspector_content, text="Delete entity", command=self.delete_selected).pack(anchor="w", pady=(24, 0))

    def add_attribute(self) -> None:
        entity = self.diagram.entity(self.selected_entity or "")
        if not entity:
            return
        dialog = AttributeDialog(self.root)
        self.root.wait_window(dialog)
        if dialog.result:
            self._record()
            entity.attributes.append(dialog.result)
            if entity.auto_width:
                entity.width = self.preferred_card_width(entity)
            self.render()

    def edit_attribute(self, tree: ttk.Treeview) -> None:
        entity = self.diagram.entity(self.selected_entity or "")
        selected = tree.selection()
        if not entity or not selected:
            return
        old = next((a for a in entity.attributes if a.id == selected[0]), None)
        if not old:
            return
        dialog = AttributeDialog(self.root, old)
        self.root.wait_window(dialog)
        if dialog.result and dialog.result != old:
            self._record()
            entity.attributes[entity.attributes.index(old)] = dialog.result
            if entity.auto_width:
                entity.width = self.preferred_card_width(entity)
            self.render()

    def remove_attribute(self, tree: ttk.Treeview) -> None:
        entity = self.diagram.entity(self.selected_entity or "")
        selected = tree.selection()
        if not entity or not selected:
            return
        self._record()
        entity.attributes = [a for a in entity.attributes if a.id != selected[0]]
        if entity.auto_width:
            entity.width = self.preferred_card_width(entity)
        for relation in self.diagram.relationships:
            relation.source_attributes = [i for i in relation.source_attributes if i != selected[0]]
            relation.target_attributes = [i for i in relation.target_attributes if i != selected[0]]
        self.render()

    def _relationship_inspector(self, relation: Relationship) -> None:
        ttk.Label(self.inspector_content, text="RELATIONSHIP", foreground="#617187").pack(anchor="w")
        source = self.diagram.entity(relation.source_id)
        target = self.diagram.entity(relation.target_id)
        ttk.Label(self.inspector_content,
                  text=f"{source.display_name if source else '?'}  →  {target.display_name if target else '?'}",
                  wraplength=250).pack(anchor="w", pady=(10, 15))
        ttk.Label(self.inspector_content, text="Name").pack(anchor="w")
        name = tk.StringVar(value=relation.name)
        ttk.Entry(self.inspector_content, textvariable=name).pack(fill="x", pady=(2, 8))
        source_cardinality = tk.StringVar(value=relation.source_cardinality.title())
        target_cardinality = tk.StringVar(value=relation.target_cardinality.title())
        for label, variable in ((f"{source.name if source else 'Source'} end", source_cardinality),
                                (f"{target.name if target else 'Target'} end", target_cardinality)):
            ttk.Label(self.inspector_content, text=label).pack(anchor="w", pady=(10, 2))
            ttk.Combobox(self.inspector_content, textvariable=variable, values=("One", "Many"),
                         state="readonly").pack(fill="x")
        def apply_details() -> None:
            values = (name.get().strip(), source_cardinality.get().lower(), target_cardinality.get().lower())
            if (relation.name, relation.source_cardinality, relation.target_cardinality) != values:
                self._record()
                relation.name, relation.source_cardinality, relation.target_cardinality = values
                self.render()
        ttk.Button(self.inspector_content, text="Apply relationship", command=apply_details).pack(anchor="e", pady=(12, 0))
        ttk.Label(self.inspector_content,
                  text="Drag the line to add a bend. Drag its dots to reshape it; right-click a dot to remove it.",
                  wraplength=250, foreground="#66788f").pack(anchor="w", pady=(18, 0))
        if relation.source_attributes:
            ttk.Label(self.inspector_content, text=f"Mapped columns: {len(relation.source_attributes)}",
                      foreground="#617187").pack(anchor="w", pady=(18, 0))
        ttk.Button(self.inspector_content, text="Delete relationship",
                   command=self.delete_selected).pack(anchor="w", pady=(25, 0))


def main() -> None:
    root = tk.Tk()
    ModelerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
