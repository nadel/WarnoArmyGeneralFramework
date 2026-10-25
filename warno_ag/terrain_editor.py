"""Small Tkinter editor for imported terrain folders. No game installation needed."""
from __future__ import annotations

import argparse
import copy
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageTk

from .terrain_project import ENTRY_KEYS, LAYERS, SIDE_COLORS, TERRAIN_COLORS, TerrainProject
from .terrain_units import CampaignUnits
from .terrain_campaign import campaign_objective_context, configure_objectives


UNIT_LAYERS = ('aviation', 'army', 'airfields')
EDITOR_LAYERS = (*LAYERS, *UNIT_LAYERS)


def render_map(project, surface, layers, size):
    """Composite visible layers; selection is drawn separately by the canvas."""
    layers = {layers} if isinstance(layers, str) else set(layers)
    image = surface.resize(size, Image.Resampling.LANCZOS).convert('RGBA')
    overlay = Image.new('RGBA', size)
    draw = ImageDraw.Draw(overlay)
    left, top, right, bottom = project.world['bounds']
    scale_x, scale_y = size[0] / (right - left), size[1] / (bottom - top)

    def pixels(bounds):
        x1, y1, x2, y2 = bounds
        return ((x1 - left) * scale_x, (y1 - top) * scale_y,
                (x2 - left) * scale_x, (y2 - top) * scale_y)

    for layer in ('strategic_grid', 'influence'):
        if layer in layers:
            for cell in project.cells:
                color = project.color(layer, cell)
                if color:
                    draw.rectangle(pixels(project.grid.cell_bounds(*cell)),
                                   fill=(*ImageColor.getrgb(color), 110))
            image = Image.alpha_composite(image, overlay)
            overlay = Image.new('RGBA', size)
            draw = ImageDraw.Draw(overlay)
    image = image.convert('RGB')
    draw = ImageDraw.Draw(image)
    x1, y1, x2, y2 = pixels(project.grid.bounds)
    for column in range(project.grid.width + 1):
        x = x1 + (x2 - x1) * column / project.grid.width
        draw.line((x, y1, x, y2), fill='#5c6570')
    for row in range(project.grid.height + 1):
        y = y1 + (y2 - y1) * row / project.grid.height
        draw.line((x1, y, x2, y), fill='#5c6570')
    cell_width = (x2 - x1) / project.grid.width
    cell_height = (y2 - y1) / project.grid.height
    font = ImageFont.load_default(size=max(1, min(18, int(min(cell_width, cell_height) * 0.36))))
    padding = max(1, min(3, min(cell_width, cell_height) * 0.08))

    def marker(position, letter, anchor, color, boxed=False):
        if boxed:
            bx1, by1, bx2, by2 = draw.textbbox(position, letter, font=font, anchor=anchor)
            draw.rectangle((bx1 - 1, by1 - 1, bx2, by2), fill='white')
        draw.text(position, letter, font=font, fill=color or 'black', anchor=anchor)

    unit_cells = {}
    if project.campaign_units:
        for (layer, _identifier), unit in project.campaign_units.units.items():
            cell = project.cell_at(*unit['position'])
            if cell is not None and (layer in layers or layer == 'aviation' and 'airfields' in layers):
                unit_cells.setdefault(cell, {})[layer] = unit

    for cell in project.cells:
        x1, y1, x2, y2 = pixels(project.grid.cell_bounds(*cell))
        if 'road' in layers and project.color('road', cell):
            cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
            arm = min(7, cell_width * 0.2, cell_height * 0.2)
            draw.line((cx - arm, cy, cx + arm, cy), fill='black')
            draw.line((cx, cy - arm, cx, cy + arm), fill='black')
        for layer, letter, position, anchor, color in (
                ('flags', 'F', (x2 - padding, y2 - padding), 'rb', project.color('flags', cell)),
                ('labels', 'L', (x1 + padding, y2 - padding), 'lb', 'black'),
                ('waypoints', 'W', (x1 + padding, y1 + padding), 'lt', 'white')):
            if layer in layers and project.entries_at(layer, cell):
                marker(position, letter, anchor, color, boxed=layer in ('flags', 'labels'))
        units = unit_cells.get(cell, {})
        for layer, letter, position, anchor in (
                ('aviation', 'A', ((x1 + x2) / 2, y1 + padding), 'mt'),
                ('army', 'U', ((x1 + x2) / 2, y1 + padding), 'mt'),
                ('airfields', 'AF', ((x1 + x2) / 2, y2 - padding), 'mb')):
            unit_layer = 'aviation' if layer == 'airfields' else layer
            if layer in layers and unit_layer in units:
                if layer == 'aviation' and 'army' in units:
                    position = (x1 + cell_width * 0.4, position[1])
                elif layer == 'army' and 'aviation' in units and 'aviation' in layers:
                    position = (x1 + cell_width * 0.65, position[1])
                marker(position, letter, anchor, SIDE_COLORS[units[unit_layer]['side']], boxed=True)
    return image


def cells_on_segment(project, start, end):
    """Find cells crossed by a cursor segment, including between motion events."""
    times = {0.0, 1.0}
    left, top, right, bottom = project.grid.bounds
    for axis, origin, extent, count in ((0, left, right - left, project.grid.width),
                                       (1, top, bottom - top, project.grid.height)):
        delta = end[axis] - start[axis]
        if delta:
            for index in range(count + 1):
                time = (origin + extent * index / count - start[axis]) / delta
                if 0 < time < 1:
                    times.add(time)
    ordered = sorted(times)
    samples = ordered + [(first + second) / 2 for first, second in zip(ordered, ordered[1:])]
    return {cell for time in samples
            if (cell := project.cell_at(*(start[axis] + (end[axis] - start[axis]) * time
                                          for axis in (0, 1)))) is not None}


class CampaignObjectivesDialog(simpledialog.Dialog):
    def __init__(self, parent, campaign, map_data):
        self.campaign = campaign
        self.map_data = map_data
        self.result = None
        super().__init__(parent, title='Campaign objectives')

    def body(self, frame):
        policy = self.campaign.get('victory', {})
        self.defender = tk.StringVar(master=frame, value=policy.get('time_limit')
                                     if policy.get('time_limit') in ('nato', 'pact') else 'pact')
        ttk.Label(frame, text='Defender (wins at the turn limit)').grid(row=0, column=0, sticky='w', padx=6, pady=6)
        sides = ttk.Frame(frame)
        sides.grid(row=0, column=1, sticky='w')
        for side in ('nato', 'pact'):
            ttk.Radiobutton(sides, text=side.upper(), variable=self.defender,
                            value=side).pack(side='left', padx=6)
        self.targets = {}
        self.target_choices = {}
        for row, (side, owner) in enumerate((('pact', 'nato'), ('nato', 'pact')), start=1):
            choices = {f'{flag["name"]["en"]} [{flag["id"]}]': flag['id']
                       for flag in self.map_data.get('flags', []) if flag.get('initial_owner') == owner}
            self.target_choices[side] = choices
            selected = next((label for label, identifier in choices.items()
                             if identifier == policy.get(side + '_capture')), next(iter(choices), ''))
            variable = tk.StringVar(master=frame, value=selected)
            self.targets[side] = variable
            ttk.Label(frame, text=f'{side.upper()} capture objective ({owner.upper()} owned)').grid(
                row=row, column=0, sticky='w', padx=6, pady=6)
            ttk.Combobox(frame, textvariable=variable, values=list(choices), state='readonly',
                         width=42).grid(row=row, column=1, sticky='ew', padx=6)
        self.turns = tk.StringVar(master=frame, value=str(self.campaign.get('turns', 20)))
        self.score = tk.StringVar(master=frame, value=str(self.campaign.get('score_to_win', 170)))
        for row, caption, variable in ((3, 'Turns', self.turns), (4, 'Score to win', self.score)):
            ttk.Label(frame, text=caption).grid(row=row, column=0, sticky='w', padx=6, pady=6)
            ttk.Entry(frame, textvariable=variable, width=12).grid(row=row, column=1, sticky='w', padx=6)

    def validate(self):
        try:
            settings = {'defender': self.defender.get(), 'turns': int(self.turns.get()),
                        'score_to_win': int(self.score.get())}
            for side, variable in self.targets.items():
                settings[side + '_capture'] = self.target_choices[side].get(variable.get())
            configure_objectives(self.campaign, self.map_data, settings)
        except (ValueError, TypeError) as error:
            messagebox.showerror('Invalid campaign objectives', str(error), parent=self)
            return False
        self.settings = settings
        return True

    def apply(self):
        self.result = self.settings


class TerrainEditor:
    def __init__(self, root):
        self.root = root
        self.project = None
        self.surface = None
        self.selection = set()
        self.drag_position = None
        self.drag_seen = set()
        self.zoom = 1.0
        self.dirty = False
        self.form_dirty = False
        self.loading_form = False
        self.revision = 0
        self.busy = False
        self.campaign_folder = None
        self.exporting_campaign = False
        self.export_snapshot = None
        self.selected_unit = None
        self.unit_list_rows = {'invalid': [], 'valid': []}
        self.active_layer = 'influence'
        self.results = queue.Queue()
        root.title('Terrain editor')
        root.geometry('1240x860')
        root.minsize(900, 650)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.layer = tk.StringVar(value=self.active_layer)
        self.layer_visibility = {layer: tk.BooleanVar(value=True) for layer in EDITOR_LAYERS}
        self.side = tk.StringVar(value='none')
        self.capture = tk.StringVar(value='20')
        self.hold = tk.StringVar(value='2')
        self.text = tk.StringVar()
        self.terrain = tk.StringVar(value='StrategicPlain')
        self.status = tk.StringVar(value='Open an imported terrain folder to begin.')
        self.selection_text = tk.StringVar(value='No cell selected')
        self.folder_text = tk.StringVar(value='No terrain folder open')
        self.campaign_text = tk.StringVar(value='No campaign loaded')
        self.unit_text = tk.StringVar(value='Select a unit from a placement list.')
        self.geometry_text = tk.StringVar()
        self.tiles_x = tk.StringVar(value='2')
        self.tiles_y = tk.StringVar(value='2')
        self._build()
        for variable in (self.capture, self.hold, self.text):
            variable.trace_add('write', self._form_changed)

    def _build(self):
        toolbar = ttk.Frame(self.root, padding=8)
        toolbar.pack(fill='x')
        self.open_button = ttk.Button(toolbar, text='Open terrain folder…', command=self.open_folder)
        self.open_button.pack(side='left')
        self.load_campaign_button = ttk.Button(toolbar, text='Load campaign…', command=self.load_campaign)
        self.load_campaign_button.pack(side='left', padx=(8, 0))
        self.export_button = ttk.Button(toolbar, text='Export', command=self.export, state='disabled')
        self.export_button.pack(side='left', padx=8)
        self.campaign_button = ttk.Button(toolbar, text='Export to campaign…',
                                         command=self.export_to_campaign, state='disabled')
        self.campaign_button.pack(side='left', padx=(0, 8))
        for text, callback in (('−', lambda: self.set_zoom(self.zoom / 1.4)),
                               ('Fit', self.fit), ('+', lambda: self.set_zoom(self.zoom * 1.4))):
            ttk.Button(toolbar, text=text, width=4, command=callback).pack(side='left', padx=2)
        self.zoom_label = ttk.Label(toolbar, text='')
        self.zoom_label.pack(side='left', padx=8)
        ttk.Label(self.root, textvariable=self.folder_text, padding=(8, 0)).pack(anchor='w')
        ttk.Label(self.root, textvariable=self.campaign_text, padding=(8, 0)).pack(anchor='w')
        body = ttk.Frame(self.root, padding=8)
        body.pack(fill='both', expand=True)
        sidebar_host = ttk.Frame(body)
        sidebar_host.pack(side='left', fill='y', padx=(0, 10))
        sidebar_canvas = tk.Canvas(sidebar_host, width=275, highlightthickness=0)
        sidebar_canvas.pack(side='left', fill='y')
        sidebar_scroll = ttk.Scrollbar(sidebar_host, orient='vertical', command=sidebar_canvas.yview)
        sidebar_scroll.pack(side='left', fill='y')
        sidebar_canvas.configure(yscrollcommand=sidebar_scroll.set)
        sidebar = ttk.Frame(sidebar_canvas, width=275)
        sidebar_canvas.create_window(0, 0, anchor='nw', window=sidebar, width=275)
        sidebar.bind('<Configure>', lambda _event: sidebar_canvas.configure(
            scrollregion=sidebar_canvas.bbox('all')))
        layers = ttk.LabelFrame(sidebar, text='Active layer', padding=8)
        layers.pack(fill='x')
        for layer in EDITOR_LAYERS:
            row = ttk.Frame(layers)
            row.pack(fill='x', pady=1)
            ttk.Checkbutton(row, variable=self.layer_visibility[layer],
                            command=self.redraw, takefocus=True).pack(side='left')
            ttk.Radiobutton(row, text=layer, variable=self.layer, value=layer,
                            command=self.switch_layer).pack(side='left')
        ttk.Label(layers, text='Checkbox: show layer', wraplength=240).pack(anchor='w')
        self.unit_lists = {}
        for kind, caption in (('invalid', 'Invalid placement'), ('valid', 'Valid placement')):
            frame = ttk.LabelFrame(sidebar, text=caption, padding=4)
            frame.pack(fill='x', pady=(8, 0))
            frame.columnconfigure(0, weight=1)
            listing = tk.Listbox(frame, height=5, width=29, exportselection=False)
            listing.grid(row=0, column=0, sticky='nsew')
            scroll = ttk.Scrollbar(frame, orient='vertical', command=listing.yview)
            scroll.grid(row=0, column=1, sticky='ns')
            horizontal = ttk.Scrollbar(frame, orient='horizontal', command=listing.xview)
            horizontal.grid(row=1, column=0, sticky='ew')
            listing.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
            listing.bind('<<ListboxSelect>>', lambda _event, value=kind: self.select_unit(value))
            self.unit_lists[kind] = listing
        ttk.Label(sidebar, textvariable=self.selection_text, wraplength=260,
                  padding=(0, 10)).pack(fill='x')
        self.controls = ttk.LabelFrame(sidebar, text='Edit selected cell', padding=8)
        self.controls.pack(fill='x')
        self.forms = {}
        for layer in EDITOR_LAYERS:
            frame = ttk.Frame(self.controls)
            self.forms[layer] = frame
            if layer in ('influence', 'flags'):
                for side, caption in (('pact', 'Pact'), ('nato', 'NATO'), ('none', 'None (remove)')):
                    ttk.Radiobutton(frame, text=caption, variable=self.side, value=side,
                                    command=self.apply_form).pack(anchor='w', pady=2)
                if layer == 'influence':
                    ttk.Label(frame, text='Influence value: 0.3').pack(anchor='w', pady=8)
                else:
                    ttk.Label(frame, text='Name').pack(anchor='w', pady=(8, 0))
                    entry = ttk.Entry(frame, textvariable=self.text)
                    entry.pack(fill='x')
                    entry.bind('<Return>', self.apply_form)
                    for caption, variable in (('Capture score', self.capture), ('Hold score', self.hold)):
                        ttk.Label(frame, text=caption).pack(anchor='w', pady=(8, 0))
                        entry = ttk.Entry(frame, textvariable=variable, width=12)
                        entry.pack(anchor='w')
                        entry.bind('<Return>', self.apply_form)
            elif layer in ('labels', 'waypoints'):
                ttk.Label(frame, text='Label text' if layer == 'labels' else 'Waypoint name (snake_case)').pack(anchor='w')
                entry = ttk.Entry(frame, textvariable=self.text)
                entry.pack(fill='x', pady=6)
                entry.bind('<Return>', self.apply_form)
                ttk.Label(frame, text='Empty text removes the entry.', wraplength=240).pack(anchor='w')
            elif layer == 'strategic_grid':
                box = ttk.Combobox(frame, textvariable=self.terrain,
                                   values=list(TERRAIN_COLORS), state='readonly', width=24)
                box.pack(fill='x', pady=4)
                box.bind('<<ComboboxSelected>>', self.apply_form)
            elif layer in UNIT_LAYERS:
                ttk.Label(frame, textvariable=self.unit_text, wraplength=240).pack(anchor='w')
                ttk.Label(frame, text='Select a unit, then click a grid to move it.\n'
                          'Export to campaign saves its position.', wraplength=240).pack(anchor='w', pady=6)
            else:
                for caption, road in (('Road', True), ('No road', False)):
                    ttk.Button(frame, text=caption,
                               command=lambda value=road: self.set_road(value)).pack(fill='x', pady=3)
            if layer not in ('road', *UNIT_LAYERS):
                ttk.Button(frame, text='Apply to selection', command=self.apply_form).pack(fill='x', pady=(10, 0))
        self.forms[self.active_layer].pack(fill='x')
        self.legend = ttk.Frame(sidebar, padding=(0, 10))
        self.legend.pack(fill='x')
        self.update_legend()
        ttk.Label(sidebar, text='Click: select one cell\nCtrl + click: toggle a cell\n'
                  'Ctrl + drag: add crossed cells\nBulk edits: terrain/road only\n'
                  'Middle drag: pan · Wheel: scroll\nShift + wheel: scroll horizontally\n'
                  'Ctrl + wheel: zoom\n\nText/scores: Apply or Enter. Pending edits\n'
                  'also apply on cell/layer changes or export.', wraplength=265).pack(anchor='w')
        geometry = ttk.LabelFrame(sidebar, text='World render tiles', padding=8)
        geometry.pack(fill='x', pady=(12, 0))
        ttk.Label(geometry, textvariable=self.geometry_text, wraplength=240).pack(anchor='w')
        fields = ttk.Frame(geometry)
        fields.pack(fill='x', pady=4)
        self.geometry_widgets = []
        for variable in (self.tiles_x, self.tiles_y):
            widget = ttk.Spinbox(fields, from_=1, to=32, textvariable=variable, width=5)
            widget.pack(side='left', padx=(0, 8))
            self.geometry_widgets.append(widget)
        button = ttk.Button(geometry, text='Set width × height', command=self.set_geometry)
        button.pack(fill='x')
        self.geometry_widgets.append(button)
        view = ttk.Frame(body)
        view.pack(side='left', fill='both', expand=True)
        view.rowconfigure(0, weight=1)
        view.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(view, background='#25292e', highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        horizontal = ttk.Scrollbar(view, orient='horizontal', command=self.canvas.xview)
        horizontal.grid(row=1, column=0, sticky='ew')
        vertical = ttk.Scrollbar(view, orient='vertical', command=self.canvas.yview)
        vertical.grid(row=0, column=1, sticky='ns')
        self.canvas.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        self.canvas.bind('<Button-1>', self.click)
        self.canvas.bind('<B1-Motion>', self.drag)
        self.canvas.bind('<ButtonRelease-1>', self.release)
        self.canvas.bind('<ButtonPress-2>', lambda e: self.canvas.scan_mark(e.x, e.y))
        self.canvas.bind('<B2-Motion>', lambda e: self.canvas.scan_dragto(e.x, e.y, gain=1))
        self.canvas.bind('<MouseWheel>', self.wheel)
        self.canvas.bind('<Button-4>', self.wheel)
        self.canvas.bind('<Button-5>', self.wheel)
        ttk.Label(self.root, textvariable=self.status, padding=8, wraplength=1180).pack(fill='x')

    def _form_changed(self, *_):
        if (not self.loading_form and self.project and self.selection
                and self.active_layer not in UNIT_LAYERS):
            self.form_dirty = True

    def _changed(self):
        self.dirty = True
        self.revision += 1

    def _confirm_discard(self):
        return not (self.dirty or self.form_dirty) or messagebox.askyesno(
            'Unexported edits', 'Discard edits made since your last export?', parent=self.root)

    def close(self):
        if self.busy:
            messagebox.showinfo('Export in progress', 'Please wait for export to finish.', parent=self.root)
        elif self._confirm_discard():
            self.root.destroy()

    def open_folder(self, folder=None):
        if self.busy or not self._confirm_discard():
            return
        folder = folder or filedialog.askdirectory(title='Open terrain folder', parent=self.root)
        if not folder:
            return
        try:
            project = TerrainProject.open(folder)
            with Image.open(project.asset_path(project.world['surface']['file'])) as opened:
                surface = opened.convert('RGB')
        except (OSError, ValueError, KeyError, TypeError) as error:
            messagebox.showerror('Cannot open terrain', str(error), parent=self.root)
            return
        self.project, self.surface = project, surface
        self.campaign_folder = None
        self.selected_unit = None
        self.campaign_text.set('No campaign loaded')
        self.unit_text.set('Select a unit from a placement list.')
        self.refresh_units()
        self.selection.clear()
        self.drag_position = None
        self.drag_seen.clear()
        self.dirty = self.form_dirty = False
        self.revision = 0
        self.folder_text.set(str(project.folder))
        self.root.title(f'Terrain editor — {project.folder.name}')
        self.export_button.configure(state='normal')
        self.campaign_button.configure(state='normal')
        cases = project.world['render_cases']
        self.tiles_x.set(str(cases['width']))
        self.tiles_y.set(str(cases['height']))
        self.geometry_text.set(f'{project.grid.width} × {project.grid.height} editing cells\n'
                               '655,360 native units per render tile')
        for widget in self.geometry_widgets:
            widget.configure(state='disabled' if project.source_pair else 'normal')
        self.load_form()
        source = ' + '.join(path.name for path in project.source_pair) if project.source_pair else 'imported cells'
        self.status.set(f'Opened {source}. Export regenerates all scenery from the current terrain/roads.')
        self.root.update_idletasks()
        self.fit()

    def load_campaign(self, folder=None):
        if self.busy:
            return
        folder = folder or filedialog.askdirectory(title='Load campaign', parent=self.root,
            initialdir=str(self.campaign_folder or Path(__file__).resolve().parents[1] / 'campaigns'))
        if not folder:
            return
        try:
            units = CampaignUnits(folder)
        except (OSError, ValueError, KeyError, TypeError) as error:
            messagebox.showerror('Cannot load campaign', str(error), parent=self.root)
            return
        if not self.project:
            self.open_folder(folder)
            if not self.project:
                return
        if self.project.campaign_units and self.project.campaign_units.dirty:
            if not messagebox.askyesno('Unexported unit moves',
                    'Discard unit moves and load this campaign?', parent=self.root):
                return
        self.project.campaign_units = units
        self.campaign_folder = units.folder
        self.selected_unit = None
        self.unit_text.set('Select a unit from a placement list.')
        self.campaign_text.set(f'Campaign: {units.folder}')
        self.refresh_units()
        self.redraw()
        self.status.set(f'Loaded {len(units.units)} campaign placements. Select a unit, then click a grid to move it.')

    def refresh_units(self):
        units = self.project.campaign_units if self.project else None
        for listing in self.unit_lists.values():
            listing.delete(0, 'end')
        self.unit_list_rows = {'invalid': [], 'valid': []}
        if not units:
            return
        unit_layer = 'aviation' if self.active_layer == 'airfields' else self.active_layer
        for key, placement in units.placements(self.project).items():
            if unit_layer in ('army', 'aviation') and key[0] != unit_layer:
                continue
            kind = 'invalid' if placement['reasons'] else 'valid'
            row = units.units[key]
            label = f'{key[0]} · {row["side"]} · {row.get("battalion", key[1])}'
            if placement['reasons']:
                label += ' — ' + ', '.join(placement['reasons'])
            self.unit_list_rows[kind].append(key)
            self.unit_lists[kind].insert('end', label)
            if key == self.selected_unit:
                index = len(self.unit_list_rows[kind]) - 1
                self.unit_lists[kind].selection_set(index)
                self.unit_lists[kind].see(index)

    def select_unit(self, kind):
        selected = self.unit_lists[kind].curselection()
        if not selected or not self.project or not self.project.campaign_units:
            return
        key = self.unit_list_rows[kind][selected[0]]
        self.layer.set(key[0])
        self.switch_layer()
        if self.active_layer != key[0]:
            return
        self.describe_unit(key)
        placement = self.project.campaign_units.placements(self.project)[key]
        cell = placement['cell']
        self.selection = {cell} if cell is not None else set()
        self.load_form()
        self.refresh_units()
        if kind == 'valid':
            self.center_cell(cell)
        self.status.set('Click a grid to move the selected unit.' +
                        (' ' + ', '.join(placement['reasons']) if placement['reasons'] else ''))

    def center_cell(self, cell):
        x, y = self.project.grid.cell_center(*cell)
        left, top, right, bottom = self.project.world['bounds']
        self.root.update_idletasks()
        px = (x - left) / (right - left) * self.display_size[0]
        py = (y - top) / (bottom - top) * self.display_size[1]
        self.canvas.xview_moveto(max(0, (px - self.canvas.winfo_width() / 2) / self.display_size[0]))
        self.canvas.yview_moveto(max(0, (py - self.canvas.winfo_height() / 2) / self.display_size[1]))

    def move_unit(self, cell):
        units = self.project.campaign_units
        unit_layer = 'aviation' if self.active_layer == 'airfields' else self.active_layer
        occupants = [key for key, row in units.units.items()
                     if key[0] == unit_layer and self.project.cell_at(*row['position']) == cell] if units else []
        if occupants:
            self.describe_unit(self.selected_unit if self.selected_unit in occupants else occupants[0])
            self.selection = {cell}
            self.load_form()
            self.refresh_units()
            return
        if not units or not self.selected_unit or self.selected_unit[0] != unit_layer:
            self.status.set('Select a unit from a placement list first.')
            return
        try:
            changed = units.move(self.selected_unit, cell, self.project)
        except ValueError as error:
            messagebox.showerror('Cannot move unit', str(error), parent=self.root)
            return
        if changed:
            self._changed()
        self.selection = {cell}
        self.load_form()
        self.redraw()
        self.status.set('Updated unit position. Export to campaign saves the move.')

    def describe_unit(self, key):
        self.selected_unit = key
        units = self.project.campaign_units
        row = units.units[key]
        name = row.get('battalion', row.get('name', {}).get('en', key[1]))
        description = f'{key[0]}: {name} ({row["side"]})\nID: {key[1]}'
        if key[0] == 'aviation':
            wings = units.assigned_wings(key[1])
            description += '\nAssigned wings:\n' + ('\n'.join(wings) if wings else 'None')
        self.unit_text.set(description)
        self.status.set(description.replace('\n', ' · '))

    def update_legend(self):
        for child in self.legend.winfo_children():
            child.destroy()
        markers = {'road': '+ centered (black)', 'labels': 'L bottom left (black)',
                   'waypoints': 'W top left (white)', 'flags': 'F bottom right (owner color)',
                   'aviation': 'A top centre (faction color on white)',
                   'army': 'U top centre (faction color on white)',
                   'airfields': 'AF bottom centre (faction color on white)'}
        if self.active_layer in markers:
            ttk.Label(self.legend, text=markers[self.active_layer]).pack(anchor='w')
            if self.active_layer != 'flags':
                return
        colors = (TERRAIN_COLORS if self.active_layer == 'strategic_grid' else SIDE_COLORS
                  if self.active_layer in ('influence', 'flags') else {'Present': '#383838'})
        for name, color in colors.items():
            row = ttk.Frame(self.legend)
            row.pack(anchor='w')
            tk.Label(row, background=color, width=2).pack(side='left', padx=(0, 5))
            ttk.Label(row, text=name).pack(side='left')

    def switch_layer(self):
        if self.form_dirty and not self.apply_form():
            self.layer.set(self.active_layer)
            return
        self.forms[self.active_layer].pack_forget()
        self.active_layer = self.layer.get()
        unit_layer = 'aviation' if self.active_layer == 'airfields' else self.active_layer
        if self.selected_unit and self.selected_unit[0] != unit_layer:
            self.selected_unit = None
            self.unit_text.set('Select a unit from a placement list.')
        self.forms[self.active_layer].pack(fill='x')
        self.drag_position = None
        self.drag_seen.clear()
        self.update_legend()
        self.load_form()
        self.redraw()

    def load_form(self):
        self.loading_form = True
        try:
            single_cell_required = self.active_layer in ENTRY_KEYS and len(self.selection) > 1
            for widget in self.forms[self.active_layer].winfo_children():
                widget.state(['disabled'] if single_cell_required else ['!disabled'])
            self.side.set('none')
            self.capture.set('20')
            self.hold.set('2')
            self.text.set('')
            if not self.selection:
                self.selection_text.set('No cell selected')
                return
            cell = min(self.selection)
            if len(self.selection) == 1:
                x, y = self.project.grid.cell_center(*cell)
                self.selection_text.set(f'Row {cell[0]}, column {cell[1]}\nNative centre: {x:.1f}, {y:.1f}')
            else:
                self.selection_text.set(f'{len(self.selection)} cells selected')
                if self.active_layer in ENTRY_KEYS:
                    self.selection_text.set(f'{len(self.selection)} cells selected\n'
                                            'Select one cell to edit this layer.')
                    return
            self.terrain.set(self.project.cells[cell]['terrain'])
            if self.active_layer in ENTRY_KEYS:
                entries = self.project.entries_at(self.active_layer, cell)
                if entries:
                    entry = entries[0]
                    self.side.set(entry.get('side', entry.get('initial_owner')) or 'none')
                    self.capture.set(str(entry.get('capture_score', 20)))
                    self.hold.set(str(entry.get('hold_score', 2)))
                    self.text.set(entry.get('text', {}).get('en', '') if self.active_layer == 'labels'
                                  else entry.get('name', {}).get('en', '') if self.active_layer == 'flags'
                                  else entry.get('id', ''))
                    if len(entries) > 1:
                        self.status.set('Multiple entries occupy this cell; applying replaces them with one entry.')
        finally:
            self.loading_form = False
            self.form_dirty = False
            self.draw_selection()

    def apply_form(self, _event=None):
        if self.active_layer in UNIT_LAYERS:
            return False
        if not self.project or not self.selection:
            self.status.set('Select a cell first.')
            return False
        try:
            options = {'side': self.side.get(), 'text': self.text.get(), 'terrain': self.terrain.get()}
            if self.active_layer == 'flags':
                options.update(capture_score=int(self.capture.get()), hold_score=int(self.hold.get()))
            self.project.apply(self.active_layer, self.selection, **options)
        except (ValueError, TypeError) as error:
            messagebox.showerror('Cannot apply edit', str(error), parent=self.root)
            return False
        self.form_dirty = False
        self._changed()
        self.status.set(f'Applied {self.active_layer} to {len(self.selection)} cell(s).')
        self.redraw()
        return True

    def set_road(self, value):
        if not self.project:
            return
        try:
            self.project.apply('road', self.selection, road=value)
        except ValueError as error:
            messagebox.showerror('Cannot apply edit', str(error), parent=self.root)
            return
        self._changed()
        self.status.set(f'Set {"road" if value else "no road"} on {len(self.selection)} cell(s).')
        self.redraw()

    def set_geometry(self):
        if not self.project or self.busy:
            return
        if self.form_dirty and not self.apply_form():
            return
        try:
            self.project.set_render_cases(int(self.tiles_x.get()), int(self.tiles_y.get()))
        except ValueError as error:
            messagebox.showerror('Cannot set geometry', str(error), parent=self.root)
            return
        self._changed()
        self.load_form()
        self.redraw()
        self.status.set('Updated world extent and rescaled placements with the full imported grid.')

    def cursor_position(self, event):
        px, py = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        left, top, right, bottom = self.project.world['bounds']
        return (left + px / self.display_size[0] * (right - left),
                top + py / self.display_size[1] * (bottom - top))

    def click(self, event):
        self.drag_position = None
        self.drag_seen.clear()
        if not self.project:
            return
        position = self.cursor_position(event)
        cell = self.project.cell_at(*position)
        if cell is None or self.form_dirty and not self.apply_form():
            return
        if self.active_layer in UNIT_LAYERS and not event.state & 0x4:
            self.move_unit(cell)
            return
        if event.state & 0x4:
            self.selection.symmetric_difference_update({cell})
            self.drag_position = position
            self.drag_seen.add(cell)
        else:
            self.selection = {cell}
        self.load_form()

    def drag(self, event):
        if self.drag_position is None:
            return
        position = self.cursor_position(event)
        crossed = cells_on_segment(self.project, self.drag_position, position) - self.drag_seen
        self.drag_position = position
        self.drag_seen.update(crossed)
        if crossed:
            self.selection.update(self.drag_seen)
            self.load_form()

    def release(self, event):
        self.drag(event)
        self.drag_position = None
        self.drag_seen.clear()

    def fit(self):
        if self.surface:
            self.set_zoom(min(max(100, self.canvas.winfo_width() - 4) / self.surface.width,
                              max(100, self.canvas.winfo_height() - 4) / self.surface.height))

    def set_zoom(self, zoom):
        if not self.surface:
            return
        # Bound bitmap memory while allowing a 4096 px imported surface at full detail.
        self.zoom = min(4096 / max(self.surface.size), max(0.02, zoom))
        self.redraw()
        self.zoom_label.configure(text=f'{self.zoom:.0%}')

    def wheel(self, event):
        direction = -1 if getattr(event, 'num', None) == 4 or getattr(event, 'delta', 0) > 0 else 1
        if event.state & 0x4:
            self.set_zoom(self.zoom * (1.2 if direction < 0 else 1 / 1.2))
        elif event.state & 0x1:
            self.canvas.xview_scroll(direction * 3, 'units')
        else:
            self.canvas.yview_scroll(direction * 3, 'units')
        return 'break'

    def redraw(self):
        if not self.project:
            return
        self.refresh_units()
        self.display_size = tuple(max(1, round(axis * self.zoom)) for axis in self.surface.size)
        visible_layers = {layer for layer, visible in self.layer_visibility.items() if visible.get()}
        rendered = render_map(self.project, self.surface, visible_layers, self.display_size)
        self.photo = ImageTk.PhotoImage(rendered, master=self.root)
        self.canvas.delete('map')
        self.canvas.create_image(0, 0, anchor='nw', image=self.photo, tags='map')
        self.canvas.tag_lower('map')
        self.canvas.configure(scrollregion=(0, 0, *self.display_size))
        self.draw_selection()

    def draw_selection(self):
        self.canvas.delete('selection')
        if not self.project or not hasattr(self, 'display_size'):
            return
        left, top, right, bottom = self.project.world['bounds']
        scale_x = self.display_size[0] / (right - left)
        scale_y = self.display_size[1] / (bottom - top)
        for cell in sorted(self.selection):
            x1, y1, x2, y2 = self.project.grid.cell_bounds(*cell)
            coordinates = ((x1 - left) * scale_x, (y1 - top) * scale_y,
                           (x2 - left) * scale_x, (y2 - top) * scale_y)
            self.canvas.create_rectangle(*coordinates, outline='white', width=4, tags='selection')
            self.canvas.create_rectangle(*coordinates, outline='#ff6d00', width=2, tags='selection')

    def export(self):
        if not self.project or self.busy or self.form_dirty and not self.apply_form():
            return
        self._start_export()

    def export_to_campaign(self, folder=None):
        if not self.project or self.busy or self.form_dirty and not self.apply_form():
            return
        folder = folder or (self.project.campaign_units.folder if self.project.campaign_units else None)
        folder = folder or filedialog.askdirectory(
            title='Choose an existing campaign to update', parent=self.root,
            initialdir=str(self.campaign_folder or Path(__file__).resolve().parents[1] / 'campaigns'))
        if not folder:
            return
        self.campaign_folder = Path(folder)
        try:
            objectives = self.prompt_campaign_objectives(self.campaign_folder)
        except (OSError, ValueError) as error:
            messagebox.showerror('Cannot export campaign', str(error), parent=self.root)
            return
        if objectives is not None:
            self._start_export(self.campaign_folder, objectives)

    def prompt_campaign_objectives(self, folder):
        campaign, map_data = campaign_objective_context(self.project, folder)
        owners = {flag.get('initial_owner') for flag in map_data.get('flags', [])}
        if not {'nato', 'pact'} <= owners:
            raise ValueError('Campaign export needs at least one NATO-owned and one Pact-owned flag. '
                             'Place or edit flags before exporting.')
        return CampaignObjectivesDialog(self.root, campaign, map_data).result

    def _start_export(self, campaign_folder=None, objectives=None):
        snapshot = copy.deepcopy(self.project)
        self.export_snapshot = snapshot
        revision = self.revision
        self.busy = True
        self.exporting_campaign = campaign_folder is not None
        self.export_button.configure(state='disabled')
        self.campaign_button.configure(state='disabled')
        self.open_button.configure(state='disabled')
        self.load_campaign_button.configure(state='disabled')
        self.status.set('Exporting campaign terrain… You can continue editing.' if self.exporting_campaign else
                        'Generating scenery and writing YAML… You can continue editing.')

        def worker():
            try:
                result = (snapshot.export_to_campaign(campaign_folder, objectives=objectives)
                          if campaign_folder else snapshot.export())
                self.results.put((revision, result, None))
            except Exception as error:
                self.results.put((revision, None, error))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, self.poll_export)

    def poll_export(self):
        try:
            revision, result, error = self.results.get_nowait()
        except queue.Empty:
            self.root.after(100, self.poll_export)
            return
        self.busy = False
        self.export_button.configure(state='normal')
        self.campaign_button.configure(state='normal')
        self.open_button.configure(state='normal')
        self.load_campaign_button.configure(state='normal')
        if error:
            self.status.set('Export failed; your edits remain available.')
            messagebox.showerror('Export failed', str(error), parent=self.root)
        else:
            units = self.project.campaign_units
            if self.exporting_campaign and units and self.export_snapshot.campaign_units:
                saved = self.export_snapshot.campaign_units
                units.accept_export(saved, saved.originals)
            if revision == self.revision:
                self.dirty = bool(units and units.dirty)
            if self.exporting_campaign:
                review = result['placement_review']
                self.status.set(f'Exported campaign terrain to {self.campaign_folder}. '
                                f'{len(review)} placements need review.' if review else
                                f'Exported campaign terrain to {self.campaign_folder}.')
                text = (f'{self.campaign_folder}\n\nTerrain images, map, world, profile and campaign objectives updated.\n'
                        f'{result["scenery_objects"]:,} scenery objects\n'
                        'Details: terrain-export.json')
                if result['backup_directory']:
                    text += '\nPrevious files: ' + result['backup_directory']
                if review:
                    messagebox.showwarning('Campaign exported — review placements',
                        text + f'\n\nReview {len(review)} existing placements against the new terrain. '
                        'See terrain-export.json for details.', parent=self.root)
                else:
                    messagebox.showinfo('Campaign export complete', text, parent=self.root)
                return
            paths, count = result
            names = ' + '.join(path.name for path in paths)
            self.status.set(f'Exported {names} with {count:,} scenery objects to {self.project.folder}')
            if units and units.dirty:
                self.status.set(self.status.get() + '. Unit moves remain unsaved; use Export to campaign.')
            messagebox.showinfo('Export complete', f'{names}\n{count:,} scenery objects\n\n{self.project.folder}',
                                parent=self.root)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', nargs='?', help='Imported terrain folder (otherwise use Open)')
    arguments = parser.parse_args(argv)
    try:
        root = tk.Tk()
    except tk.TclError as error:
        print(f'Cannot start Tkinter: {error}\nRun with desktop Python and Tk support.', file=sys.stderr)
        return 1
    app = TerrainEditor(root)
    if arguments.folder:
        root.after_idle(lambda: app.open_folder(arguments.folder))
    root.mainloop()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
