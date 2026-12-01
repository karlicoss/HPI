# this file only keeps the most common & critical types/utility functions

# Imported first for its side effect: it translates the legacy LOGGING_LEVEL_* variables into KLOGGY_LEVEL,
#   which kloggy reads only once, when something first creates a logger, e.g. at import time.
from . import logging  # noqa: F401  # isort: skip

from .cfg import make_config
from .common import Paths, get_files
from .error import Res, notnone, unwrap
from .logging import make_logger
from .stats import Stats, stat
from .types import (
    Json,
    datetime_aware,
    datetime_naive,
)
from .util import __NOT_HPI_MODULE__
from .utils.itertools import warn_if_empty

__all__ = [
    '__NOT_HPI_MODULE__',
    'Json',
    'Path',
    'Paths',
    'Res',
    'Stats',
    'dataclass',
    'datetime_aware',
    'datetime_naive',
    'get_files',
    'make_config',
    'make_logger',
    'notnone',
    'stat',
    'unwrap',
    'warn_if_empty',
]


## experimental for now
# you could put _init_hook.py next to your private my/config
# that way you can configure logging/warnings/env variables on every HPI import
try:
    import my._init_hook  # type: ignore[import-not-found]  # noqa: F401  # ty: ignore[import-not-found]
except:
    pass
##


## legacy imports, preserved for runtime backwards compatibility
from typing import TYPE_CHECKING

if not TYPE_CHECKING:
    from .compat import HPIDeprecationWarning, deprecated

    @deprecated('use make_logger instead', category=HPIDeprecationWarning)
    def LazyLogger(*args, **kwargs):
        return make_logger(*args, **kwargs)

    del deprecated, HPIDeprecationWarning

    __all__ += ['LazyLogger', 'PathIsh']

    # PathIsh cannot use @deprecated because it is a union alias.
    # Resolve it here to warn on access while preserving annotations and isinstance checks.
    # Keep this hook under if not TYPE_CHECKING so type checkers still reject legacy imports.
    def __getattr__(name: str) -> object:
        if name == 'PathIsh':
            import warnings

            from .compat import HPIDeprecationWarning

            warnings.warn(
                'my.core.PathIsh is deprecated; use pathlib.Path | str instead',
                HPIDeprecationWarning,
                skip_file_prefixes=(__file__,),
            )
            return Path | str
        raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


if not TYPE_CHECKING:
    # we used to keep these here for brevity, but feels like it only adds confusion,
    #  e.g. suggest that we perhaps somehow modify builtin behaviour or whatever
    #  so best to prefer explicit behaviour
    from dataclasses import dataclass
    from pathlib import Path

del TYPE_CHECKING
##
