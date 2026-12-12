"""Focused module context: the always-sent core plus the party's current area and its horizon.

run-data.json supplies the structure (rooms, connectsTo, monsters); module.md supplies the
authored prose, split on its `##`/`###` headings. Sections are matched by convention:

- `### Area N: Name` belongs to room N under any descriptive parent heading.
- `## Area N: Name` and all of its `###` subsections also belong to room N.
- `### Name (CR x)` under `## Stat blocks` is the stat block for monster `Name`.
- `Player Briefing` and `Approach...` sections are sent only before the party reaches the site.
- Every other section is core and is always sent, so nothing unrecognized is silently dropped.
- Current contributions can add named subjects and their explicit cross-references before narration.
- Once the main goal is met, the boss-beat area stays in focus: its notes hold the authored
  completion terms (rewards, debrief), which must not drop out when the party walks away.
"""
import json
import cartridge_geometry
import treasure
import passive_discovery
import re
import zipfile
from pathlib import Path

APPROACH = 'approach'
AREA_HEADING = re.compile(r'^Area\s+(\d+)\b', re.IGNORECASE)
MARKER = re.compile(r'\[\s*Location\s*:\s*(Approach|Area\s*(\d+))[^\]]*\]', re.IGNORECASE)
OPTIONAL_JSON = ('cast.json', 'continuity.json', 'scenes.json', 'music-cues.json')
OPTIONAL_TEXT = ('cast.md', 'map-art-brief.md')


def split_sections(text):
    """Split markdown into sections at level-2 and level-3 headings, keeping each parent heading."""
    sections, parent = [], None
    current = {'level': 1, 'title': '', 'parent': None, 'lines': []}
    for line in text.splitlines(keepends=True):
        match = re.match(r'^(#{2,3})\s+(.*)$', line.rstrip('\r\n'))
        if match:
            sections.append(current)
            level, title = len(match.group(1)), match.group(2).strip()
            if level == 2:
                parent = title
            current = {'level': level, 'title': title, 'parent': parent if level == 3 else None, 'lines': []}
        current['lines'].append(line)
    sections.append(current)
    for section in sections:
        section['text'] = ''.join(section.pop('lines'))
    return [section for section in sections if section['text']]


def stat_name(value):
    return re.sub(r'\s*\(CR [^)]*\)\s*$', '', re.sub(r'^\d+\s+', '', str(value))).strip().lower()


def phrase(value):
    """Compare authored names across case, apostrophes and hyphen styles."""
    return ' '.join(re.findall(r'\w+', str(value).lower().replace('\u2019', "'"))).removeprefix('the ')


def mentions(text, name):
    return bool(name) and f' {name} ' in f' {phrase(text)} '


def area_references(text):
    for match in re.finditer(r'\bAreas?\s+(\d+(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+)\d+)*)', text, re.I):
        yield from (int(number) for number in re.findall(r'\d+', match.group(1)))


def classify(section):
    parent = (section['parent'] or '').lower()
    title = section['title']
    area = AREA_HEADING.match(title)
    if area:
        return 'area', int(area.group(1))
    parent_area = AREA_HEADING.match(section['parent'] or '')
    if section['level'] == 3 and parent_area:
        return 'area', int(parent_area.group(1))
    if parent == 'stat blocks' and section['level'] == 3:
        return 'stat', stat_name(title)
    if title.lower().startswith(('player briefing', 'approach')):
        return 'approach', None
    return 'core', None


def merge_area_sections(sections):
    """Keep an authored level-2 area and its level-3 subsections as one focus unit."""
    merged = []
    for section in sections:
        kind, key = classify(section)
        if kind == 'area' and merged and merged[-1].get('kind') == 'area' and merged[-1].get('key') == key:
            merged[-1]['text'] += section['text']
            continue
        item = dict(section)
        item['kind'], item['key'] = kind, key
        merged.append(item)
    return merged


class Adventure:
    def __init__(self, module_text, run_data, optional_resources=None):
        errors = cartridge_geometry.validate(run_data)
        if errors:
            raise ValueError('Invalid cartridge geometry: ' + '; '.join(errors))
        self.run_data = run_data
        self.treasure_items, self.treasure_warnings, self.ignored_treasure = treasure.read_report(run_data)
        self.module_text = module_text
        self.optional_resources = optional_resources or {}
        self.sections = merge_area_sections(split_sections(module_text))
        self.rooms = {}
        for room in run_data.get('rooms') or []:
            number = room.get('roomNumber')
            if isinstance(number, int):
                self.rooms[number] = room
        for section in self.sections:
            if section['kind'] == 'area' and section['key'] not in self.rooms:
                section['kind'], section['key'] = 'core', None
        self.area_sections = {s['key']: s for s in self.sections if s['kind'] == 'area' and s['key'] in self.rooms}
        self.focused = bool(self.rooms) and set(self.rooms) <= set(self.area_sections)
        self.passive_notices = passive_discovery.read(self.rooms) if self.focused else {}
        self.stat_sections = {s['key']: s for s in self.sections if s['kind'] == 'stat'}
        self.stat_aliases = {}
        for name in self.stat_sections:
            for alias in (name, re.split(r',|\s+the\s+', name)[0]):
                self.stat_aliases.setdefault(phrase(alias), set()).add(name)
        # Only unambiguous shortened creature names are usable.
        self.stat_aliases = {alias: next(iter(names)) for alias, names in self.stat_aliases.items()
                             if len(names) == 1}
        self.topics = []
        generic = {'encounter', 'space', 'lore and dm notes', 'treasure', 'exits', 'dials', 'trap'}
        for number, section in self.area_sections.items():
            paragraphs = re.split(r'\n\s*\n', section['text'])
            for paragraph in paragraphs:
                # Named definitions, such as THE PROMPT-BOOK (...) or **Iron key.**.
                labels = re.findall(r'\b[A-Z][A-Z\u2019\'-]*(?: [A-Z][A-Z\u2019\'-]*){0,5}(?=\s*[:(])', paragraph)
                labels += re.findall(r'\*\*([^*]+)\*\*', paragraph)
                for label in labels:
                    alias = phrase(label)
                    if len(alias) >= 4 and alias not in generic:
                        self.topics.append((alias, number, paragraph))
            for item in self.rooms[number].get('treasure') or []:
                alias = phrase(re.split(r'[(:]', str(item))[0])
                if len(alias) >= 4 and not any(a == alias and n == number for a, n, _ in self.topics):
                    for paragraph in paragraphs:
                        if mentions(paragraph, alias):
                            self.topics.append((alias, number, paragraph))

    def goal_rooms(self):
        """Areas whose notes carry the climax and its completion terms (run-data beat "boss")."""
        return sorted(number for number, room in self.rooms.items() if room.get('beat') == 'boss')

    def area_name(self, number):
        section = self.area_sections.get(number)
        title = section['title'] if section else f'Area {number}'
        return re.sub(r'\s*\*\(.*\)\*\s*$', '', title).strip()

    def locations(self):
        return [{'value': None, 'label': 'Approach (not yet at the site)'}] + [
            {'value': number, 'label': self.area_name(number)} for number in sorted(self.rooms)]

    def valid(self, location):
        return location is None or location in self.rooms

    def retrieve(self, queries):
        """Resolve named subjects before generation; follow their explicit references once.

        This deliberately does not crawl every exit of every retrieved room.
        The returned reasons are also used in the Pilot's exact context preview.
        """
        areas, stats = {}, {}
        for source, query in queries:
            if not query.strip():
                continue
            direct = set(area_references(query)) & self.rooms.keys()
            for number in self.rooms:
                name = self.area_name(number).partition(':')[2].strip()
                if name and mentions(query, phrase(name)):
                    direct.add(number)
            for number in sorted(direct):
                areas.setdefault(number, f'named in {source}')
                for neighbor in self.rooms[number].get('connectsTo') or []:
                    if neighbor in self.rooms and neighbor != number:
                        areas.setdefault(neighbor, f'connected to Area {number}, named in {source}')
            for alias, name in self.stat_aliases.items():
                if mentions(query, alias):
                    stats.setdefault(name, f'named in {source}')
            for alias, number, paragraph in self.topics:
                if not mentions(query, alias):
                    continue
                areas.setdefault(number, f'{alias} referenced in {source}')
                for referenced in area_references(paragraph):
                    if referenced in self.rooms:
                        areas.setdefault(referenced, f'referenced by {alias} in Area {number} ({source})')
                for creature_alias, name in self.stat_aliases.items():
                    if mentions(paragraph, creature_alias):
                        stats.setdefault(name, f'referenced by {alias} in Area {number} ({source})')
        return areas, stats

    def passive_section(self, section, pending, location):
        room = section['key']
        if section['kind'] != 'area' or room not in pending:
            return section['text']
        return passive_discovery.project_section(section['text'], pending[room], self.rooms[room],
                                                entering=room != location)

    def assemble(self, location, queries=(), pending=None, pinned=()):
        """Return the module text to send and a report of what was included and why.

        `pinned` areas are always included (after the goal is met, the boss area's completion terms).
        Their creatures' stat blocks are not pulled in for them.
        """
        if not self.focused:
            return self.module_text, {'mode': 'full', 'location': location, 'included': [], 'excluded': []}
        if location is None:
            current = []
            horizon = sorted(n for n, room in self.rooms.items() if room.get('beat') == 'entrance') or sorted(self.rooms)[:1]
        else:
            current = [location]
            horizon = [n for n in self.rooms[location].get('connectsTo') or [] if n in self.rooms and n != location]
        retrieved, requested_stats = self.retrieve(queries)
        creatures = {}
        for number in dict.fromkeys(current + horizon + list(retrieved)):
            for monster in (self.rooms[number].get('encounter') or {}).get('monsters') or []:
                creatures.setdefault(stat_name(monster), number)
        reasons = {}
        for section in self.sections:
            kind, key = section['kind'], section['key']
            if kind == 'core':
                reasons[id(section)] = 'core'
            elif kind == 'approach' and location is None:
                reasons[id(section)] = 'approach'
            elif kind == 'area' and key in current:
                reasons[id(section)] = 'current area'
            elif kind == 'area' and key in horizon:
                reasons[id(section)] = 'connected area'
            elif kind == 'area' and key in retrieved:
                reasons[id(section)] = retrieved[key]
            elif kind == 'area' and key in pinned:
                reasons[id(section)] = 'completion terms (main goal met)'
            elif kind == 'stat' and key in requested_stats:
                reasons[id(section)] = requested_stats[key]
            elif kind == 'stat' and key in creatures:
                reasons[id(section)] = f'appears in {self.area_name(creatures[key]).split(":")[0]}'
        # Core first and in authored order keeps the cacheable prefix stable; focus follows.
        core = [s for s in self.sections if reasons.get(id(s)) == 'core']
        focus = [s for s in self.sections if id(s) in reasons and reasons[id(s)] != 'core']
        pending = pending or {}
        parts = {id(s): self.passive_section(s, pending, location) for s in core + focus}
        text = ''.join(parts[id(s)] for s in core)
        if focus:
            label = self.area_name(location) if location is not None else 'Approach'
            text += ('\n\n# Current focus\n\nTracked party location: ' + label + '.\n'
                     'Additional sections are reference material, not evidence that the party has moved '
                     'or discovered their contents. Resolve declared actions using the transcript.\n\n'
                     + ''.join(parts[id(s)] for s in focus))
        report = {
            'mode': 'focused',
            'location': location,
            'locationLabel': self.area_name(location) if location is not None else 'Approach',
            'included': [{'title': s['title'] or 'Introduction', 'reason': reasons[id(s)], 'chars': len(parts[id(s)])}
                         for s in core + focus],
            'excluded': [s['title'] for s in self.sections if id(s) not in reasons],
        }
        return text, report

    def opening_assemble(self, stage, pending=None):
        """Expose the authored scene for this opening stage, not later scenes.

        An opening is never evidence of arrival or discovery. In particular,
        future area descriptions and the approach-to-site scene are withheld
        while the characters are still meeting or considering the patron's job.
        This works for both fully keyed and minimal/unkeyed cartridges.
        """
        stages = ('establishing', 'hook', 'decision', 'travel', 'arrival')
        if stage not in stages:
            raise ValueError('Unknown opening stage')
        number = stages.index(stage)
        reasons = {}
        entrance = (sorted(n for n, room in self.rooms.items() if room.get('beat') == 'entrance')
                    or sorted(self.rooms)[:1])
        for section in self.sections:
            title = section['title'].lower()
            parent = (section['parent'] or '').lower()
            kind, key = section['kind'], section['key']
            reason = None
            if section['level'] == 1:
                reason = 'opening introduction'
            elif kind == 'core' and (title.startswith(('running notes', 'opening', 'hook', 'the loss clock', 'clock'))
                                     or parent.startswith('hook')):
                # Patron answers and secret background do not belong to the
                # character-establishing round, even when authored under Hook.
                if number >= 1 or not title.startswith(('patron faq', 'dm secrets')):
                    reason = 'opening hook'
            elif kind == 'approach' and title.startswith('player briefing') and number >= 1:
                reason = 'patron briefing'
            elif kind == 'approach' and title.startswith('approach') and number >= 3:
                reason = 'chosen travel'
            elif kind == 'area' and key in entrance and number >= 4:
                reason = 'arrival entrance reference'
            if reason:
                reasons[id(section)] = reason
        selected = [section for section in self.sections if id(section) in reasons]
        parts = {id(s): self.passive_section(s, pending or {}, None) for s in selected}
        module = ''.join(parts[id(s)] for s in selected)
        module += ('\n\n# Current opening focus\n\nThe saved opening stage is ' + stage + '. '
                   'Later cartridge material is deliberately withheld. An authored scene '
                   'is never proof that any player has acted or traveled.\n')
        report = {
            'mode': 'opening', 'location': None, 'locationLabel': 'Approach', 'openingStage': stage,
            'included': [{'title': s['title'] or 'Introduction', 'reason': reasons[id(s)],
                          'chars': len(parts[id(s)])} for s in selected],
            'excluded': [s['title'] for s in self.sections if id(s) not in reasons],
        }
        return module, report

    def opening_data(self, stage):
        """Keep future outcomes, completed-adventure records, and rooms out of the opening."""
        allowed = ('schemaVersion', 'promptVersion', 'adventureName', 'title', 'theme', 'party', 'clock')
        data = {key: self.run_data[key] for key in allowed if key in self.run_data}
        hook = self.run_data.get('hook')
        if isinstance(hook, dict):
            if stage == 'establishing':
                data['hook'] = {key: hook[key] for key in ('dmSecrets',) if key in hook}
            else:
                data['hook'] = hook
        if stage == 'arrival':
            entrance = (sorted(n for n, room in self.rooms.items() if room.get('beat') == 'entrance')
                        or sorted(self.rooms)[:1])
            data['rooms'] = [self.rooms[n] for n in entrance]
            if self.run_data.get('geometryVersion') == 1:
                # The entrance's openings (position and width) locate the party on first entry.
                data['geometryVersion'] = 1
                data['connections'] = [c for c in self.run_data.get('connections', [])
                                       if any(e.get('roomNumber') in entrance for e in c['endpoints'])]
        return data

    def structured_context(self, focus):
        """Supply Stage 3's authored numbers and opening data with the same room focus."""
        run_data = {key: value for key, value in self.run_data.items() if key != treasure.RESOURCE}
        if not self.focused:
            return run_data
        titles = {item['title'] for item in focus['included']}
        areas = {s['key'] for s in self.sections if s['kind'] == 'area' and s['title'] in titles}
        creatures = {s['key'] for s in self.sections if s['kind'] == 'stat' and s['title'] in titles}
        for number in areas:
            creatures.update(stat_name(name) for name in (self.rooms[number].get('encounter') or {}).get('monsters') or [])
        stats = self.run_data.get('statBlocks', [])
        if isinstance(stats, list):
            stats = [block for block in stats if isinstance(block, dict) and stat_name(block.get('name', '')) in creatures]
        elif isinstance(stats, dict):
            stats = {name: block for name, block in stats.items() if stat_name(name) in creatures}
        connections = [c for c in self.run_data.get('connections', [])
                       if any(e.get('roomNumber') in areas for e in c['endpoints'])]
        return {**{key: value for key, value in run_data.items() if key not in ('rooms', 'statBlocks', 'connections')},
                **({'connections': connections} if self.run_data.get('geometryVersion') == 1 else {}),
                'rooms': [room for room in self.run_data.get('rooms', []) if room.get('roomNumber') in areas],
                'statBlocks': stats}

    def marker_instructions(self):
        if not self.focused:
            return ''
        areas = '; '.join(self.area_name(number) for number in sorted(self.rooms))
        arrival = (' When you traverse a connection, append its ID in that same marker: '
                   '[Location: Area N; Arrival: connection-id]. Keep the actual arrival on later '
                   'beats in that room. If arrival is ambiguous use Arrival: unknown. '
                   'For Approach omit arrival. This is metadata, never public narration.'
                   if self.run_data.get('geometryVersion') == 1 else '')
        return (arrival + '\n\nLocation tracking: end every reply with one final line of the form [Location: Area N], '
                'naming where the party is when your narration ends, or [Location: Approach] if they have not '
                'yet entered the site. TableForge removes this line before players see it. Areas: ' + areas + '.')


def load(data_dir, cartridge_id, resources):
    archive_path = Path(data_dir) / 'cartridges' / (cartridge_id + '.zip')
    module_name, run_name = resources.get('module.md'), resources.get('run-data.json')
    if not module_name:
        raise ValueError('Cartridge is missing module.md')
    if not archive_path.is_file():
        raise ValueError('Locate the cartridge for this save')
    with zipfile.ZipFile(archive_path) as archive:
        module_text = archive.read(module_name).decode('utf-8')
        try:
            run_data = json.loads(archive.read(run_name).decode('utf-8')) if run_name else {}
        except (KeyError, ValueError):
            run_data = {}
        optional = {}
        for role in OPTIONAL_JSON:
            name = resources.get(role)
            if name:
                try:
                    optional[role] = json.loads(archive.read(name).decode('utf-8'))
                except (KeyError, UnicodeError, ValueError):
                    pass
        for role in OPTIONAL_TEXT:
            name = resources.get(role)
            if name:
                try:
                    optional[role] = archive.read(name).decode('utf-8')
                except (KeyError, UnicodeError):
                    pass
    return Adventure(module_text, run_data if isinstance(run_data, dict) else {}, optional)


def take_marker(text):
    """Strip location markers from AI-DM text; return the clean text and the last location named."""
    found = MARKER.findall(text)
    clean = MARKER.sub('', text).rstrip()
    if not found:
        return clean, False, None
    label, number = found[-1]
    return clean, True, (int(number) if number else None)


ARRIVAL_MARKER = re.compile(r'\[\s*Location\s*:\s*(?:Approach|Area\s*\d+)\s*;\s*Arrival\s*:\s*([^\]\r\n]*)\]', re.I)

def take_arrival(text):
    """Read arrival only from the final location marker, matching take_marker semantics."""
    markers = list(MARKER.finditer(text))
    if not markers:
        return False, None
    match = ARRIVAL_MARKER.fullmatch(markers[-1].group())
    if not match:
        return False, None
    value = match.group(1).strip()
    return True, None if value.lower() == 'unknown' else value
