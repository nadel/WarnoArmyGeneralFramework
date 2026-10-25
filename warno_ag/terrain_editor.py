"""Small Tkinter editor for imported terrain folders. No game installation needed."""
from __future__ import annotations

import argparse
import copy
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageColor, ImageDraw, ImageTk

from .terrain_project import ENTRY_KEYS, LAYERS, SIDE_COLORS, TERRAIN_COLORS, TerrainProject


def render_map(project, surface, layer, size):
    """Composite exactly one layer; selection is drawn separately by the canvas."""
    image = surface.resize(size, Image.Resampling.LANCZOS).convert('RGBA')
    overlay = Image.new('RGBA', size)
    draw = ImageDraw.Draw(overlay)
    left, top, right, bottom = project.world['bounds']
    scale_x, scale_y = size[0] / (right - left), size[1] / (bottom - top)

    def pixels(bounds):
        x1, y1, x2, y2 = bounds
        return ((x1 - left) * scale_x, (y1 - top) * scale_y,
                (x2 - left) * scale_x, (y2 - top) * scale_y)

    for cell in project.cells:
        color = project.color(layer, cell)
        if color:
            draw.rectangle(pixels(project.grid.cell_bounds(*cell)),
                           fill=(*ImageColor.getrgb(color), 110))
    image = Image.alpha_composite(image, overlay).convert('RGB')
    draw = ImageDraw.Draw(image)
    x1, y1, x2, y2 = pixels(project.grid.bounds)
    for column in range(project.grid.width + 1):
        x = x1 + (x2 - x1) * column / project.grid.width
        draw.line((x, y1, x, y2), fill='#5c6570')
    for row in range(project.grid.height + 1):
        y = y1 + (y2 - y1) * row / project.grid.height
        draw.line((x1, y, x2, y), fill='#5c6570')
    return image


class TerrainEditor:
    def __init__(self, root):
        self.root = root
        self.project = None
        self.surface = None
        self.selection = set()
        self.zoom = 1.0
        self.dirty = False
        self.form_dirty = False
        self.loading_form = False
        self.revision = 0
        self.busy = False
        self.active_layer = 'influence'
        self.results = queue.Queue()
        root.title('Terrain editor')
        root.geometry('1240x860')
        root.minsize(900, 650)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.layer = tk.StringVar(value=self.active_layer)
        self.side = tk.StringVar(value='none')
        self.capture = tk.StringVar(value='20')
        self.hold = tk.StringVar(value='2')
        self.text = tk.StringVar()
        self.terrain = tk.StringVar(value='StrategicPlain')
        self.status = tk.StringVar(value='Open an imported terrain folder to begin.')
        self.selection_text = tk.StringVar(value='No cell selected')
        self.folder_text = tk.StringVar(value='No terrain folder open')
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
        self.export_button = ttk.Button(toolbar, text='Export', command=self.export, state='disabled')
        self.export_button.pack(side='left', padx=8)
        for text, callback in (('−', lambda: self.set_zoom(self.zoom / 1.4)),
                               ('Fit', self.fit), ('+', lambda: self.set_zoom(self.zoom * 1.4))):
            ttk.Button(toolbar, text=text, width=4, command=callback).pack(side='left', padx=2)
        self.zoom_label = ttk.Label(toolbar, text='')
        self.zoom_label.pack(side='left', padx=8)
        ttk.Label(self.root, textvariable=self.folder_text, padding=(8, 0)).pack(anchor='w')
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
        for layer in LAYERS:
            ttk.Radiobutton(layers, text=layer, variable=self.layer, value=layer,
                            command=self.switch_layer).pack(anchor='w', pady=1)
        ttk.Label(sidebar, textvariable=self.selection_text, wraplength=260,
                  padding=(0, 10)).pack(fill='x')
        self.controls = ttk.LabelFrame(sidebar, text='Edit selected cell', padding=8)
        self.controls.pack(fill='x')
        self.forms = {}
        for layer in LAYERS:
            frame = ttk.Frame(self.controls)
            self.forms[layer] = frame
            if layer in ('influence', 'flags'):
                for side, caption in (('pact', 'Pact'), ('nato', 'NATO'), ('none', 'None (remove)')):
                    ttk.Radiobutton(frame, text=caption, variable=self.side, value=side,
                                    command=self.apply_form).pack(anchor='w', pady=2)
                if layer == 'influence':
                    ttk.Label(frame, text='Influence value: 0.3').pack(anchor='w', pady=8)
                else:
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
            else:
                for caption, road in (('Road', True), ('No road', False)):
                    ttk.Button(frame, text=caption,
                               command=lambda value=road: self.set_road(value)).pack(fill='x', pady=3)
            if layer != 'road':
                ttk.Button(frame, text='Apply to selection', command=self.apply_form).pack(fill='x', pady=(10, 0))
        self.forms[self.active_layer].pack(fill='x')
        self.legend = ttk.Frame(sidebar, padding=(0, 10))
        self.legend.pack(fill='x')
        self.update_legend()
        ttk.Label(sidebar, text='Click: select one cell\nCtrl + click: add cells for terrain/road\n'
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
        self.canvas.bind('<ButtonPress-2>', lambda e: self.canvas.scan_mark(e.x, e.y))
        self.canvas.bind('<B2-Motion>', lambda e: self.canvas.scan_dragto(e.x, e.y, gain=1))
        self.canvas.bind('<MouseWheel>', self.wheel)
        self.canvas.bind('<Button-4>', self.wheel)
        self.canvas.bind('<Button-5>', self.wheel)
        ttk.Label(self.root, textvariable=self.status, padding=8, wraplength=1180).pack(fill='x')

    def _form_changed(self, *_):
        if not self.loading_form and self.project and self.selection:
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
        self.selection.clear()
        self.dirty = self.form_dirty = False
        self.revision = 0
        self.folder_text.set(str(project.folder))
        self.root.title(f'Terrain editor — {project.folder.name}')
        self.export_button.configure(state='normal')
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

    def update_legend(self):
        for child in self.legend.winfo_children():
            child.destroy()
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
        self.forms[self.active_layer].pack(fill='x')
        if self.active_layer not in ('road', 'strategic_grid') and len(self.selection) > 1:
            self.selection = {min(self.selection)}
        self.update_legend()
        self.load_form()
        self.redraw()

    def load_form(self):
        self.loading_form = True
        try:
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
            self.terrain.set(self.project.cells[cell]['terrain'])
            if self.active_layer in ENTRY_KEYS:
                entries = self.project.entries_at(self.active_layer, cell)
                if entries:
                    entry = entries[0]
                    self.side.set(entry.get('side', entry.get('initial_owner')) or 'none')
                    self.capture.set(str(entry.get('capture_score', 20)))
                    self.hold.set(str(entry.get('hold_score', 2)))
                    self.text.set(entry.get('text', {}).get('en', '') if self.active_layer == 'labels'
                                  else entry.get('id', ''))
                    if len(entries) > 1:
                        self.status.set('Multiple entries occupy this cell; applying replaces them with one entry.')
        finally:
            self.loading_form = False
            self.form_dirty = False
            self.draw_selection()

    def apply_form(self, _event=None):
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

    def click(self, event):
        if not self.project:
            return
        px, py = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        if not (0 <= px < self.display_size[0] and 0 <= py < self.display_size[1]):
            return
        left, top, right, bottom = self.project.world['bounds']
        cell = self.project.cell_at(left + px / self.display_size[0] * (right - left),
                                    top + py / self.display_size[1] * (bottom - top))
        if cell is None or self.form_dirty and not self.apply_form():
            return
        if event.state & 0x4 and self.active_layer in ('strategic_grid', 'road'):
            self.selection.add(cell)
        else:
            self.selection = {cell}
        self.load_form()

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
        self.display_size = tuple(max(1, round(axis * self.zoom)) for axis in self.surface.size)
        rendered = render_map(self.project, self.surface, self.active_layer, self.display_size)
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
        snapshot = copy.deepcopy(self.project)
        revision = self.revision
        self.busy = True
        self.export_button.configure(state='disabled')
        self.open_button.configure(state='disabled')
        self.status.set('Generating scenery and writing YAML… You can continue editing.')

        def worker():
            try:
                self.results.put((revision, snapshot.export(), None))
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
        self.open_button.configure(state='normal')
        if error:
            self.status.set('Export failed; your edits remain available.')
            messagebox.showerror('Export failed', str(error), parent=self.root)
        else:
            paths, count = result
            if revision == self.revision:
                self.dirty = False
            names = ' + '.join(path.name for path in paths)
            self.status.set(f'Exported {names} with {count:,} scenery objects to {self.project.folder}')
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
