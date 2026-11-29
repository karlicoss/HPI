"""
Loggers for HPI modules, via kloggy: https://github.com/karlicoss/kloggy
"""

from __future__ import annotations

import logging
import os
import sys
import warnings
from pathlib import Path
from typing import TYPE_CHECKING

import kloggy

from .compat import HPIDeprecationWarning

Level = int
LevelIsh = Level | str | None


def mklevel(level: LevelIsh) -> Level:
    if level is None:
        return logging.NOTSET
    if isinstance(level, int):
        return level
    return getattr(logging, level.upper())


def make_logger(name: str, *, level: LevelIsh = None) -> logging.Logger:
    """
    Same as `kloggy.get_logger(name, default_level=level)`, kept for existing code.
    So `level` is only a default while logging isn't configured,
      and levels set via `KLOGGY_LEVEL`, `hpi --debug` or by the app take precedence.
    """
    return kloggy.get_logger(name, default_level=level)


def setup_logger(logger: str | logging.Logger, *, level: LevelIsh = None) -> None:
    """
    Legacy, same as `make_logger()` for the logger's name, or `kloggy.setup()` for the root logger.
    """
    if isinstance(logger, str):
        logger = logging.getLogger(logger)
    if logger is logging.getLogger():
        # it used to add a handler on root, whereas kloggy.get_logger() refuses root
        kloggy.setup(level=logging.INFO if level is None else level)
        return
    make_logger(logger.name, level=level)


## legacy environment variables, translated into KLOGGY_LEVEL entries for one release cycle, see https://github.com/karlicoss/HPI/issues/483
_LEGACY_PREFIX = 'LOGGING_LEVEL_'
# set once translated, so that processes inheriting the environment, e.g. koncurrent's workers, don't translate and warn again
_LEGACY_TRANSLATED = '_HPI_LOGGING_LEVEL_TRANSLATED'


def _translate_legacy_env() -> None:
    """
    Prepends KLOGGY_LEVEL entries for LOGGING_LEVEL_<name> and LOGGING_LEVEL_HPI.
    Runs when my.core is imported, i.e. before HPI's modules create their loggers, and so before kloggy reads KLOGGY_LEVEL.
    """
    if _LEGACY_TRANSLATED in os.environ:
        return
    entries: list[str] = []
    for var, value in os.environ.items():
        if not var.startswith(_LEGACY_PREFIX) or value.strip() == '':
            continue
        name = var.removeprefix(_LEGACY_PREFIX)
        if sys.platform == 'win32' and name != 'HPI':
            # Windows uppercases the names of environment variables, while HPI's modules are named in lowercase
            name = name.lower()
        guessed = False
        if name == 'HPI':
            # all of HPI's loggers
            name = 'my'
        elif '.' not in name:
            # shells don't allow dots in variable names, so underscores used to work too, e.g. LOGGING_LEVEL_my_coding_commits
            name, guessed = _dotted(name)
        entry = f'{name}={value.strip().lower()}'
        entries.append(entry)
        replacement = (
            f'KLOGGY_LEVEL with the dotted logger name, e.g. KLOGGY_LEVEL={entry}'
            if guessed
            else f'KLOGGY_LEVEL={entry}'
        )
        warnings.warn(
            f'{var} is deprecated, use {replacement} instead, see https://github.com/karlicoss/kloggy#environment-variables',
            HPIDeprecationWarning,
            stacklevel=1,
        )
    if len(entries) == 0:
        return
    existing = os.environ.get('KLOGGY_LEVEL', '')
    # first, since a later entry for the same logger wins: so the user's own KLOGGY_LEVEL does, and so does `hpi --debug` appending my=debug
    os.environ['KLOGGY_LEVEL'] = ','.join(entries if existing.strip() == '' else [*entries, existing])
    os.environ[_LEGACY_TRANSLATED] = '1'


def _dotted(name: str) -> tuple[str, bool]:
    """
    Module name for an underscored one, e.g. my.time.tz.via_location for my_time_tz_via_location,
      by looking for the modules under my.__path__, longest name first.
    Otherwise, e.g. outside my, replaces each underscore with a dot, and returns whether it had to guess like that.
    """
    first, *rest = name.split('_')
    my = sys.modules.get('my')
    if first != 'my' or my is None:
        return name.replace('_', '.'), True
    dirs = [Path(p) for p in my.__path__]
    parts = [first]
    while len(rest) > 0:
        for count in range(len(rest), 0, -1):
            part = '_'.join(rest[:count])
            found = [d / part for d in dirs if (d / part).is_dir() or (d / f'{part}.py').is_file()]
            if len(found) > 0:
                break
        else:
            return '.'.join([*parts, *rest]), True
        parts.append(part)
        rest = rest[count:]
        dirs = [f for f in found if f.is_dir()]
    return '.'.join(parts), False


_translate_legacy_env()


##


## legacy/deprecated methods for backwards compatibility
if not TYPE_CHECKING:
    from .compat import deprecated

    @deprecated('use make_logger instead', category=HPIDeprecationWarning)
    def LazyLogger(*args, **kwargs):
        return make_logger(*args, **kwargs)

    @deprecated('use make_logger instead', category=HPIDeprecationWarning)
    def logger(*args, **kwargs):
        return make_logger(*args, **kwargs)


##
