from helpdesk.inbox_purposes import ensure_starting_set


def execute():
    """Phase 34: the starting set of purposes (decision 2), each with its AI off, for the owner to
    edit. Made once: a site that already has purposes keeps its own."""
    ensure_starting_set()
