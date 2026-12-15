"""One-way transition from a signed-out local offer to an exact login.

A GET can pin the first observed login, but never prepares a draft. Only the
original Share choice can arm a continuation. A stale continuation is terminal.
"""
from .access import APPROVAL, local_owner, message
from .errors import WisdomAuthError, WisdomConflict


def view_owner(service):
    """Use a non-authorizing view to render access problems and local cards."""
    state = service.access()['state']
    if state == 'ready':
        owner = service.binding()
        if not isinstance(owner, dict) or not owner:
            raise WisdomAuthError('Collective Wisdom account changed')
        return owner
    return {**local_owner(service), 'access_only': state}


def exact_source(service, name, digest):
    """Re-resolve the eligible personal package, including supporting files."""
    if not suggestions_allowed(service):
        return False
    facts = service.share_candidate(name)
    return bool(digest and facts and not facts.get('shared')
                and facts.get('content_hash') == digest)


def daily_limit(read, key):
    """Effective automatic budget. Invalid counts are not an opt-out."""
    if read('auto_suggest', True) is False or read(key.removesuffix('_daily_limit'), True) is False:
        return 0
    raw = read(key, 1)
    if isinstance(raw, bool) or not isinstance(raw, (str, int)):
        return 1
    try:
        return max(0, int(raw))
    except ValueError:
        return 1


def suggestions_allowed(service, kind='auto_suggest'):
    """Recheck explicit stops, not today's already-spent reservation."""
    read = getattr(service, '_get_config', None) or getattr(service, 'config', {}).get
    return daily_limit(read, kind + '_daily_limit') > 0


def _replace(store, row, state, **updates):
    with store.change() as data:
        if data['pending'].get(row['id']) != row:
            raise WisdomConflict('This suggestion has changed.')
        new = {**row, **updates, 'state': state}
        data['pending'][row['id']] = new
        return new


def authority_lost(error):
    """A pinned reader can reject a changed login before the next may_apply check."""
    return isinstance(error, WisdomAuthError) and error.code in {
        'binding_changed', 'signed_out', 'team_disabled', 'missing_scope'}


def retire(store, row):
    """Retire only the observed reservation, never a draft or an effect journal."""
    if row['state'] in {'pending', 'presented', 'connecting', 'preparing'} or (
            row.get('kind') == 'install' and row['state'] == 'confirmed'):
        store.transition(row['id'], row['state'], 'closed', expected_row=row)


def eligible(service, install):
    """Read access alone does not grant the action on an offer."""
    kind, permission = ('install_suggest', 'can_install') if install else (
        'auto_suggest', 'can_publish')
    if not suggestions_allowed(service, kind):
        return False
    if not hasattr(service, 'access'):
        return True  # Device-only adapters still enforce authority at the operation.
    access = service.access()
    if access['state'] == 'unavailable':
        raise WisdomAuthError(message('unavailable'))
    return access['state'] == 'ready' and access.get(permission) is True


def bind_offer(service, store, row, owner):
    """Never promote a missing, previously account-bound or expired owner."""
    if row.get('owner') == owner and 'access_only' not in owner:
        if row['state'] in {'presented', 'connecting'} or (
                row.get('kind') == 'install' and row['state'] == 'confirmed'):
            if not eligible(service, row.get('kind') == 'install'):
                return _replace(store, row, 'closed')
        return row
    if (row.get('owner') != local_owner(service) or row.get('kind') == 'install'
            or row.get('state') not in {'presented', 'connecting', 'dismissed', 'never', 'closed'}):
        if owner.get('access_only') != 'unavailable':
            retire(store, row)
        raise WisdomAuthError('Collective Wisdom suggestion owner changed')
    state = owner.get('access_only')
    if state == 'signed_out' or row['state'] not in {'presented', 'connecting'}:
        return row
    if state == 'unavailable':
        return {**row, 'problem': state}
    if state:
        return _replace(store, row, 'closed', problem=state)
    return _replace(store, row, row['state'], owner=owner)


def live(store, row):
    """A declined or expired prompt cannot start or finish preparation."""
    return row.get('expires_at', 0) > store.clock() and not store.suppressed(row['skill'])


def connection_card(service, store, row):
    """A local suggestion never shows an unsolicited sign-in prompt."""
    if row.get('problem'):
        return {'state': row['problem'], 'title': message(row['problem']), 'actions': []}
    if row['state'] != 'connecting':
        return None
    if not live(store, row) or not exact_source(service, row['skill'], row['content_hash']):
        _replace(store, row, 'closed')
        return {'state': 'settled', 'title': 'This suggestion is no longer current.',
                'summary': 'Nothing was shared.', 'actions': []}
    if 'local_home' not in row['owner'] and not service.access().get('can_publish'):
        _replace(store, row, 'closed')
        return {'state': 'settled', 'title': 'This account cannot share team skills.',
                'actions': []}
    return {'state': 'connect' if 'local_home' in row['owner'] else 'resume_ready',
            'title': 'Connect with Nous', 'summary': APPROVAL, 'actions': []}


def choose(service, store, row, choice):
    """Only a pinned first login can redeem a retained Share, and only once."""
    local = 'local_home' in row['owner']
    if choice == 'continue' or row['state'] == 'connecting':
        if (row['state'] != 'connecting' or not live(store, row)
                or choice not in {'dismiss', 'never', 'continue'}
                or (choice == 'continue' and local)):
            raise WisdomConflict('This connection is no longer pending.')
        choice = 'share' if choice == 'continue' else choice
    if choice == 'share':
        if (row['state'] not in {'presented', 'connecting'} or not live(store, row)
                or not exact_source(service, row['skill'], row['content_hash'])):
            raise WisdomConflict('This skill changed. Open a new share review.')
        if local:
            return _replace(store, row, 'connecting'), None
        if not service.access().get('can_publish'):
            raise WisdomAuthError('This account cannot share team skills.')
    if row['state'] == 'connecting':
        row = _replace(store, row, 'presented')
    return row, choice
