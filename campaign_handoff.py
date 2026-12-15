"""Build an editable AdventureForge session patch from public play records."""
import json
import re

import adventure_end
import rewards


def draft(state, run_data):
    event = next((e for e in reversed(state['events']) if e['kind'] == adventure_end.WRAPUP), None)
    if not event:
        raise ValueError('Wrap up the adventure before creating a campaign handoff')
    title = state['cartridge']['title']
    text = json.loads(event['body'])['text'].strip()
    # Only split out the named section. Keep unrecognized formats intact for review.
    match = re.search(r'(?ims)^##[ \t]+Loose threads[ \t]*\r?\n(.*?)(?=^##[ \t]|\Z)', text)
    changes = []

    def add(section, **fields):
        changes.append({'op': 'add', 'section': section, 'entry': fields})

    def hook(summary, stakes=''):
        summary = summary.strip()
        if summary and summary.casefold().rstrip('.') not in ('none', 'n/a', 'no loose threads'):
            if not any(c['entry'].get('summary') == summary for c in changes):
                add('openThreads', summary=summary, stakes=stakes)

    thread = run_data.get('openThread')
    if isinstance(thread, dict):
        hook(str(thread.get('summary') or thread.get('seedForNext') or ''),
             str(thread.get('seedForNext') or '') if thread.get('summary') else '')
    elif isinstance(thread, str):
        hook(thread)
    if match:
        for item in re.split(r'(?m)^[ \t]*(?:[-+*•]|\d+[.)])[ \t]+', match[1]):
            hook(item)
        text = (text[:match.start()].rstrip() + '\n\n' + text[match.end():]).strip()

    goal = 'met' if adventure_end.goal_met(state) else 'unconfirmed'
    add('worldFacts', fact=f'{title} — main goal: {goal}.')
    for fact in state['facts']:
        category, body = fact['category'], fact['body']
        if category == 'hook' and fact['status'] == 'open':
            hook(body)
        else:
            add('worldFacts', fact=f"{category} ({fact['status']}): {body}")
    for record in state['adventureRecords']['entries']:
        fields = record['fields']
        name = fields.get('title', '').strip()
        detail = ' · '.join(f'{k}: {v}' for k, v in fields.items() if k != 'title' and v)
        if record['category'] == 'npc' and name:
            add('recurringNPCs', name=name, notes=detail)
        elif record['category'] == 'loot' and fields.get('status') == 'received' and name:
            add('holdings', what=name, detail=detail)
        else:
            add('worldFacts', fact=f"{record['category']}: {name} — {detail}")
    # Journal stages alone do not establish ownership or an item's true identity.
    for item in state['lootJournal']:
        details = ' · '.join(d['text'] for d in item['details'])
        add('worldFacts', fact=f"Loot ({item['status']}): {details}")
    for reward in state['rewards']:
        add('worldFacts', fact=rewards.line(reward).removeprefix('- '))
    return {'campaignStatePatch': 1, 'adventure': title,
            'log': {'date': event['created_at'][:10], 'summary': text, 'endedAt': '', 'whoDidWhat': ''},
            'changes': changes}
