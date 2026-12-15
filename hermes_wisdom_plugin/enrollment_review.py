"""Native ownership changes once: a profile-local offer can acquire its first login."""
from .access import local_owner, offer_owner
from .errors import WisdomAuthError


def login(service):
    """Adapters without separate account reads must supply the stronger device owner."""
    binding = getattr(service, 'binding', None)
    return binding() if callable(binding) else service.native_owner()


def record_owner(service, record):
    """Resolve against the captured authority, never downgrade an existing device."""
    operation = record['operation']
    captured = record.get('owner', {})
    if operation == 'enrollment':
        raise WisdomAuthError('Obsolete control. Open a new review.')
    if record.get('login') and record['login'] != login(service):
        raise WisdomAuthError('The Nous login changed.')
    if 'installation_id' in captured:
        return service.native_owner()
    if operation in {'auto_suggest', 'connect'}:
        if 'local_home' in captured:
            # This authorizes only the local card. The next step pins the login
            # before reading anything from an account or preparing a draft.
            return local_owner(service)
        if not captured and callable(getattr(service, 'access', None)):
            return offer_owner(service)
        return login(service)
    if operation in {'install_suggest', 'catalog'}:
        return login(service)
    return service.native_owner()


def pin_login(service, owner):
    """Retain the login stamp separately from a durable device receipt."""
    if 'installation_id' in owner and callable(getattr(service, 'binding', None)):
        binding = login(service)
        if any(binding.get(k) != v for k, v in owner.items() if k != 'installation_id'):
            raise WisdomAuthError('Collective Wisdom review owner changed')
        return {'login': binding}
    return {}
