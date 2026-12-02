"""Tk desktop editor for campaign pawns and their tactical rosters."""
from __future__ import annotations

import argparse
import copy
import math
from collections import defaultdict
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import yaml

from .pawn_project import COUNTRIES, PawnProject, UnitCatalog, display_name, set_name
from .pawn import MAX_PAWN_ACTION_POINTS, STRATEGIC_ICONS, pawn_action_points


def support_from_fields(kind: str, radius_text: str) -> dict | None:
    """Convert the optional strategic support controls into authored YAML data."""
    radius_text = radius_text.strip()
    if not kind:
        if radius_text:
            raise ValueError('Choose a support kind or clear the support radius.')
        return None
    if kind not in ('artillery', 'air_defence'):
        raise ValueError('Choose artillery or air_defence for support kind.')
    try:
        radius = int(radius_text)
    except ValueError:
        try:
            radius = float(radius_text)
        except ValueError:
            raise ValueError('Support radius must be a number in AP cells.') from None
    if not 0 < radius <= 1000 or not math.isfinite(radius):
        raise ValueError('Support radius must be greater than 0 and at most 1000 AP cells.')
    return {'kind': kind, 'radius_ap': radius}


def battalion_units(project, battalion):
    """Aggregate actual units by unit and transport, most numerous first."""
    totals = defaultdict(int)
    for company in battalion['definition']['companies']:
        for platoon in company['platoons']:
            for entry in platoon['units']:
                pack = project.packs[entry['type']]
                totals[(pack['unit'], pack['transport'])] += entry['count'] * pack['number']
    return dict(sorted(totals.items(), key=lambda item: -item[1]))


def common_map_model(project, battalion):
    """Choose the most numerous roster unit that can serve as a map model."""
    totals = defaultdict(int)
    for (unit, _transport), count in battalion_units(project, battalion).items():
        if unit in project.catalog.units and (
                (project.catalog.units[unit]['category'] == 'airplane') == (project.mode(battalion) == 'air')):
            totals[unit] += count
    if not totals:
        return None
    return max(totals, key=totals.get)


class PropertiesDialog(simpledialog.Dialog):
    """Expose optional schema fields without discarding authored metadata."""
    def __init__(self, parent, value, title):
        self.value, self.result = value, None
        super().__init__(parent, title)

    def body(self, frame):
        ttk.Label(frame, text='YAML properties (organization children are edited in the tree)').pack(anchor='w')
        self.text = tk.Text(frame, width=76, height=24, undo=True)
        self.text.pack(fill='both', expand=True)
        self.text.insert('1.0', yaml.safe_dump(self.value, sort_keys=False, allow_unicode=True))
        return self.text

    def validate(self):
        try:
            result = yaml.safe_load(self.text.get('1.0', 'end'))
            if not isinstance(result, dict):
                raise ValueError('Properties must be a YAML mapping.')
            self.result = result
            return True
        except (ValueError, yaml.YAMLError) as error:
            messagebox.showerror('Invalid properties', str(error), parent=self)
            return False


class PawnEditor:
    def __init__(self, root):
        self.root, self.project, self.path = root, None, None
        self.selected_paths = ()
        self.selection_anchor = None
        self.selection_syncing = False
        self.tree_nodes = {}
        self.drag = None
        self.property_widgets = {}
        self.loading = False
        self.form_dirty = False
        self.auto_map_models = set()
        self.manual_map_models = set()
        self.last_view = ('nato', 'army')
        root.title('Pawn editor')
        root.geometry('1440x920')
        root.minsize(1080, 720)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.side = tk.StringVar(value='nato')
        self.mode = tk.StringVar(value='army')
        self.campaign_path = tk.StringVar(value=str(Path('campaigns/dcs_template').resolve()))
        self.catalog_path = tk.StringVar(value=str(Path('artifacts/catalog-warno-20261112').resolve()))
        self.status = tk.StringVar(value='Choose a campaign and catalog, then Open.')
        self.search = tk.StringVar()
        self.category = tk.StringVar()
        self.transport_search = tk.StringVar()
        self.map_model_search = tk.StringVar()
        self.only_force = tk.BooleanVar(value=False)
        self.nations = {side: {} for side in COUNTRIES}
        self.fields = {key: tk.StringVar() for key in (
            'name', 'organization', 'country', 'type', 'battle_role', 'icon', 'aircraft_role', 'visual', 'emblem',
            'support_kind', 'support_radius_ap', 'action_points',
            'airfield', 'availability', 'turn', 'event', 'choice', 'withdraw_turn', 'losses',
            'count', 'experience', 'transport')}
        self.hq = tk.BooleanVar()
        self._build()
        self._update_action_buttons()
        for key, variable in self.fields.items():
            if key not in ('count', 'experience', 'transport'):
                variable.trace_add('write', self._form_changed)
        self.fields['visual'].trace_add('write', self._visual_changed)
        for key in ('type', 'support_kind'):
            self.fields[key].trace_add('write', self._action_points_default_changed)
        self.hq.trace_add('write', self._form_changed)
        for variable in (self.search, self.category):
            variable.trace_add('write', lambda *_: self.refresh_catalog())
        self.transport_search.trace_add('write', lambda *_: self.refresh_transports())
        self.map_model_search.trace_add('write', lambda *_: self.refresh_map_models())
        self.only_force.trace_add('write', lambda *_: self.refresh_unit_lists())
        root.bind('<Control-s>', lambda _: self.save())

    def _build(self):
        top = ttk.Frame(self.root, padding=8)
        top.pack(fill='x')
        for row, (caption, variable) in enumerate((('Campaign', self.campaign_path), ('WARNO catalog', self.catalog_path))):
            ttk.Label(top, text=caption).grid(row=row, column=0, sticky='w')
            ttk.Entry(top, textvariable=variable).grid(row=row, column=1, sticky='ew', padx=8, pady=2)
            ttk.Button(top, text='Browse…', command=lambda v=variable: self.browse(v)).grid(row=row, column=2)
        top.columnconfigure(1, weight=1)
        ttk.Button(top, text='Open', command=self.open).grid(row=0, column=3, padx=8)
        ttk.Button(top, text='Save (Ctrl+S)', command=self.save).grid(row=1, column=3, padx=8)
        views = ttk.Frame(self.root, padding=(8, 0))
        views.pack(fill='x')
        for variable, values in ((self.side, ('nato', 'pact')), (self.mode, ('army', 'air'))):
            for value in values:
                ttk.Radiobutton(views, text=value.upper(), value=value, variable=variable,
                                command=self.change_view).pack(side='left', padx=6)
        ttk.Button(views, text='Check roster', command=self.check).pack(side='right')
        panes = ttk.Panedwindow(self.root, orient='horizontal')
        panes.pack(fill='both', expand=True, padx=8, pady=8)
        hierarchy = ttk.Frame(panes)
        panes.add(hierarchy, weight=2)
        self.tree = self._tree(hierarchy, (), 'Battalions / companies / platoons', selectmode='extended')
        self.tree.bind('<<TreeviewSelect>>', self.select_node)
        self.tree.bind('<Button-1>', self._tree_click)
        self.tree.bind('<B1-Motion>', lambda event: self._drag_motion(event, self.tree))
        self.tree.bind('<ButtonRelease-1>', lambda event: self._drag_release(event, self.tree))
        self.tree.tag_configure('drop-target', background='#dbeafe')
        tools = ttk.Frame(hierarchy)
        tools.pack(fill='x', pady=4)
        self.add_buttons = {}
        for label, command in (('Add battalion', lambda: self.add(0)), ('Add company', lambda: self.add(1)),
                               ('Add platoon', lambda: self.add(2))):
            button = ttk.Button(tools, text=label, command=command)
            button.pack(side='left', padx=1)
            self.add_buttons[label] = button
        tools = ttk.Frame(hierarchy)
        tools.pack(fill='x')
        self.hierarchy_buttons = {}
        for label, command in (('Rename', self.rename), ('Remove', self.remove),
                               ('Copy', self.copy), ('Paste', self.paste)):
            button = ttk.Button(tools, text=label, command=command)
            button.pack(side='left', padx=1)
            self.hierarchy_buttons[label] = button
        self.collapse_button = ttk.Button(hierarchy, text='Collapse all', command=self.collapse_all)
        self.collapse_button.pack(anchor='e', pady=(2, 0))
        editor = ttk.Frame(panes)
        panes.add(editor, weight=3)
        self.selection_label = ttk.Label(editor, text='Select a pawn', font=('TkDefaultFont', 11, 'bold'))
        self.selection_label.pack(anchor='w', pady=4)
        notebook = ttk.Notebook(editor)
        notebook.pack(fill='x')
        general, wing = (ttk.Frame(notebook, padding=6) for _ in range(2))
        self.notebook, self.wing_tab = notebook, wing
        notebook.add(general, text='Names / HQ')
        self._field(general, 0, 'Name (English)', 'name')
        self._field(general, 1, 'Organization', 'organization')
        self.hq_widget = ttk.Checkbutton(general, text='HQ company / platoon', variable=self.hq)
        self.hq_widget.grid(row=2, column=1, sticky='w')
        strategic = ttk.LabelFrame(general, text='Strategic pawn', padding=6)
        strategic.grid(row=3, column=0, columnspan=2, sticky='ew', pady=(4, 0))
        self.strategic_frame = strategic
        for row, (label, key, choices) in enumerate((
                ('Country', 'country', sum(COUNTRIES.values(), ())),
                ('Type', 'type', ('mechanized', 'helicopter', 'airplane')),
                ('Battle role', 'battle_role', ('fighter', 'ground_support', 'auxiliary_support', 'air_support')),
                ('Icon', 'icon', ('', *sorted(STRATEGIC_ICONS))),
                ('Aircraft role', 'aircraft_role', ('', 'fighter', 'bomber', 'sead')))):
            self._field(strategic, row, label, key, choices)
        ttk.Label(strategic, text='Search map models').grid(row=5, column=0, sticky='w', padx=3, pady=2)
        ttk.Entry(strategic, textvariable=self.map_model_search).grid(row=5, column=1, sticky='ew', padx=3, pady=2)
        self.visual_combo = self._field(strategic, 6, 'Map model', 'visual', ())
        self.emblem_combo = self._field(strategic, 7, 'Emblem', 'emblem', ('',))
        self.emblem_combo.configure(state='disabled')
        self.support_combo = self._field(strategic, 8, 'Support kind', 'support_kind',
                                         ('', 'artillery', 'air_defence'))
        self.support_radius_entry = self._field(strategic, 9, 'Support radius (AP)', 'support_radius_ap')
        ttk.Label(strategic,
                  text='Strategic coverage radius in 1x AP cells (auto-scaled on compile for scaled maps); tactical weapon range comes from the units.',
                  wraplength=400).grid(row=10, column=0, columnspan=2, sticky='w', padx=3, pady=(2, 4))
        self.action_points_combo = self._field(strategic, 11, 'Action points', 'action_points', ())
        self.action_points_combo.configure(state='disabled')
        for row, (label, key, choices) in enumerate((
                ('Airfield', 'airfield', ()), ('Availability', 'availability', ('turn', 'event')),
                ('Arrival turn', 'turn', None), ('Event ID', 'event', None), ('Choice (zero based)', 'choice', None),
                ('Withdrawal turn (optional)', 'withdraw_turn', None), ('Initial losses % (optional)', 'losses', None))):
            widget = self._field(wing, row, label, key, choices)
            if key == 'airfield':
                self.airfield_combo = widget
        actions = ttk.Frame(editor)
        actions.pack(fill='x', pady=5)
        self.apply_button = ttk.Button(actions, text='Apply properties', command=self.apply)
        self.apply_button.pack(side='left')
        self.advanced_button = ttk.Button(actions, text='Advanced properties…', command=self.advanced)
        self.advanced_button.pack(side='left', padx=5)
        self.roster = self._tree(editor, ('transport', 'xp', 'count', 'transport_type'),
                                 'Selected platoon units', height=7, selectmode='extended')
        for column, caption in (('transport', 'Transport'), ('xp', 'XP'), ('count', 'Units')):
            self.roster.heading(column, text=caption)
            self.roster.column(column, width=65 if column != 'transport' else 160, stretch=column == 'transport')
        self.roster.heading('transport_type', text='Transport type')
        self.roster.column('transport_type', width=160, stretch=True)
        self.roster.configure(displaycolumns=('transport', 'xp', 'count'))
        self.roster.bind('<<TreeviewSelect>>', self.select_roster)
        self.roster.bind('<ButtonPress-1>', lambda event: self._drag_press(event, self.roster))
        self.roster.bind('<B1-Motion>', lambda event: self._drag_motion(event, self.roster))
        self.roster.bind('<ButtonRelease-1>', lambda event: self._drag_release(event, self.roster))
        self.roster.tag_configure('drop-target', background='#dbeafe')
        self.remove_unit_button = ttk.Button(editor, text='Remove units [0]', command=self.remove_unit)
        self.remove_unit_button.pack(anchor='w', pady=3)
        browser = ttk.Frame(panes)
        panes.add(browser, weight=3)
        ttk.Label(browser, text='Unit catalog (English names)', font=('TkDefaultFont', 11, 'bold')).pack(anchor='w')
        filters = ttk.Frame(browser)
        filters.pack(fill='x')
        for row, (caption, variable) in enumerate((('Search', self.search), ('Category', self.category))):
            ttk.Label(filters, text=caption).grid(row=row, column=0, sticky='w')
            if row == 0:
                widget = ttk.Entry(filters, textvariable=variable)
            else:
                widget = ttk.Combobox(filters, textvariable=variable, state='readonly')
                self.category_combo = widget
            widget.grid(row=row, column=1, sticky='ew', padx=4, pady=3)
        filters.columnconfigure(1, weight=1)
        self.nation_frame = ttk.LabelFrame(browser, text='Nations', padding=3)
        self.nation_frame.pack(fill='x', pady=4)
        ttk.Checkbutton(browser, text='Only units already in the overall force',
                        variable=self.only_force).pack(anchor='w', pady=4)
        self.catalog_tree = self._tree(browser, ('category',), 'Unit', height=10)
        self.catalog_tree.heading('category', text='Category')
        self.catalog_tree.column('category', width=90, stretch=False)
        self.catalog_tree.bind('<<TreeviewSelect>>', self.select_catalog)
        self.catalog_tree.bind('<Double-1>', lambda _: self.add_unit())
        self.update_type_button = ttk.Button(browser, text='Update type [0]', command=lambda: self.update_units('type'))
        self.update_type_button.pack(anchor='w', pady=2)
        self.unit_info = tk.StringVar(value='Select a unit to see its ID and tags.')
        ttk.Label(browser, textvariable=self.unit_info, wraplength=350).pack(fill='x', pady=4)
        settings = ttk.Frame(browser)
        settings.pack(fill='x')
        ttk.Label(settings, text='Search transports').grid(row=0, column=0, sticky='w', padx=3, pady=2)
        ttk.Entry(settings, textvariable=self.transport_search).grid(row=0, column=1, sticky='ew', padx=3, pady=2)
        for row, (caption, key, choices) in enumerate((
                ('Transport', 'transport', ()), ('Experience', 'experience', ('0', '1', '2', '3')),
                ('Units', 'count', None))):
            widget = self._field(settings, row + 1, caption, key, choices)
            if key == 'transport':
                self.transport_combo = widget
            elif key == 'experience':
                self.experience_combo = widget
        self.unit_update_buttons = {}
        for row, (label, field) in enumerate((('Update transport', 'transport'),
                                              ('Update XP', 'experience'), ('Update count', 'count')), start=1):
            button = ttk.Button(settings, text=f'{label} [0]', command=lambda f=field: self.update_units(f))
            button.grid(row=row, column=2, padx=3)
            self.unit_update_buttons[field] = button
        settings.columnconfigure(1, weight=1)
        self.fields['count'].set('1')
        self.fields['experience'].set('1')
        self.add_unit_button = ttk.Button(browser, text='Add unit to selected platoon', command=self.add_unit)
        self.add_unit_button.pack(fill='x', pady=4)
        self.update_all_button = ttk.Button(browser, text='Update all [0]', command=lambda: self.update_units('all'))
        self.update_all_button.pack(fill='x')
        ttk.Label(self.root, textvariable=self.status, padding=8, wraplength=1300).pack(fill='x')

    def _tree(self, parent, columns, caption, height=15, selectmode='browse'):
        frame = ttk.Frame(parent)
        frame.pack(fill='both', expand=True)
        tree = ttk.Treeview(frame, columns=columns, selectmode=selectmode, height=height)
        tree.heading('#0', text=caption)
        tree.column('#0', width=220)
        scroll = ttk.Scrollbar(frame, orient='vertical', command=tree.yview)
        horizontal = ttk.Scrollbar(frame, orient='horizontal', command=tree.xview)
        tree.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        tree.grid(row=0, column=0, sticky='nsew')
        scroll.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        return tree

    def _field(self, frame, row, caption, key, choices=None):
        ttk.Label(frame, text=caption).grid(row=row, column=0, sticky='w', padx=3, pady=2)
        widget = (ttk.Entry(frame, textvariable=self.fields[key]) if choices is None else
                  ttk.Combobox(frame, textvariable=self.fields[key], values=choices, state='readonly'))
        widget.grid(row=row, column=1, sticky='ew', padx=3, pady=2)
        self.property_widgets[key] = widget
        frame.columnconfigure(1, weight=1)
        return widget

    def _form_changed(self, *_):
        if not self.loading and self.path is not None:
            self.form_dirty = True

    def _visual_changed(self, *_):
        if not self.loading and self.project and self.path is not None and len(self.path) == 1:
            identifier = id(self.project.node(self.path))
            self.auto_map_models.discard(identifier)
            self.manual_map_models.add(identifier)

    def _action_points_default_changed(self, *_):
        if not self.loading and self.path is not None and len(self.path) == 1:
            self._refresh_action_points()

    def _refresh_action_points(self):
        selection = self.fields['action_points']
        if self.project.mode(self.project.node(self.path)) == 'air':
            self.action_points_combo.configure(values=(), state='disabled')
            selection.set(str(pawn_action_points('airplane')))
            return
        points = pawn_action_points(self.fields['type'].get(), self.fields['support_kind'].get())
        automatic = f'Auto ({points})'
        overrides = tuple(str(value) for value in range(MAX_PAWN_ACTION_POINTS + 1))
        self.action_points_combo.configure(values=(automatic, *overrides), state='readonly')
        if not selection.get() or selection.get().startswith('Auto ('):
            selection.set(automatic)

    def _update_tabs(self):
        if self.path is not None and len(self.path) == 1:
            self.strategic_frame.grid()
        else:
            self.strategic_frame.grid_remove()
        if self.mode.get() == 'air':
            if str(self.wing_tab) not in self.notebook.tabs():
                self.notebook.add(self.wing_tab, text='Air wing')
        elif str(self.wing_tab) in self.notebook.tabs():
            self.notebook.forget(self.wing_tab)

    def _sync_auto_map_model(self, battalion):
        if id(battalion) not in self.auto_map_models:
            return
        model = common_map_model(self.project, battalion)
        if model is not None:
            definition = battalion['definition']
            if definition['strategic'].get('visual') != {'unit': model}:
                definition['strategic']['visual'] = {'unit': model}
                definition['map_model_auto'] = True

    def error(self, error):
        messagebox.showerror('Pawn editor', str(error), parent=self.root)

    def browse(self, variable):
        folder = filedialog.askdirectory(parent=self.root, initialdir=variable.get(), mustexist=True)
        if folder:
            variable.set(folder)

    def open(self):
        if not self.discard():
            return
        try:
            project = PawnProject(self.campaign_path.get(), UnitCatalog(self.catalog_path.get()))
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.error(error)
            return
        self.project, self.path, self.form_dirty = project, None, False
        self.tree_nodes = {}
        self.auto_map_models = set()
        self.manual_map_models = set()
        for battalion in project.battalions:
            preference = battalion['definition'].get('map_model_auto')
            visual = battalion['definition']['strategic'].get('visual')
            current = visual.get('unit') if isinstance(visual, dict) else visual
            choices = project.catalog.search(battalion['side'], mode=project.mode(battalion))
            default = choices[0]['id'] if choices else None
            if preference is True or preference is None and (current is None or current == default):
                self.auto_map_models.add(id(battalion))
        self.last_view = (self.side.get(), self.mode.get())
        self.category_combo.configure(values=['', *sorted({u['category'] for u in project.catalog.picker_units.values()})])
        self.refresh()
        self.status.set(f'Opened {project.folder} — {len(project.battalions)} battalions. Changes save only when you press Save.')

    @staticmethod
    def iid(path):
        return '.'.join(map(str, path))

    def _expanded_nodes(self):
        return {id(node): bool(self.tree.item(iid, 'open'))
                for iid, node in self.tree_nodes.items()
                if iid.count('.') < 2 and self.tree.exists(iid)}

    def collapse_all(self):
        if not self.project:
            return
        for iid in self.tree_nodes:
            if iid.count('.') < 2 and self.tree.exists(iid):
                self.tree.item(iid, open=False)

    def refresh(self, selected=None, expanded=None):
        selected_paths = (() if selected is None else
                          (selected,) if selected and isinstance(selected[0], int) else tuple(selected))
        if expanded is None:
            expanded = self._expanded_nodes()
        self.selection_syncing = True
        try:
            self.tree.delete(*self.tree.get_children())
            self.tree_nodes = {}
            if not self.project:
                self.selected_paths, self.path = (), None
                return
            for b, row in enumerate(self.project.battalions):
                if row['side'] != self.side.get() or self.project.mode(row) != self.mode.get():
                    continue
                parent = self.iid((b,))
                self.tree.insert('', 'end', iid=parent, text=display_name(row['definition']),
                                 open=expanded.get(id(row), True))
                self.tree_nodes[parent] = row
                for c, company in enumerate(row['definition']['companies']):
                    child = self.iid((b, c))
                    self.tree.insert(parent, 'end', iid=child, text=display_name(company),
                                     open=expanded.get(id(company), False))
                    self.tree_nodes[child] = company
                    for p, platoon in enumerate(company['platoons']):
                        self.tree.insert(child, 'end', iid=self.iid((b, c, p)), text=display_name(platoon))
            self.selected_paths = tuple(path for path in selected_paths if self.tree.exists(self.iid(path)))
            self.path = self.selected_paths[0] if len(self.selected_paths) == 1 else None
            if self.selected_paths:
                self.tree.selection_set(tuple(self.iid(path) for path in self.selected_paths))
                for path in self.selected_paths:
                    self.tree.see(self.iid(path))
            self.selection_anchor = self.selected_paths[-1] if self.selected_paths else None
        finally:
            self.selection_syncing = False
        self.load_form()
        self.refresh_nations()
        self.refresh_unit_lists()

    def change_view(self):
        if not self.apply():
            self.side.set(self.last_view[0])
            self.mode.set(self.last_view[1])
            return
        self.last_view = (self.side.get(), self.mode.get())
        self.refresh()

    def _visible_paths(self, depth):
        def visit(parent):
            for iid in self.tree.get_children(parent):
                path = tuple(map(int, iid.split('.')))
                if len(path) == depth:
                    yield path
                if self.tree.item(iid, 'open'):
                    yield from visit(iid)
        return tuple(visit(''))

    def _tree_click(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        if 'indicator' in self.tree.identify_element(event.x, event.y):
            self.tree.item(iid, open=not self.tree.item(iid, 'open'))
            return 'break'
        clicked = tuple(map(int, iid.split('.')))
        old_anchor = self.selection_anchor
        current = self.selected_paths if self.selected_paths and len(self.selected_paths[0]) == len(clicked) else ()
        if event.state & 0x1:
            visible = self._visible_paths(len(clicked))
            anchor = self.selection_anchor if self.selection_anchor in visible else clicked
            if len(anchor) != len(clicked):
                anchor = clicked
            start, end = sorted((visible.index(anchor), visible.index(clicked)))
            paths = visible[start:end + 1]
        elif event.state & 0x4:
            paths = tuple(path for path in current if path != clicked)
            if clicked not in current:
                paths += (clicked,)
            self.selection_anchor = clicked
        else:
            paths = (clicked,)
            self.selection_anchor = clicked
        if not self.apply():
            self.selection_anchor = old_anchor
            return 'break'
        self.selection_syncing = True
        try:
            self.tree.selection_set(tuple(self.iid(path) for path in paths))
            self.tree.focus(iid)
        finally:
            self.selection_syncing = False
        self.select_node()
        if event.state & 0x1:
            self.selection_anchor = anchor
        if not event.state & 0x5:
            self._drag_press(event, self.tree)
        return 'break'

    def _drag_press(self, event, widget):
        self._drag_clear()
        if widget is self.roster and (self.path is None or len(self.path) != 3):
            return
        iid = widget.identify_row(event.y)
        if not iid or (widget is self.tree and 'indicator' in widget.identify_element(event.x, event.y)):
            return
        if widget is self.roster and not iid.isdigit():
            return
        self.drag = {'widget': widget, 'source': iid, 'start': (event.x, event.y),
                     'active': False, 'target': None, 'after': False, 'tags': (),
                     'cursor': widget.cget('cursor')}

    def _drag_target(self, event, widget):
        iid = widget.identify_row(event.y)
        if not iid or iid == self.drag['source']:
            return None, False
        if widget is self.tree:
            source = tuple(map(int, self.drag['source'].split('.')))
            target = tuple(map(int, iid.split('.')))
            if len(source) != len(target) or len(source) > 1 and source[:-1] != target[:-1]:
                return None, False
        elif not iid.isdigit():
            return None, False
        bounds = widget.bbox(iid)
        return iid, bool(bounds and event.y >= bounds[1] + bounds[3] / 2)

    def _drag_motion(self, event, widget):
        if not self.drag or self.drag['widget'] is not widget:
            return
        drag = self.drag
        if not drag['active']:
            if max(abs(event.x - drag['start'][0]), abs(event.y - drag['start'][1])) < 5:
                return
            drag['active'] = True
            widget.configure(cursor='fleur')
        iid, after = self._drag_target(event, widget)
        if (iid, after) == (drag['target'], drag['after']):
            return 'break'
        if drag['target'] and widget.exists(drag['target']):
            widget.item(drag['target'], tags=drag['tags'])
        drag['target'], drag['after'] = iid, after
        if iid:
            drag['tags'] = widget.item(iid, 'tags')
            widget.item(iid, tags=(*drag['tags'], 'drop-target'))
            self.status.set(f'Drop {"after" if after else "before"} {widget.item(iid, "text")}.')
        else:
            self.status.set('Drop on another row at the same level and under the same parent.')
        return 'break'

    def _drag_clear(self):
        if not self.drag:
            return
        drag = self.drag
        widget = drag['widget']
        if drag['target'] and widget.exists(drag['target']):
            widget.item(drag['target'], tags=drag['tags'])
        widget.configure(cursor=drag['cursor'])
        self.drag = None

    def _drag_release(self, event, widget):
        if not self.drag or self.drag['widget'] is not widget:
            return
        drag = self.drag
        iid, after = self._drag_target(event, widget) if drag['active'] else (None, False)
        source = drag['source']
        self._drag_clear()
        if not iid:
            if drag['active']:
                self.status.set('Move cancelled.')
                return 'break'
            return
        if not self.apply():
            return
        try:
            if widget is self.tree:
                expanded = self._expanded_nodes()
                new_path = self.project.move(tuple(map(int, source.split('.'))),
                                             tuple(map(int, iid.split('.'))), after)
                self.refresh(new_path, expanded=expanded)
            else:
                new_path = self.project.move((*self.path, int(source)), (*self.path, int(iid)), after)
                self.load_form()
                self.roster.selection_set(str(new_path[-1]))
                self.select_roster()
            self.status.set('Order changed. Press Save to write the campaign.')
        except ValueError as error:
            self.error(error)
        return 'break'

    def select_node(self, _=None):
        if self.selection_syncing:
            return
        selection = tuple(tuple(map(int, iid.split('.'))) for iid in self.tree.selection())
        if selection and len({len(path) for path in selection}) > 1:
            depth = len(selection[0])
            selection = tuple(path for path in selection if len(path) == depth)
            self.selection_syncing = True
            try:
                self.tree.selection_set(tuple(self.iid(path) for path in selection))
            finally:
                self.selection_syncing = False
        paths = tuple(sorted(selection))
        if paths == self.selected_paths:
            return
        if not self.apply():
            self.selection_syncing = True
            try:
                self.tree.selection_set(tuple(self.iid(path) for path in self.selected_paths))
            finally:
                self.selection_syncing = False
            return
        self.selected_paths = paths
        self.path = paths[0] if len(paths) == 1 else None
        self.selection_anchor = paths[-1] if paths else None
        self.load_form()

    def _paste_parents(self):
        if not self.project or not self.project.clipboard:
            return ()
        clip = self.project.clipboard
        if (self.side.get(), self.mode.get()) != (clip['side'], clip['mode']):
            return ()
        if clip['depth'] == 1:
            return ((),)
        depth = clip['depth'] - 1
        return tuple(dict.fromkeys(path[:depth] for path in self.selected_paths if len(path) >= depth))

    def _update_action_buttons(self):
        if not hasattr(self, 'hierarchy_buttons'):
            return
        paths = self.selected_paths
        depth = len(paths[0]) if paths else 0
        count = len(paths)
        parents = self._paste_parents()
        paste_count = len(parents) * len(self.project.clipboard['rows']) if parents else 0
        for label, amount in (('Remove', count), ('Copy', count), ('Paste', paste_count)):
            self.hierarchy_buttons[label].configure(text=f'{label} [{amount}]', state='normal' if amount else 'disabled')
        self.hierarchy_buttons['Rename'].configure(state='normal' if count == 1 else 'disabled')
        self.collapse_button.configure(state='normal' if self.project else 'disabled')
        self.apply_button.configure(state='normal' if count == 1 else 'disabled')
        self.advanced_button.configure(state='normal' if count == 1 else 'disabled')
        self.add_buttons['Add battalion'].configure(state='normal' if self.project else 'disabled')
        self.add_buttons['Add company'].configure(state='normal' if depth == 1 else 'disabled')
        self.add_buttons['Add platoon'].configure(state='normal' if depth == 2 else 'disabled')
        self.add_unit_button.configure(text=f'Add unit to platoons [{count if depth == 3 else 0}]',
                                       state='normal' if depth == 3 else 'disabled')
        roster_count = len(self.roster.selection()) if self.path is not None and len(self.path) == 3 else 0
        self.remove_unit_button.configure(text=f'Remove units [{roster_count}]',
                                          state='normal' if roster_count else 'disabled')
        self.update_type_button.configure(text=f'Update type [{roster_count}]',
                                          state='normal' if roster_count else 'disabled')
        self.update_all_button.configure(text=f'Update all [{roster_count}]',
                                         state='normal' if roster_count else 'disabled')
        for field, button in self.unit_update_buttons.items():
            label = {'transport': 'Update transport', 'experience': 'Update XP', 'count': 'Update count'}[field]
            button.configure(text=f'{label} [{roster_count}]', state='normal' if roster_count else 'disabled')

    def load_form(self):
        self.loading = True
        try:
            editable = self.path is not None
            for key, widget in self.property_widgets.items():
                if key not in ('count', 'experience', 'transport'):
                    widget.configure(state=('normal' if isinstance(widget, ttk.Entry) else 'readonly')
                                     if editable else 'disabled')
            self.hq_widget.configure(state='normal' if editable else 'disabled')
            self._update_tabs()
            for key in self.fields:
                if key not in ('count', 'experience', 'transport'):
                    self.fields[key].set('')
            self.hq.set(False)
            self.roster.delete(*self.roster.get_children())
            self.roster.heading('#0', text='Selected platoon units')
            self.roster.configure(displaycolumns=('transport', 'xp', 'count'))
            self.selection_label.configure(text='Select a pawn')
            self.emblem_combo.configure(values=('', *self.project.emblem_tokens), state='disabled')
            self.support_combo.configure(state='disabled')
            self.support_radius_entry.configure(state='disabled')
            self.action_points_combo.configure(state='disabled')
            if self.path is None:
                if self.selected_paths:
                    names = {1: 'battalions', 2: 'companies', 3: 'platoons'}
                    self.selection_label.configure(text=f'{len(self.selected_paths)} {names[len(self.selected_paths[0])]} selected')
                return
            node = self.project.node(self.path)
            row = node['definition'] if len(self.path) == 1 else node
            self.selection_label.configure(text=f'{display_name(row)} [{node["id"]}]')
            self.fields['name'].set(display_name(row))
            self.hq.set(row.get('hq', False))
            if len(self.path) == 1:
                battalion = node
                self._sync_auto_map_model(battalion)
                self.support_combo.configure(state='readonly')
                self.support_radius_entry.configure(state='normal')
                emblem = row.get('formation', {}).get('emblem', '')
                choices = list(self.project.emblem_tokens)
                if emblem and emblem not in choices:
                    choices.append(emblem)
                self.emblem_combo.configure(values=('', *choices), state='readonly')
                self.fields['emblem'].set(emblem)
                self.fields['organization'].set(row.get('organization_text', {}).get('en', row.get('organization', '')))
                self.fields['country'].set(row.get('country', ''))
                strategy = row['strategic']
                for key in ('type', 'battle_role', 'icon', 'aircraft_role'):
                    self.fields[key].set(strategy.get(key, ''))
                support = strategy.get('support') or {}
                self.fields['support_kind'].set(support.get('kind', ''))
                self.fields['support_radius_ap'].set(str(support['radius_ap']) if support else '')
                points = row.get('initial_state', {}).get('action_points')
                if points is not None:
                    self.fields['action_points'].set(str(points))
                self._refresh_action_points()
                visual = strategy.get('visual')
                self.fields['visual'].set(self.project.catalog.label(visual['unit']) if isinstance(visual, dict) else visual or '')
                fields = [f for f in self.project.aviation['airfields'] if f['side'] == node['side']]
                self.airfield_choices = {f'{f["name"].get("en", f["id"])} [{f["id"]}]': f['id'] for f in fields}
                self.airfield_combo.configure(values=list(self.airfield_choices))
                wing = self.project.wing(node)
                if wing:
                    self.fields['airfield'].set(next((k for k, v in self.airfield_choices.items() if v == wing['airfield']), ''))
                    available = wing['available']
                    self.fields['availability'].set('turn' if 'turn' in available else 'event')
                    for key in ('turn', 'event', 'choice'):
                        self.fields[key].set(str(available.get(key, '')))
                    self.fields['withdraw_turn'].set(str(wing.get('withdraw_turn', '')))
                    self.fields['losses'].set(str(wing.get('initial_losses', {}).get('max_percent', '')))
                self.roster.heading('#0', text='Unit type')
                self.roster.heading('count', text='Count')
                self.roster.configure(displaycolumns=('count', 'transport_type'))
                for index, ((unit, transport), count) in enumerate(battalion_units(self.project, battalion).items()):
                    self.roster.insert('', 'end', iid=f'summary:{index}', text=self.project.catalog.label(unit),
                                       values=('', '', count,
                                               self.project.catalog.label(transport) if transport else ''))
            if len(self.path) == 3:
                self.roster.heading('count', text='Units')
                for index, entry in enumerate(row['units']):
                    pack = self.project.packs[entry['type']]
                    self.roster.insert('', 'end', iid=str(index), text=self.project.catalog.label(pack['unit']), values=(
                        self.project.catalog.label(pack['transport']) if pack['transport'] else '',
                        pack['experience'], entry['count'], ''))
        finally:
            self.refresh_map_models()
            self.loading, self.form_dirty = False, False
            self._update_action_buttons()

    def apply(self):
        if not self.project or self.path is None or not self.form_dirty:
            return True
        original = self.project.node(self.path)
        updated = copy.deepcopy(original)
        before = copy.deepcopy(original)
        wings_before = copy.deepcopy(self.project.aviation['wings']) if len(self.path) == 1 else None
        row = updated['definition'] if len(self.path) == 1 else updated
        try:
            name = self.fields['name'].get()
            if name != display_name(row):
                set_name(row, name)
            if len(self.path) > 1:
                row['hq'] = self.hq.get()
            else:
                organization = self.fields['organization'].get()
                if organization != row.get('organization_text', {}).get('en', row.get('organization')):
                    set_name(row, organization, 'organization')
                country = self.fields['country'].get()
                if (country and country not in COUNTRIES[updated['side']]
                        and not (country == 'RDA' and updated['side'] == 'pact')):
                    raise ValueError('Select a country belonging to this coalition.')
                if country:
                    row['country'] = country
                    row.pop('catalog', None)
                elif 'catalog' not in row:
                    raise ValueError('Select a country belonging to this coalition.')
                emblem = self.fields['emblem'].get()
                if emblem != row.get('formation', {}).get('emblem', ''):
                    if emblem:
                        if emblem not in self.project.emblem_tokens:
                            raise ValueError('Choose an emblem declared in emblems.yaml.')
                        if 'formation' not in row:
                            row['formation'] = {
                                'division_id': updated['id'], 'regiment_id': updated['id'],
                                'division_text': copy.deepcopy(row.get('organization_text', {
                                    'en': row['organization'], 'ru': 'NA'}))}
                        row['formation']['emblem'] = emblem
                    elif 'formation' in row:
                        row['formation'].pop('emblem', None)
                strategy = row['strategic']
                kind = self.fields['type'].get()
                if (kind == 'airplane') != (self.project.mode(original) == 'air'):
                    raise ValueError('Create or copy a pawn in the Air/Army view to change its arrival mechanism.')
                for key in ('type', 'battle_role'):
                    strategy[key] = self.fields[key].get()
                for key in ('icon', 'aircraft_role'):
                    value = self.fields[key].get()
                    if value:
                        strategy[key] = value
                    else:
                        strategy.pop(key, None)
                support = support_from_fields(self.fields['support_kind'].get(),
                                              self.fields['support_radius_ap'].get())
                if support is not None:
                    strategy['support'] = support
                else:
                    strategy.pop('support', None)
                visual = self.fields['visual'].get()
                if visual in self.visual_choices:
                    strategy['visual'] = {'unit': self.visual_choices[visual]}
                if id(original) in getattr(self, 'manual_map_models', ()):
                    row['map_model_auto'] = False
                if kind == 'airplane':
                    strategy.pop('icon', None)
                    if strategy['battle_role'] != 'air_support' or strategy.get('aircraft_role') not in ('fighter', 'bomber', 'sead'):
                        raise ValueError('Airplanes require air_support and an aircraft role.')
                    wing = self.wing_from_form(updated)
                else:
                    strategy.pop('aircraft_role', None)
                    state = row.get('initial_state', {})
                    selected_points = self.fields['action_points'].get()
                    if selected_points.startswith('Auto ('):
                        state.pop('action_points', None)
                    else:
                        state['action_points'] = int(selected_points)
                    if state:
                        row['initial_state'] = state
                    else:
                        row.pop('initial_state', None)
                    wing = None
            original.clear()
            original.update(updated)
            if len(self.path) == 1 and wing is not None:
                old_wing = self.project.wing(original)
                if old_wing is None:
                    self.project.aviation['wings'].append(wing)
                else:
                    old_wing.clear()
                    old_wing.update(wing)
            try:
                self.project.validate()
            except (ValueError, KeyError, TypeError):
                original.clear()
                original.update(before)
                if len(self.path) == 1:
                    self.project.aviation['wings'][:] = wings_before
                raise
            self.tree.item(self.iid(self.path), text=display_name(row))
            self.load_form()
            if hasattr(self, 'manual_map_models'):
                self.manual_map_models.discard(id(original))
            self.status.set('Properties applied. Press Save to write the campaign.')
            return True
        except (ValueError, KeyError, TypeError) as error:
            self.error(error)
            return False

    def wing_from_form(self, battalion):
        value = lambda key: self.fields[key].get().strip()
        turns = self.project.documents['campaign.yaml']['turns']
        def integer(key, minimum, maximum):
            try:
                result = int(value(key))
            except ValueError:
                raise ValueError(f'{key} must be an integer.') from None
            if not minimum <= result <= maximum:
                raise ValueError(f'{key} must be between {minimum} and {maximum}.')
            return result
        if value('airfield') not in self.airfield_choices:
            raise ValueError('Choose a friendly airfield. Create airfields in the terrain/campaign files if needed.')
        result = copy.deepcopy(self.project.wing(battalion) or {})
        result.update(battalion=battalion['id'], airfield=self.airfield_choices[value('airfield')])
        arrival = None
        if value('availability') == 'turn':
            arrival = integer('turn', 1, turns)
            result['available'] = {'turn': arrival}
        else:
            events = self.project.documents.get('events.yaml', {}).get('events', [])
            event = next((e for e in events if e['id'] == value('event') and e['side'] == battalion['side']), None)
            if event is None:
                raise ValueError('Choose an existing event on this coalition.')
            result['available'] = {'event': event['id'], 'choice': integer('choice', 0, len(event.get('choices', [])) - 1)}
            arrival = event.get('trigger', {}).get('turn')
        for key in ('withdraw_turn', 'initial_losses'):
            result.pop(key, None)
        if value('withdraw_turn'):
            withdraw = integer('withdraw_turn', 1, turns)
            if arrival is None or withdraw <= arrival:
                raise ValueError('Withdrawal must follow a dated arrival.')
            result['withdraw_turn'] = withdraw
        if value('losses'):
            result['initial_losses'] = {'max_percent': integer('losses', 0, 99)}
        return result

    def advanced(self):
        if self.path is None or not self.apply():
            return
        node = self.project.node(self.path)
        row = node['definition'] if len(self.path) == 1 else node
        children_key = ('companies', 'platoons', 'units')[len(self.path) - 1]
        properties = {key: copy.deepcopy(value) for key, value in row.items() if key not in (children_key, 'id')}
        dialog = PropertiesDialog(self.root, properties, 'Advanced pawn properties')
        if dialog.result is None:
            return
        before = copy.deepcopy(row)
        try:
            if children_key in dialog.result or 'id' in dialog.result:
                raise ValueError('Edit children in the tree; battalion IDs are generated from names on save.')
            row.clear()
            row.update(dialog.result)
            row[children_key] = before[children_key]
            if 'id' in before:
                row['id'] = before['id']
            self.project.validate()
            if len(self.path) == 1 and (row['strategic']['type'] == 'airplane') != (before['strategic']['type'] == 'airplane'):
                raise ValueError('Use the Air/Army views to create the appropriate pawn type.')
        except (ValueError, KeyError, TypeError) as error:
            row.clear()
            row.update(before)
            self.error(error)
        self.load_form()

    def add(self, depth):
        if not self.project or not self.apply():
            return
        if depth and (not self.selected_paths or len(self.selected_paths[0]) != depth):
            self.error('Select a battalion for a company, or a company for a platoon.')
            return
        name = simpledialog.askstring('Add pawn', 'English name (up to 30 characters):', parent=self.root)
        if not name:
            return
        try:
            parents = self.selected_paths if depth else ((),)
            added = [(parent, self.project.add(parent, self.side.get(), self.mode.get(), name))
                     for parent in parents]
            if depth == 0:
                self.auto_map_models.add(id(added[0][1]))
            selected = tuple((self.project.battalions.index(row),) if not parent else
                             (*parent, self.project.children(parent).index(row)) for parent, row in added)
            self.refresh(selected)
            self.status.set(f'Added {len(added)} pawn(s). Save creates any missing army deployments at [-1, -1] for placement in the terrain editor.')
        except ValueError as error:
            self.error(error)

    def rename(self):
        if self.path is None or not self.apply():
            return
        name = simpledialog.askstring('Rename pawn', 'English name (up to 30 characters):',
                                      initialvalue=self.fields['name'].get(), parent=self.root)
        if name:
            self.fields['name'].set(name)
            self.apply()

    def remove(self):
        if not self.selected_paths or not self.apply():
            return
        paths = self.selected_paths
        blocked = [f'{self.iid(path)}: {reference}' for path in paths
                   for reference in self.project.deletion_info(path)[1]]
        if blocked:
            self.error('Remove campaign references first: ' + ', '.join(blocked))
            return
        detail = '\nAlso removes air-wing assignments, direct deployments/reinforcements and their AI orders.' if len(paths[0]) == 1 else ''
        if not messagebox.askyesno('Remove pawn', f'Remove {len(paths)} selected pawn(s) and all their children?{detail}', parent=self.root):
            return
        for path in sorted(paths, reverse=True):
            self.project.remove(path)
        self.refresh()
        self.status.set(f'Removed {len(paths)} pawn(s). Press Save to write the campaign.')

    def copy(self):
        if self.selected_paths and self.apply():
            self.project.copy_many(self.selected_paths)
            if len(self.selected_paths[0]) == 1:
                for path, item in zip(self.selected_paths, self.project.clipboard['rows']):
                    if id(self.project.node(path)) in self.auto_map_models:
                        item['row']['definition']['map_model_auto'] = True
            self._update_action_buttons()
            self.status.set(f'Copied {len(self.selected_paths)} pawn(s). Select a destination parent and press Paste; battalions paste into the current view.')

    def paste(self):
        if not self.project or not self.apply():
            return
        try:
            parents = self._paste_parents()
            added = self.project.paste_many(parents, self.side.get(), self.mode.get())
            for parent, row in added:
                if not parent and row['definition'].get('map_model_auto') is True:
                    self.auto_map_models.add(id(row))
            selected = tuple((self.project.battalions.index(row),) if not parent else
                             (*parent, self.project.children(parent).index(row)) for parent, row in added)
            self.refresh(selected)
            self.status.set(f'Pasted {len(added)} independent pawn(s). Save creates any missing army deployments at [-1, -1] for placement in the terrain editor.')
        except ValueError as error:
            self.error(error)

    def refresh_map_models(self):
        self.visual_choices = {}
        if self.project and self.path is not None and len(self.path) == 1:
            side = self.project.node(self.path)['side']
            self.visual_choices = {self.project.catalog.label(unit['id']): unit['id']
                                   for unit in self.project.catalog.search(side)}
        words = self.map_model_search.get().casefold().split()
        self.visual_combo.configure(values=[label for label in self.visual_choices
                                             if all(word in label.casefold() for word in words)])

    def refresh_nations(self):
        for widget in self.nation_frame.winfo_children():
            widget.destroy()
        side = self.side.get()
        previous = self.nations[side]
        current = {}
        for index, nation in enumerate(self.project.catalog.nations(side)):
            variable = previous.get(nation)
            if variable is None:
                variable = tk.BooleanVar(value=True)
                variable.trace_add('write', lambda *_: self.refresh_unit_lists())
            current[nation] = variable
            ttk.Checkbutton(self.nation_frame, text=nation, variable=variable).grid(
                row=index // 5, column=index % 5, sticky='w', padx=3)
        self.nations[side] = current

    def selected_nations(self):
        return {nation for nation, variable in self.nations[self.side.get()].items() if variable.get()}

    def refresh_catalog(self):
        selected = self.catalog_tree.selection()
        self.catalog_tree.delete(*self.catalog_tree.get_children())
        if not self.project:
            return
        allowed = self.project.used_units if self.only_force.get() else None
        for unit in self.project.catalog.search(self.side.get(), category=self.category.get(),
                                                text=self.search.get(), nations=self.selected_nations(),
                                                include_stock_fobs=True):
            if self.mode.get() == 'air' and unit['id'] in self.project.catalog.stock_fob_units:
                continue
            if allowed is not None and unit['id'] not in allowed:
                continue
            self.catalog_tree.insert('', 'end', iid=unit['id'], text=unit['name_en'], values=(unit['category'],))
        if selected and self.catalog_tree.exists(selected[0]):
            self.catalog_tree.selection_set(selected[0])

    def refresh_transports(self):
        self.transport_choices = {'': None}
        if self.project:
            transports = self.project.transports
            self.transport_choices.update({self.project.catalog.label(unit['id']): unit['id']
                                           for unit in self.project.catalog.search(self.side.get())
                                           if unit['id'] in transports})
        allowed = self.project.used_units if self.project and self.only_force.get() else None
        words = self.transport_search.get().casefold().split()
        nations = self.selected_nations()
        labels = [label for label, identifier in self.transport_choices.items()
                  if not label or ((allowed is None or identifier in allowed)
                                   and self.project.catalog.units[identifier]['nation'] in nations
                                   and all(word in label.casefold() for word in words))]
        # Search narrows the dropdown without changing an existing transport selection.
        self.transport_combo.configure(values=labels)

    def refresh_unit_lists(self):
        self.refresh_catalog()
        self.refresh_transports()

    def select_catalog(self, _=None):
        selected = self.catalog_tree.selection()
        if selected:
            unit = self.project.catalog.picker_units[selected[0]]
            stock = self.project.catalog.stock_fob_packs.get(unit['id'])
            choices = tuple(map(str, sorted(stock))) if stock else ('0', '1', '2', '3')
            self.experience_combo.configure(values=choices)
            if len(self.roster.selection()) <= 1 and self.fields['experience'].get() not in choices:
                self.fields['experience'].set(choices[-1])
            transport = 'required' if self.project.catalog.requires_transport(unit['id']) else 'not used'
            detail = f'\nWARNO stock packs: {", ".join(stock.values())}' if stock else ''
            self.unit_info.set(f'{unit["id"]}\nTags: {", ".join(unit["tags"]) or "(none)"}'
                               f'\nTransport: {transport}{detail}')

    def select_roster(self, _=None):
        selection = self.roster.selection()
        self._update_action_buttons()
        if self.path is None or len(self.path) != 3 or not selection:
            return
        entries = [self.project.node(self.path)['units'][int(iid)] for iid in selection]
        packs = [self.project.packs[entry['type']] for entry in entries]
        units = {pack['unit'] for pack in packs}
        if len(units) == 1 and self.catalog_tree.exists(next(iter(units))):
            unit = next(iter(units))
            self.catalog_tree.selection_set(unit)
            self.catalog_tree.see(unit)
        else:
            self.catalog_tree.selection_remove(*self.catalog_tree.selection())
            self.unit_info.set('Multiple unit types selected.' if len(units) > 1 else
                               self.project.catalog.label(next(iter(units))) +
                               '\nClear filters to find this unit; omitted stock units can have their count updated.')
        for key, values in (('experience', [str(pack['experience']) for pack in packs]),
                            ('count', [str(entry['count']) for entry in entries]),
                            ('transport', [self.project.catalog.label(pack['transport']) if pack['transport'] else ''
                                           for pack in packs])):
            self.fields[key].set(values[0] if len(set(values)) == 1 else '')

    def add_unit(self, update=False):
        if update:
            self.update_units('all')
            return
        if not self.project or not self.apply():
            return
        try:
            paths = self.selected_paths
            if not paths or len(paths[0]) != 3:
                raise ValueError('Select a platoon first.')
            selected = self.catalog_tree.selection()
            if not selected:
                raise ValueError('Select a catalog unit first.')
            transport = None
            if self.project.catalog.requires_transport(selected[0]):
                transport_label = self.fields['transport'].get()
                if transport_label not in self.transport_choices:
                    raise ValueError('Choose a transport from the selected catalog.')
                transport = self.transport_choices[transport_label]
            self.project.add_units(paths, selected[0], transport=transport,
                                   experience=int(self.fields['experience'].get()), number=1,
                                   count=int(self.fields['count'].get()))
            self.load_form()
            self.refresh_unit_lists()
            self.status.set(f'Added a unit to {len(paths)} platoon(s). Press Save to write the campaign.')
        except (ValueError, KeyError) as error:
            self.error(error)

    def update_units(self, field):
        indices = tuple(int(iid) for iid in self.roster.selection())
        if not self.project or not self.apply():
            return
        try:
            if self.path is None or len(self.path) != 3:
                raise ValueError('Select one platoon to update roster units.')
            if not indices:
                raise ValueError('Select roster units to update.')
            if field in ('type', 'all'):
                selected = self.catalog_tree.selection()
                if not selected:
                    if field == 'all' and all(
                            self.project.packs[self.project.node(self.path)['units'][index]['type']]['unit']
                            not in self.project.catalog.units for index in indices):
                        field = 'count'
                    else:
                        raise ValueError('Select a catalog unit first.')
            if field == 'type':
                value = selected[0]
            elif field == 'experience':
                value = int(self.fields['experience'].get())
            elif field == 'count':
                value = int(self.fields['count'].get())
            elif field == 'transport':
                label = self.fields['transport'].get()
                if label not in self.transport_choices or not self.transport_choices[label]:
                    raise ValueError('Choose a transport from the selected catalog.')
                value = self.transport_choices[label]
            else:
                transport = None
                if self.project.catalog.requires_transport(selected[0]):
                    label = self.fields['transport'].get()
                    if label not in self.transport_choices:
                        raise ValueError('Choose a transport from the selected catalog.')
                    transport = self.transport_choices[label]
                value = {'unit': selected[0], 'transport': transport,
                         'experience': int(self.fields['experience'].get()),
                         'count': int(self.fields['count'].get())}
            self.project.update_units(self.path, indices, field, value)
            self.load_form()
            self.roster.selection_set(tuple(str(index) for index in indices))
            self.select_roster()
            self.refresh_unit_lists()
            self.status.set(f'Updated {len(indices)} roster unit(s). Shared packs remain unchanged; press Save to write the campaign.')
        except (ValueError, KeyError) as error:
            self.error(error)

    def remove_unit(self):
        selection = self.roster.selection()
        if self.path is not None and len(self.path) == 3 and selection and self.apply():
            for index in sorted((int(iid) for iid in selection), reverse=True):
                del self.project.node(self.path)['units'][index]
            self.load_form()
            self.refresh_unit_lists()
            self.status.set(f'Removed {len(selection)} roster unit(s). Press Save to write the campaign.')

    def check(self):
        if not self.project or not self.apply():
            return
        try:
            self.project.validate(complete=True)
            self.status.set('Roster check passed. Run the campaign check before building to validate arrivals, aircraft roles and game resources.')
        except (ValueError, KeyError, TypeError) as error:
            self.error(error)

    def save(self):
        if not self.project or not self.apply():
            return False
        try:
            for battalion in self.project.battalions:
                self._sync_auto_map_model(battalion)
            previous_count = len(self.project.documents['deployments.yaml']['deployments'])
            backup = self.project.save()
            self.load_form()
            added = len(self.project.documents['deployments.yaml']['deployments']) - previous_count
            status = f'Saved campaign. Previous files: {backup}' if backup else 'No changes to save.'
            if added:
                status += f' Added {added} missing deployments at [-1, -1]; reload the campaign in the terrain editor to place them.'
            self.status.set(status)
            return True
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.error(error)
            return False

    def discard(self):
        if not self.project or not (self.project.dirty or self.form_dirty):
            return True
        answer = messagebox.askyesnocancel('Unsaved changes', 'Save campaign changes before continuing?', parent=self.root)
        return self.save() if answer else answer is False

    def close(self):
        if self.discard():
            self.root.destroy()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('campaign', nargs='?', help='Campaign folder (or choose it in the editor)')
    parser.add_argument('--catalog', help='Catalog folder containing units.csv and packs.csv')
    args = parser.parse_args(argv)
    root = tk.Tk()
    editor = PawnEditor(root)
    if args.campaign:
        editor.campaign_path.set(str(Path(args.campaign).resolve()))
    if args.catalog:
        editor.catalog_path.set(str(Path(args.catalog).resolve()))
    if args.campaign and args.catalog:
        root.after_idle(editor.open)
    root.mainloop()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
