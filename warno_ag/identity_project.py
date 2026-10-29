"""Campaign identity and menu editing without game resources or a display."""
from __future__ import annotations

import copy
from pathlib import Path
import re
import uuid

import yaml

from .authoring import _read_yaml
from .build_version import FILENAME, read_version
from .storage import safe_child


FILES = ('campaign.yaml', 'profile.yaml', 'world.yaml', 'event-images.yaml', 'localization.yaml', FILENAME)
ID = re.compile(r'[a-z][a-z0-9_]{0,47}\Z')


def split_header(header):
    """Read existing markup; a header without a region remains plain title text."""
    flags = []
    text = header.strip()
    while match := re.match(r'^#([A-Z]{2,3})\b\s*', text):
        flags.append(match[1])
        text = text[match.end():]
    region = ''
    if match := re.match(r'^#medium\{([^{}]*)\}\s*', text):
        region, text = match[1], text[match.end():]
    return {'flags': ' '.join('#' + flag for flag in flags), 'region': region, 'name': text}


def compose_header(flags, region, name):
    codes = flags.split()
    if any(re.fullmatch(r'#?[A-Z]{2,3}', code) is None for code in codes):
        raise ValueError('Flags must be country codes separated by spaces, for example #US #SOV.')
    codes = ['#' + code.lstrip('#') for code in codes]
    if len(set(codes)) != len(codes):
        raise ValueError('Each participating flag should appear once.')
    for label, text in (('Region', region), ('Campaign name', name)):
        if not text.strip() or any(char in text for char in '#{}\r\n\x00'):
            raise ValueError(label + ' must be nonempty plain text on one line.')
    if len(name.split()) > 3:
        raise ValueError('Campaign name must contain at most 3 words.')
    return ' '.join([*codes, '#medium{' + region.strip() + '}', name.strip()])


def _text(value):
    return value.get('en', '') if isinstance(value, dict) else ''


def _localized(previous, text):
    # Preserve existing translations only while their source is unchanged.
    return copy.deepcopy(previous) if _text(previous) == text else {'en': text, 'ru': 'NA'}


class IdentityProject:
    def __init__(self, folder):
        folder = Path(folder).resolve()
        self.folder = folder.parent if folder.name == 'campaign.yaml' else folder
        self.originals = {}
        self.documents = {}
        for name in FILES:
            path = safe_child(self.folder, name)
            self.originals[name] = path.read_bytes() if path.exists() else None
            if path.exists():
                self.documents[name] = _read_yaml(path)
        if not {'campaign.yaml', 'profile.yaml'} <= self.documents.keys():
            raise ValueError('Choose a campaign containing campaign.yaml and profile.yaml.')
        campaign, profile = self.documents['campaign.yaml'], self.documents['profile.yaml']
        if campaign.get('template') != profile.get('id'):
            raise ValueError('Campaign template must match profile.yaml.id.')
        menu = campaign.get('menu')
        if not isinstance(menu, dict) or not {'header', 'subtitle', 'description', 'image', 'attacker'} <= menu.keys():
            raise ValueError('Campaign needs an existing menu with header, subtitle, description, image and attacker.')
        version = read_version(self.folder)
        self.values = {'id': campaign['id'], 'major': str(version['major']),
                       'minor': str(version['minor']), **split_header(_text(menu['header'])),
                       'description': _text(menu['description']),
                       **{side: _text(menu.get('side_forces', {}).get(side)) or default
                          for side, default in (('nato', '#US Forces'), ('pact', '#SOV Forces'))}}

    def new_identifier(self, name):
        stem = re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_') or 'campaign'
        if not stem[0].isalpha():
            stem = 'campaign_' + stem
        return stem[:35].rstrip('_') + '_' + uuid.uuid4().hex[:12]

    def _check_collision(self, identifier):
        # Campaign copies normally live beside one another. Do not inspect backups.
        for folder in self.folder.parent.iterdir():
            if folder.resolve() == self.folder or not (folder / 'campaign.yaml').is_file():
                continue
            if _read_yaml(folder / 'campaign.yaml').get('id') == identifier:
                raise ValueError(f'Campaign ID is already used by {folder.name}. Choose or generate a new ID.')

    def save(self, values):
        from .terrain_campaign import _commit

        if set(values) != set(self.values):
            raise ValueError('Identity fields are missing or unknown.')
        if any(not isinstance(value, str) for value in values.values()):
            raise ValueError('Identity fields must be text.')
        identifier = values['id'].strip()
        if ID.fullmatch(identifier) is None:
            raise ValueError('ID needs 1–48 lowercase letters, digits or underscores, starting with a letter.')
        if any(re.fullmatch(r'0|[1-9][0-9]*', values[key].strip()) is None
               for key in ('major', 'minor')):
            raise ValueError('Major and minor versions must be nonnegative whole numbers.')
        version = read_version(self.folder)
        major, minor = int(values['major']), int(values['minor'])
        if major > 2146 or minor > 999:
            raise ValueError('Major must be at most 2146 and minor at most 999.')
        header = compose_header(values['flags'], values['region'], values['name'])
        for label in ('description', 'nato', 'pact'):
            if not values[label].strip() or '\x00' in values[label] or len(values[label]) > 20000:
                raise ValueError(label + ' needs 1–20000 characters of text.')
        self._check_collision(identifier)
        documents = copy.deepcopy(self.documents)
        campaign, profile = documents['campaign.yaml'], documents['profile.yaml']
        previous_id = campaign['id']
        if (major, minor) != (version['major'], version['minor']) or identifier != previous_id:
            documents[FILENAME] = {'major': major, 'minor': minor, 'build': 0}
        if identifier != previous_id:
            campaign['id'] = campaign['template'] = profile['id'] = identifier
            strategic = profile.get('strategic_map')
            if strategic:
                strategic['map_name'] = 'AGF_' + identifier
                strategic['id'] = identifier + '_grid'
                if 'world.yaml' in documents:
                    documents['world.yaml']['map_name'] = strategic['map_name']
            images = documents.get('event-images.yaml')
            if images:
                namespace = images['namespace']
                images['namespace'] = identifier
                profile['event_images'] = {
                    key: ('AGF_EVT_' + identifier + '_' + token[len('AGF_EVT_' + namespace + '_'):]
                          if token.startswith('AGF_EVT_' + namespace + '_') else token)
                    for key, token in profile.get('event_images', {}).items()}
        menu = campaign['menu']
        campaign['title'] = _localized(campaign.get('title'), values['name'].strip())
        menu['header'] = _localized(menu['header'], header)
        menu['description'] = _localized(menu['description'], values['description'])
        forces = menu.setdefault('side_forces', {})
        for side in ('nato', 'pact'):
            forces[side] = _localized(forces.get(side), values[side])
        texts = {campaign['title']['en'], header, values['description'], values['nato'], values['pact']}
        localization = documents.setdefault('localization.yaml', {
            'schema': 1, 'source_language': 'en',
            'translations': {language: {} for language in ('fr', 'de', 'es', 'pl', 'zh')}})
        for language, table in localization['translations'].items():
            if language not in ('en', 'ru'):
                for text in sorted(texts):
                    tokens = re.findall(r'#(?:US|SOV)\b|%\d+', text)
                    table.setdefault(text, ' '.join(['NA', *tokens]))
        changed = {name: yaml.safe_dump(doc, sort_keys=False, allow_unicode=True).encode('utf-8')
                   for name, doc in documents.items() if doc != self.documents.get(name)}
        # Check even untouched dependencies so another editor cannot be overwritten.
        for name, original in self.originals.items():
            path = safe_child(self.folder, name)
            if (path.read_bytes() if path.exists() else None) != original:
                raise ValueError('Campaign files changed; reopen the campaign before saving.')
        if not changed:
            return None
        number = 1
        while safe_child(self.folder, f'backups/backup-{number:02d}').exists():
            number += 1
        backup = f'backups/backup-{number:02d}'
        _commit(self.folder, changed, self.originals, backup)
        self.documents = documents
        self.originals.update(changed)
        self.values = {**values, 'id': identifier, 'major': str(major), 'minor': str(minor)}
        return self.folder / backup
