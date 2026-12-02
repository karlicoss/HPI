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
                from .error import warn_at_definition, warn_my_config_import_error

                suppressed_in_conf = False
                if module_name is not None and CC.config._is_module_active(module_name) is False:
                    suppressed_in_conf = True
                if not suppressed_in_conf:
                    qualname: str = getattr(factory_func, '__qualname__')

                    # point at the decorated function rather than here, since that's the source that failed
                    if module_name is None:
                        warn_at_definition(
                            factory_func, f"Module {qualname} could not be imported, or isn't configured properly"
                        )
                    else:
                        warn_at_definition(
                            factory_func,
                            f"""Module {module_name} ({qualname}) could not be imported, or isn't configured properly.
If you don't want to use this module, to hide this message, add '{module_name}' to your core config disabled_modules in your config, like:

class core:
    disabled_modules = [{module_name!r}]""",
                        )
                    # try to check if this is a config error or based on dependencies not being installed
                    if isinstance(err, (ImportError, AttributeError)):
                        matched_config_err = warn_my_config_import_error(
                            err, module_name=module_name, help_url=help_url
                        )
                        # if we determined this wasn't a config error, and it was an attribute error
                        # it could be *any* attribute error -- we should raise this since its otherwise a fatal error
                        # from some code in the module failing
                        if not matched_config_err and isinstance(err, AttributeError):
                            raise err
                yield from default

        return wrapper  # type: ignore[return-value]  # ty: ignore[invalid-explicit-return]  # I think not possible to make it consistent since F is dependent on T?

    return decorator


def test_import_source_warning() -> None:
    import linecache

    @import_source()
    def failing() -> Iterator[int]:
        raise ImportError("pretend the source isn't installed")

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always')
        assert list(failing()) == []

    [warning] = w
    assert str(warning.message) == (
        "Module test_import_source_warning.<locals>.failing could not be imported, or isn't configured properly"
    )
    # points at the decorated function rather than at import_source
    assert warning.filename == __file__
    assert linecache.getline(warning.filename, warning.lineno).strip() == '@import_source()'

    @import_source(module_name='my.test_import_source_missing')
    def failing_module() -> Iterator[int]:
        raise ImportError("pretend the source isn't installed")

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always')
        assert list(failing_module()) == []

    # a single warning, with the hint on how to disable the module
    [warning] = w
    message = str(warning.message)
    assert message.startswith(
        "Module my.test_import_source_missing (test_import_source_warning.<locals>.failing_module) could not be imported"
    )
    assert "disabled_modules = ['my.test_import_source_missing']" in message
    assert warning.filename == __file__
    assert (
        linecache.getline(warning.filename, warning.lineno).strip()
        == "@import_source(module_name='my.test_import_source_missing')"
    )
