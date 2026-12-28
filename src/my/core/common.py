from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

# re-exported as part of the my.core API
# a plain import rather than a wrapper, so that hpikit's warnings stay attributed to the caller, e.g. a module's inputs()
from hpikit.paths import Paths, get_files  # noqa: F401

# not used here, but kept for the wildcard exports below, where `warnings` has always meant my.core.warnings
from . import warnings  # noqa: F401


# https://stackoverflow.com/a/5192374/706389
# NOTE: it was added to stdlib in 3.9 and then deprecated in 3.11
# seems that the suggested solution is to use custom decorator?
class classproperty[R]:
    def __init__(self, f: Callable[..., R]) -> None:
        self.f = f

    def __get__(self, obj, cls) -> R:
        return self.f(cls)


def test_classproperty() -> None:
    from typing import assert_type

    class C:
        @classproperty
        def prop(cls) -> str:
            return 'hello'

    res = C.prop
    assert_type(res, str)
    assert res == 'hello'


# hmm, this doesn't really work with mypy well..
# https://github.com/python/mypy/issues/6244
# class staticproperty(Generic[_R]):
#     def __init__(self, f: Callable[[], _R]) -> None:
#         self.f = f
#
#     def __get__(self) -> _R:
#         return self.f()


import re


# https://stackoverflow.com/a/295466/706389
def get_valid_filename(s: str) -> str:
    s = str(s).strip().replace(' ', '_')
    return re.sub(r'(?u)[^-\w.]', '', s)


# Legacy exports stay available at runtime but are rejected by type checkers.
if not TYPE_CHECKING:
    from .compat import HPIDeprecationWarning, deprecated

    # this one is deprecated where it is defined, so calling it through this name warns as well
    from .utils.itertools import unique_everseen  # noqa: F401

    @deprecated('use my.core.make_logger instead', category=HPIDeprecationWarning)
    def LazyLogger(*args, **kwargs):
        from . import logging

        return logging.make_logger(*args, **kwargs)

    # this is kinda internal, should just use my.core.logging.setup_logger if necessary
    from .logging import setup_logger  # noqa: F401

    @deprecated('use my.core.cachew.mcachew instead', category=HPIDeprecationWarning)
    def mcachew(*args, **kwargs):
        from .cachew import mcachew as _mcachew

        return _mcachew(*args, **kwargs)

    # PathIsh cannot use @deprecated because it is a union alias.
    # Resolve it here to warn on access while preserving annotations and isinstance checks.
    # Keep this hook under if not TYPE_CHECKING so type checkers still reject legacy imports.
    def __getattr__(name: str) -> object:
        if name == 'PathIsh':
            import warnings

            from .compat import HPIDeprecationWarning

            warnings.warn(
                'my.core.common.PathIsh is deprecated; use pathlib.Path | str instead',
                HPIDeprecationWarning,
                skip_file_prefixes=(__file__,),
            )
            return Path | str
        raise AttributeError(f'module {__name__!r} has no attribute {name!r}')

    # Preserve the old wildcard exports alongside named imports.
    # PathIsh is supplied by __getattr__.
    __all__ = [name for name in globals() if not name.startswith('_')] + ['PathIsh']  # noqa: F822
