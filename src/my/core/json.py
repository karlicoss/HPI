from __future__ import annotations

from typing import TYPE_CHECKING

# Legacy export stays available at runtime but is rejected by type checkers.
if not TYPE_CHECKING:
    from .compat import HPIDeprecationWarning, deprecated

    @deprecated('use hpikit.json.loads instead', category=HPIDeprecationWarning)
    def json_loads(data: bytes | str):
        from hpikit.json import loads

        return loads(data)
