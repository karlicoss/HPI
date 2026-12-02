"""
Decorator to gracefully handle importing a data source, or warning
and yielding nothing (or a default) when its not available
"""

from __future__ import annotations

import warnings
from collections.abc import Callable, Iterable, Iterator
from functools import wraps
from typing import Any

_DEFAULT_ITR = ()


# tried to use decorator module but it really doesn't work well
# with types and kw-arguments... :/
def import_source[T, F: Callable[..., Iterator[Any]]](
    *,
    default: Iterable[T] = _DEFAULT_ITR,
    module_name: str | None = None,
    help_url: str | None = None,
) -> Callable[[F], F]:
    """
    doesn't really play well with types, but is used to catch
    ModuleNotFoundError's for when modules aren't installed in
    all.py files, so the types don't particularly matter

    this is meant to be used to wrap some function which imports
    and then yields an iterator of objects

    If the user doesn't have that module installed, it returns
    nothing and warns instead
    """

    def decorator(factory_func: F) -> F:
        @wraps(factory_func)
        def wrapper(*args, **kwargs) -> Iterator[T]:
            try:
                res = factory_func(*args, **kwargs)
                yield from res
            except (ImportError, AttributeError) as err:
                from . import core_config as CC
                from .error import _config_import_hint, warn_at_definition

                suppressed_in_conf = False
                if module_name is not None and CC.config._is_module_active(module_name) is False:
                    suppressed_in_conf = True
                if not suppressed_in_conf:
                    # try to check if this is a config error or based on dependencies not being installed
                    hint = _config_import_hint(err, module_name=module_name, help_url=help_url)
                    # if we determined this wasn't a config error, and it was an attribute error
                    # it could be *any* attribute error -- we should raise this since its otherwise a fatal error
                    # from some code in the module failing
                    if hint is None and isinstance(err, AttributeError):
                        raise

                    qualname: str = getattr(factory_func, '__qualname__')
                    name = qualname if module_name is None else f'{module_name} ({qualname})'
                    lines = [
                        f"Module {name} could not be imported, or isn't configured properly: {type(err).__name__}: {err}"
                    ]
                    if hint is not None:
                        lines.append(hint)
                    if module_name is not None:
                        lines.append(f"""If you don't want to use this module, to hide this message, add '{module_name}' to your core config disabled_modules in your config, like:

class core:
    disabled_modules = [{module_name!r}]""")
                    # point at the decorated function rather than here, since that's the source that failed
                    warn_at_definition(factory_func, '\n'.join(lines))
                yield from default

        return wrapper  # type: ignore[return-value]  # ty: ignore[invalid-explicit-return]  # I think not possible to make it consistent since F is dependent on T?

    return decorator


def test_import_source_warning() -> None:
    import linecache

    import pytest

    @import_source()
    def failing() -> Iterator[int]:
        raise ModuleNotFoundError("No module named 'some_dependency'", name='some_dependency')

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always')
        assert list(failing()) == []

    [warning] = w
    assert str(warning.message) == (
        "Module test_import_source_warning.<locals>.failing could not be imported, or isn't configured properly: "
        "ModuleNotFoundError: No module named 'some_dependency'"
    )
    # points at the decorated function rather than at import_source
    assert warning.filename == __file__
    assert linecache.getline(warning.filename, warning.lineno).strip() == '@import_source()'

    @import_source(module_name='my.test_import_source_missing')
    def missing_config() -> Iterator[int]:
        raise ImportError("cannot import name 'test_import_source_missing' from 'my.config'", name='my.config')

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always')
        assert list(missing_config()) == []

    # a single warning, with the config hint and how to disable the module
    [warning] = w
    message = str(warning.message)
    assert message.startswith(
        "Module my.test_import_source_missing (test_import_source_warning.<locals>.missing_config) could not be imported"
    )
    assert "You may be missing the 'test_import_source_missing' section from your config." in message
    assert "disabled_modules = ['my.test_import_source_missing']" in message
    assert warning.filename == __file__
    assert (
        linecache.getline(warning.filename, warning.lineno).strip()
        == "@import_source(module_name='my.test_import_source_missing')"
    )

    @import_source()
    def buggy() -> Iterator[int]:
        raise AttributeError('some bug in the module')

    # not a config error, so it's raised rather than turned into a warning
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always')
        with pytest.raises(AttributeError, match='some bug in the module'):
            list(buggy())
    assert w == []
