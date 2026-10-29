"""Tk desktop editor for campaign identity and selection-menu text."""
from __future__ import annotations

import argparse
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .identity_project import IdentityProject, compose_header


class IdentityEditor:
    def __init__(self, root):
        self.root, self.project = root, None
        root.title('Campaign identity editor')
        root.geometry('940x850')
        root.minsize(760, 740)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.campaign_path = tk.StringVar(value=str(Path('campaigns/dcs_template').resolve()))
        self.status = tk.StringVar(value='Choose a campaign folder, then Open.')
        self.fields = {key: tk.StringVar() for key in ('id', 'major', 'minor', 'flags', 'region', 'name')}
        self.texts = {}
        top = ttk.Frame(root, padding=10)
        top.pack(fill='x')
        ttk.Label(top, text='Campaign').grid(row=0, column=0)
        ttk.Entry(top, textvariable=self.campaign_path).grid(row=0, column=1, sticky='ew', padx=8)
        ttk.Button(top, text='Browse…', command=self.browse).grid(row=0, column=2)
        ttk.Button(top, text='Open', command=self.open).grid(row=0, column=3, padx=8)
        ttk.Button(top, text='Save (Ctrl+S)', command=self.save).grid(row=0, column=4)
        top.columnconfigure(1, weight=1)
        form = ttk.Frame(root, padding=(10, 0))
        form.pack(fill='x')
        for row, (key, label) in enumerate((('id', 'Campaign ID'), ('major', 'Major version'),
                                           ('minor', 'Minor version'), ('flags', 'Participating nation flags'),
                                           ('region', 'Region'), ('name', 'Campaign name (max 3 words)'))):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky='w', pady=4)
            ttk.Entry(form, textvariable=self.fields[key]).grid(row=row, column=1, sticky='ew', padx=8)
        ttk.Button(form, text='Generate unique ID', command=self.generate_id).grid(row=0, column=2)
        ttk.Label(form, text='e.g. #US #SOV').grid(row=3, column=2, sticky='w')
        form.columnconfigure(1, weight=1)
        ttk.Label(root, text='The campaign ID identifies the built scenario and mod. Use a new ID for each campaign copy.',
                  padding=10, wraplength=900).pack(fill='x')
        preview = ttk.LabelFrame(root, text='Menu header markup', padding=8)
        preview.pack(fill='x', padx=10, pady=4)
        self.preview = tk.StringVar()
        ttk.Label(preview, textvariable=self.preview, wraplength=850).pack(anchor='w')
        for key, label, height in (('description', 'Campaign description (setting and 3–4 sentences)', 7),
                                   ('nato', 'NATO forces', 4), ('pact', 'Pact forces', 4)):
            frame = ttk.LabelFrame(root, text=label, padding=6)
            frame.pack(fill='both', expand=True, padx=10, pady=4)
            text = tk.Text(frame, height=height, wrap='word', undo=True)
            scroll = ttk.Scrollbar(frame, orient='vertical', command=text.yview)
            text.configure(yscrollcommand=scroll.set)
            scroll.pack(side='right', fill='y')
            text.pack(fill='both', expand=True)
            self.texts[key] = text
        ttk.Label(root, textvariable=self.status, padding=10, wraplength=900).pack(fill='x')
        for variable in self.fields.values():
            variable.trace_add('write', self.update_preview)
        root.bind('<Control-s>', lambda _: self.save())

    def values(self):
        return {**{key: variable.get() for key, variable in self.fields.items()},
                **{key: text.get('1.0', 'end-1c') for key, text in self.texts.items()}}

    def update_preview(self, *_):
        try:
            self.preview.set(compose_header(*(self.fields[key].get() for key in ('flags', 'region', 'name'))))
        except ValueError as error:
            self.preview.set(str(error))

    def browse(self):
        folder = filedialog.askdirectory(parent=self.root, initialdir=self.campaign_path.get(), mustexist=True)
        if folder:
            self.campaign_path.set(folder)

    def open(self):
        if not self.discard():
            return
        try:
            project = IdentityProject(self.campaign_path.get())
            self.project = project
            for key, variable in self.fields.items():
                variable.set(project.values[key])
            for key, text in self.texts.items():
                text.delete('1.0', 'end')
                text.insert('1.0', project.values[key])
                text.edit_reset()
            self.status.set(f'Opened {project.folder}. Press Save to write changes and create a backup.')
        except (ValueError, OSError, KeyError, TypeError) as error:
            messagebox.showerror('Campaign identity editor', str(error), parent=self.root)

    def generate_id(self):
        if self.project:
            self.fields['id'].set(self.project.new_identifier(self.fields['name'].get()))

    def save(self):
        if not self.project:
            return False
        try:
            backup = self.project.save(self.values())
            self.fields['id'].set(self.project.values['id'])
            self.status.set(f'Saved campaign identity. Previous files: {backup}' if backup else 'No changes to save.')
            return True
        except (ValueError, OSError, KeyError, TypeError) as error:
            messagebox.showerror('Campaign identity editor', str(error), parent=self.root)
            return False

    def discard(self):
        if not self.project or self.values() == self.project.values:
            return True
        answer = messagebox.askyesnocancel('Unsaved changes', 'Save identity changes before continuing?', parent=self.root)
        return self.save() if answer else answer is False

    def close(self):
        if self.discard():
            self.root.destroy()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('campaign', nargs='?', help='Campaign folder (or choose it in the editor)')
    args = parser.parse_args(argv)
    root = tk.Tk()
    editor = IdentityEditor(root)
    if args.campaign:
        editor.campaign_path.set(str(Path(args.campaign).resolve()))
        root.after_idle(editor.open)
    root.mainloop()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
