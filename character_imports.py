"""Save-local, player-selected D&D Beyond reference. Only explicitly shared details enter AI context."""
import json
from datetime import datetime


def normalize(raw):
    def check(valid):
        if not valid:
            raise ValueError('Choose a valid D&D Beyond Character JSON export.')

    def name(value):
        check(isinstance(value, str) and 0 < len(value.strip()) <= 300)
        return value.strip()

    def number(value):
        check(type(value) is int and abs(value) < 2**53)
        return value

    def definition(row):
        source = row['definition']
        description = source.get('description') or ''
        check(isinstance(description, str))
        return {'name': name(source['name']), 'description': description}

    try:
        data = raw['data']
        meta = raw.get('metadata') or {}
        cid = number(data['id'])
        check(cid > 0 and meta.get('characterId', cid) == cid and raw.get('success', True) is True)
        timestamp = meta.get('exportedAt')
        if timestamp is not None:
            check(isinstance(timestamp, str) and datetime.fromisoformat(timestamp.replace('Z', '+00:00')).tzinfo)
        classes = [{'name': name(row['definition']['name']), 'level': number(row['level']),
                    'subclass': name(row['subclassDefinition']['name']) if row.get('subclassDefinition') else None}
                   for row in data['classes']]
        check(classes and all(1 <= row['level'] <= 20 for row in classes))
        sheet = raw.get('sheetSnapshot') or {}
        stats = {key: number(sheet[key]) for key in (
            'armorClass', 'initiative', 'proficiencyBonus', 'passivePerception',
            'passiveInvestigation', 'passiveInsight', 'maxHitPoints') if sheet.get(key) is not None}
        for key in ('skills', 'savingThrows', 'abilityScores', 'abilityModifiers'):
            stats[key] = {name(k): number(v) for k, v in (sheet.get(key) or {}).items()}
        for key in ('senses', 'languages', 'speeds', 'tools', 'defenses'):
            values = sheet.get(key)
            if values is not None:
                check(isinstance(values, list))
                stats[key] = [name(v) for v in values]
        inventory = []
        sources = {}
        check(isinstance(data['inventory'], list))
        for row in data['inventory']:
            item = definition(row)
            sources[row['definition'].get('id')] = item['name']
            inventory.append(dict(item, id=number(row['id']), quantity=number(row['quantity']),
                                  equipped=row.get('equipped') is True, attuned=row.get('isAttuned') is True))
        spells = [dict(definition(row), source=sources.get(row.get('componentId')))
                  for row in (data.get('spells') or {}).get('item') or []]
        return dict(characterId=cid, name=name(data['name']), exportedAt=timestamp,
                    species=name(data['race']['fullName']), classes=classes, stats=stats,
                    inventory=inventory, itemSpells=spells,
                    feats=[definition(row) for row in data.get('feats') or []],
                    features=[definition(row) for cls in data['classes'] for row in cls.get('classFeatures') or []])
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        raise ValueError('Choose a valid D&D Beyond Character JSON export.') from None


def sharing_enabled(profile):
    return bool(profile.get('sharedStats') or profile.get('effects'))


def portrait_status(profile):
    """Summarize a saved import for the shared player snapshot."""
    status = {'imported': True, 'sharingEnabled': sharing_enabled(profile),
              'exportedAt': profile.get('exportedAt')}
    if profile.get('sharedStats'):
        species = profile.get('species')
        if species:
            status['species'] = species
        classes = [
            {'name': cls['name'], 'level': cls['level']}
            for cls in (profile.get('classes') or [])
            if cls.get('name') and type(cls.get('level')) is int
        ]
        if classes:
            status['classes'] = classes
    return status


def shared(conn, state):
    """Use the saved assignment, even when the sheet and table names differ."""
    profiles = {row['player_id']: json.loads(row['profile']) for row in conn.execute(
        'SELECT player_id,profile FROM character_imports WHERE save_id=?', (state['save']['id'],))}
    result = {}
    for player in state['players']:
        profile = profiles.get(player['id'], {})
        if not sharing_enabled(profile):
            continue
        info = {'character': player['character']}
        if profile.get('sharedStats'):
            info.update(species=profile['species'], classes=profile['classes'],
                        stats=profile['stats'], exportedAt=profile['exportedAt'])
        if profile.get('effects'):
            info['activeEffects'] = profile['effects']
        result[player['id']] = info
    return result


def handle(conn, save_id, player_id, payload, now):
    if payload.get('playerId') != player_id or not conn.execute(
            'SELECT 1 FROM players WHERE id=? AND save_id=?', (player_id, save_id)).fetchone():
        raise ValueError('Choose your own character in this save')
    row = conn.execute('SELECT profile,revision FROM character_imports WHERE save_id=? AND player_id=?',
                       (save_id, player_id)).fetchone()
    revision = row['revision'] if row else None
    op = payload.get('op')
    if op == 'read':
        return {'profile': json.loads(row['profile']) if row else None, 'revision': revision}
    if op == 'preview':
        return {'profile': normalize(payload.get('export'))}
    if payload.get('revision') != revision:
        raise ValueError('Character import changed. Reopen your profile to see the latest version.')
    if op == 'share':
        effects = payload.get('effects', '')
        if not row or not isinstance(effects, str) or len(effects) > 4000:
            raise ValueError('Import a character first and keep effects under 4,001 characters.')
        profile = json.loads(row['profile'])
        profile['sharedStats'] = payload.get('sharedStats') is True
        profile.pop('inactiveEffects', None)
        profile['effects'] = effects.strip()
    elif op == 'toggle' and row:
        profile = json.loads(row['profile'])
    elif op == 'remove':
        conn.execute('DELETE FROM character_imports WHERE player_id=? AND save_id=?', (player_id, save_id))
        profile = None
    elif op == 'save':
        profile = normalize(payload.get('export'))
        previous = json.loads(row['profile']) if row else {}
        if previous.get('characterId') == profile['characterId']:
            profile['effects'] = previous.get('effects', '')
            if 'inactiveEffects' in previous:
                profile['inactiveEffects'] = previous['inactiveEffects']
            profile['sharedStats'] = previous.get('sharedStats', False)
    else:
        raise ValueError('Unknown character import action')
    if op == 'toggle' or (op == 'save' and 'sharing' in payload):
        enabled = payload.get('sharing')
        if type(enabled) is not bool:
            raise ValueError('Choose whether to share with the AI-DM')
        # Preserve legacy effects without sending them when sharing is off.
        notes = profile.pop('inactiveEffects', '') or profile.get('effects', '')
        profile['sharedStats'] = enabled
        profile['effects'] = notes if enabled else ''
        if notes and not enabled:
            profile['inactiveEffects'] = notes
    if profile:
        conn.execute('INSERT OR REPLACE INTO character_imports(player_id,save_id,profile,revision) VALUES(?,?,?,?)',
                     (player_id, save_id, json.dumps(profile), now))
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (now, save_id))
    return {'profile': profile, 'revision': now if profile else None}
