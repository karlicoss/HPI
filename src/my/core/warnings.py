'''
Deprecated helpers to make warnings a bit more visible, by colouring them on a terminal.
HPI itself no longer uses them: it calls `warnings.warn()` directly, with `HPIDeprecationWarning` for deprecations.
Under `hpi`, `kloggy.warnings.setup()` colours all warnings anyway.
'''

from __future__ import annotations

import sys
import warnings
from typing import TYPE_CHECKING

import click

from .compat import HPIDeprecationWarning, deprecated


def _colorize(x: str, color: str | None = None) -> str:
    if color is None:
        return x

    if not sys.stderr.isatty():
        return x
    # click handles importing/initializing colorama if necessary
    # on windows it installs it if necessary
    # on linux/mac, it manually handles ANSI without needing termcolor
    return click.style(x, fg=color)


def _warn(message: str, *args, color: str | None = None, **kwargs) -> None:
    stacklevel = kwargs.get('stacklevel', 1)
    # +1 for this function, +1 for low/medium/high, +1 for their @deprecated wrapper
    kwargs['stacklevel'] = stacklevel + 3
    warnings.warn(_colorize(message, color=color), *args, **kwargs)


@deprecated(
    'my.core.warnings.low is deprecated; use warnings.warn() or a logger instead', category=HPIDeprecationWarning
)
def low(message: str, *args, **kwargs) -> None:
    # kwargs['color'] = 'grey' # eh, grey is way too pale
    _warn(message, *args, **kwargs)


@deprecated(
    'my.core.warnings.medium is deprecated; use warnings.warn() or a logger instead', category=HPIDeprecationWarning
)
def medium(message: str, *args, **kwargs) -> None:
    kwargs['color'] = 'yellow'
    _warn(message, *args, **kwargs)


@deprecated(
    'my.core.warnings.high is deprecated; use warnings.warn() or a logger instead', category=HPIDeprecationWarning
)
def high(message: str, *args, **kwargs) -> None:
    kwargs['color'] = 'red'
    _warn(message, *args, **kwargs)


if not TYPE_CHECKING:

    @deprecated('use warnings.warn directly instead', category=HPIDeprecationWarning)
    def warn(*args, **kwargs):
        import warnings

        return warnings.warn(*args, **kwargs)
