"""Party-approved inventory snapshots, independent of personal sheets and adventure loot."""
import json
import re
from datetime import datetime

import treasure


def clean(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError('Invalid inventory text or field too long.')
    return value.strip()


def normalize(raw, events, records):
    if not isinstance(raw, dict) or not isinstance(raw.get('metadata'), dict):
        raise ValueError('Choose a D&D Beyond Party Inventory JSON file.')
    meta = raw['metadata']
    items = raw.get('items')
    if meta.get('source') != 'D&D Beyond Party Inventory' or not isinstance(items, list) or not 1 <= len(items) <= 1000:
        raise ValueError('Choose a Party Inventory export with 1 to 1,000 entries.')
    stamp = clean(meta.get('exportedAt'), 50)
    try:
        if not datetime.fromisoformat(stamp.replace('Z', '+00:00')).tzinfo:
            raise ValueError
    except ValueError:
        raise ValueError('The inventory needs a valid export date and time.') from None
    result = []
    # Leave cartridge items to the existing staged reveals, including post-identification secrets.
    reserved = {treasure.words(r[k]) for r in records for k in ('visibleName', 'identifiedName') if r.get(k)}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('Invalid party inventory entry.')
        name = clean(item.get('name'), 300)
        qty = item.get('quantity')
        if not name or (qty is not None and (type(qty) is not int or not 0 <= qty <= 10**9)):
            raise ValueError('Check inventory names and quantities.')
        description = clean(item.get('description') or '', 20000)
        text = name + ' ' + description
        if treasure.words(name) in reserved or (records and treasure.premature_disclosure(text, records, events)):
            continue
        result.append(dict(name=name, quantity=qty, description=description))
    if not result:
        raise ValueError('No shareable entries. Use the adventure journal for cartridge loot.')
    return dict(exportedAt=stamp, campaignName=clean(meta.get('campaignName') or '', 200),
                items=result, omitted=len(items)-len(result))


def read(conn, sid):
    row = conn.execute('SELECT body,revision FROM party_inventory WHERE save_id=?', (sid,)).fetchone()
    return dict(inventory=json.loads(row['body']) if row else None, revision=row['revision'] if row else None)


def handle(conn, state, player, payload, now, adventure_for):
    sid = state['save']['id']
    current = read(conn, sid)
    op = payload.get('op')
    if op == 'read':
        return current
    if current['revision'] != payload.get('revision'):
        raise ValueError('Someone changed the inventory. Reopen it before updating.')
    if op == 'remove':
        conn.execute('DELETE FROM party_inventory WHERE save_id=?', (sid,))
    elif op == 'share' and current['inventory']:
        data = current['inventory']
        data.update(share=payload.get('share') is True, updatedBy=player['character'])
        conn.execute('UPDATE party_inventory SET body=?,revision=? WHERE save_id=?',
                     (json.dumps(data), now, sid))
    elif op == 'save':
        if not state['cartridge']['available']:
            raise ValueError('Locate the cartridge before importing party inventory.')
        records = list(adventure_for(state).treasure_items.values())
        data = normalize(payload.get('export'), state['events'], records)
        data.update(updatedBy=player['character'], share=payload.get('share') is True)
        conn.execute('INSERT OR REPLACE INTO party_inventory(save_id,body,revision) VALUES(?,?,?)',
                     (sid, json.dumps(data), now))
    else:
        raise ValueError('Unknown inventory action')
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (now, sid))
    return read(conn, sid)


def attach(conn, sid, context, question):
    inventory = read(conn, sid)['inventory']
    if not inventory or not inventory['share']:
        return
    # Prioritize direct name and property matches within a bounded question-only reference.
    terms = set(re.findall(r'\w{4,}', question.casefold())) - {'have','with','that','what','does','party','inventory'}
    def rank(item):
        name = item['name'].casefold()
        body = item['description'].casefold()
        return sum(5 if word in name else 1 if word in body else 0 for word in terms)
    entries = []
    remaining = 16000
    ranked = sorted(inventory['items'], key=rank, reverse=True)
    for item in ranked:
        cost = len(item['name']) + 24
        if remaining < cost:
            break
        entries.append([item['name'], item['quantity']])
        remaining -= cost
    for entry, item in zip(entries, ranked):
        if not item['description'] or len(item['description']) > remaining:
            continue
        entry.append(item['description'])
        remaining -= len(item['description'])
    context['partyInventory'] = dict(exportedAt=inventory['exportedAt'], total=len(ranked), entries=entries)
