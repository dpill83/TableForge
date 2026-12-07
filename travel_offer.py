"""The AI-DM's optional travel offer.

When the party sets out on a real journey and no Pilot itinerary is active, the
AI-DM ends its narration at the departure and adds a [Travel: Destination] line.
TableForge strips it and shows the table a note pointing at the Travel tool. Using
the tool is optional: if the table carries on without an itinerary, the AI-DM
narrates the journey itself. The note decides nothing and changes no Ready state.
"""
import json
import re

DESTINATION_LIMIT = 80
MARKER = re.compile(r'^[ \t]*\[\s*Travel\s*:\s*([^\]\r\n]{1,80}?)\s*\][ \t]*\r?$', re.I | re.M)
EVENT = 'travel_offered'

INSTRUCTIONS = (
    '\n\nTravel: TableForge has an optional travel tool that rolls road events for a journey. When the '
    'players commit to setting out on a journey of a day or more (overland, by river or by sea) and no '
    'travel itinerary is active, narrate the departure, end this response there instead of narrating '
    'the journey or the arrival, and add a final line [Travel: Destination], naming where they are '
    'headed. TableForge then offers the table its travel tool. Do not use it for short walks within a '
    'town or site, and never mention the tool or the marker in the narration itself.'
)
ALREADY_OFFERED = (
    '\n\nTravel: the table was just offered the optional travel tool for this journey and continued '
    'without an itinerary. Narrate the journey yourself as usual. Do not add a [Travel: ...] line again '
    'for this journey.'
)


def take_marker(text):
    """Strip travel offers from narration; return clean text and the last named destination."""
    found = MARKER.findall(text)
    clean = MARKER.sub('', text).rstrip()
    return clean, (' '.join(found[-1].split())[:DESTINATION_LIMIT] or None) if found else None


def pending(state):
    """The offer attached to the latest AI-DM message, unless an itinerary has been sent since."""
    latest = next((m['id'] for m in reversed(state.get('messages', [])) if m['kind'] == 'ai'), None)
    offer = None
    for event in state.get('events', []):
        if event['kind'] == EVENT:
            try:
                offer = json.loads(event['body'])
            except (TypeError, ValueError):
                offer = None
        elif event['kind'] == 'travel_plan':
            offer = None
    return offer if offer and offer.get('messageId') == latest else None


def instructions(state, plan_active):
    """What the AI-DM is told about the travel tool this beat, if anything."""
    if plan_active:
        return ''
    return ALREADY_OFFERED if pending(state) else INSTRUCTIONS
