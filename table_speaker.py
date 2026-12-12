"""The one device that reads new narration aloud for a table sharing a room.

Any player may claim it from any device, and a new claim takes over. The holding
device renews its claim while it is open, so a closed tab or sleeping laptop lets
it lapse instead of silencing the table. Kept in memory only; a restart clears it.
"""
import re
import threading
import time

# The browser renews every RENEW_SECONDS, but browsers slow timers in background tabs to
# about once a minute, so the hold leaves room for that and a missed renewal.
HOLD_SECONDS = 90
RENEW_SECONDS = 20
DEVICE = re.compile(r'[A-Za-z0-9-]{8,64}')


class TableSpeakers:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.holders = {}

    def _current(self, save_id):
        holder = self.holders.get(save_id)
        if holder and holder['expires'] <= self.clock():
            del self.holders[save_id]
            return None
        return holder

    def current(self, save_id):
        """{'playerId', 'device'} of the device narrating for this table, or None."""
        with self.lock:
            holder = self._current(save_id)
            return holder and {'playerId': holder['playerId'], 'device': holder['device']}

    def change(self, save_id, player_id, device, action):
        if action not in ('claim', 'renew', 'release'):
            raise ValueError('Choose claim, renew or release')
        if not isinstance(device, str) or not DEVICE.fullmatch(device):
            raise ValueError('This browser could not be identified. Reload and try again.')
        with self.lock:
            holder = self._current(save_id)
            mine = holder is not None and holder['playerId'] == player_id and holder['device'] == device
            if action == 'claim' or (action == 'renew' and mine):
                self.holders[save_id] = {'playerId': player_id, 'device': device,
                                         'expires': self.clock() + HOLD_SECONDS}
            elif action == 'release' and mine:
                del self.holders[save_id]

    def forget(self, save_id=None):
        with self.lock:
            if save_id is None:
                self.holders.clear()
            else:
                self.holders.pop(save_id, None)
