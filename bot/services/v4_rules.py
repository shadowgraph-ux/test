"""Pure helpers shared by handlers and background tasks."""
from datetime import datetime

def in_quiet(start, end, now=None):
    now = now or datetime.utcnow()
    minute = now.hour * 60 + now.minute
    return start <= minute < end if start < end else minute >= start or minute < end

def parse_clock(value):
    h, m = map(int, value.split(':'))
    if not (0 <= h < 24 and 0 <= m < 60): raise ValueError('clock')
    return h * 60 + m

def parse_poll(value):
    parts = [x.strip() for x in value.split('|')]
    if not 3 <= len(parts) <= 11 or not 1 <= len(parts[0]) <= 300 or any(not 1 <= len(x) <= 100 for x in parts[1:]):
        raise ValueError('poll')
    if len(set(parts[1:])) != len(parts[1:]): raise ValueError('duplicate choices')
    return parts[0], parts[1:]

MODULES = ('saved','schedule','search','draft','links','poll','quiet')
ROLE_ACTIONS = {'analyst': {'home','stats','status'}, 'support': {'home','reports','report','status'}, 'moderator': {'home','users','bans','user','ban','unban','stats','reports','report','close','status','search'}}
def allowed_role(role, action):
    return role == 'owner' or action in ROLE_ACTIONS.get(role, set())
