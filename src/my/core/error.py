"""
Various error handling helpers
See https://beepb00p.xyz/mypy-error-handling.html#kiss for more detail
"""

from __future__ import annotations

import inspect
import re
import sys
import traceback
import warnings
from collections.abc import Callable, Iterable, Iterator
from datetime import date, datetime
from itertools import tee
from types import FunctionType, ModuleType
from typing import Any, Literal, cast

from .types import Json

type ResT[T, E: Exception] = T | E

type Res[T] = ResT[T, Exception]

ErrorPolicy = Literal["yield", "raise", "drop"]


def notnone[T](x: T | None) -> T:
    assert x is not None
    return x


def unwrap[T](res: Res[T]) -> T:
    if isinstance(res, Exception):
        raise res
    return res


def drop_exceptions[T](itr: Iterator[Res[T]]) -> Iterator[T]:
    """Return non-errors from the iterable"""
    for o in itr:
        if isinstance(o, Exception):
            continue
        yield o


def raise_exceptions[T](itr: Iterable[Res[T]]) -> Iterator[T]:
    """Raise errors from the iterable, stops the select function"""
    for o in itr:
        if isinstance(o, Exception):
            raise o
        yield o


def warn_exceptions[T](itr: Iterable[Res[T]], warn_func: Callable[[Exception], None] | None = None) -> Iterator[T]:
    # if not provided, use the 'warnings' module
    if warn_func is None:

        def _warn_func(e: Exception) -> None:
            # TODO: print traceback? but user could always --raise-exceptions as well
            warnings.warn(str(e), stacklevel=1)

        warn_func = _warn_func

    for o in itr:
        if isinstance(o, Exception):
            warn_func(o)
            continue
        yield o


def split_errors[T, E: Exception](l: Iterable[ResT[T, E]], ET: type[E]) -> tuple[Iterable[T], Iterable[E]]:
    # TODO would be nice to have ET=Exception default? but it causes some mypy complaints?
    vit, eit = tee(l)
    # TODO ugh, not sure if I can reconcile type checking and runtime and convince mypy that ET and E are the same type?
    values: Iterable[T] = (
        r  # type: ignore[misc]
        for r in vit
        if not isinstance(r, ET)
    )  # ty: ignore[invalid-assignment]
    errors: Iterable[E] = (r for r in eit if isinstance(r, ET))
    # TODO would be interesting to be able to have yield statement anywehere in code
    # so there are multiple 'entry points' to the return value
    return (values, errors)


def sort_res_by[T, K](items: Iterable[Res[T]], key: Callable[[Any], K]) -> list[Res[T]]:
    """
    Sort a sequence potentially interleaved with errors/entries on which the key can't be computed.
    The general idea is: the error sticks to the non-error entry that follows it
    """
    group = []
    groups = []
    for i in items:
        k: K | None
        try:
            k = key(i)
        except Exception:  # error white computing key? dunno, might be nice to handle...
            k = None
        group.append(i)
        if k is not None:
            groups.append((k, group))
            group = []

    results: list[Res[T]] = []
    for _v, grp in sorted(groups, key=lambda p: p[0]):  # type: ignore[return-value, arg-type] # TODO SupportsLessThan??
        results.extend(grp)
    results.extend(group)  # handle last group (it will always be errors only)

    return results


def test_sort_res_by() -> None:
    class Exc(Exception):
        def __hash__(self) -> int:
            return hash(self.args)

        def __eq__(self, other: object) -> bool:
            assert isinstance(other, Exc)
            return self.args == other.args

    ress = [
        Exc('first'),
        Exc('second'),
        5,
        3,
        'bad',
        2,
        1,
        Exc('last'),
    ]
    results = sort_res_by(ress, key=int)
    assert results == [
        1,
        'bad',
        2,
        3,
        Exc('first'),
        Exc('second'),
        5,
        Exc('last'),
    ]

    results2 = sort_res_by([*ress, 0], key=int)
    assert results2 == [Exc('last'), 0, *results[:-1]]

    assert sort_res_by(['caba', 'a', 'aba', 'daba'], key=len) == ['a', 'aba', 'caba', 'daba']
    assert sort_res_by([], key=lambda x: x) == []


# helpers to associate timestamps with the errors (so something meaningful could be displayed on the plots, for example)
# todo document it under 'patterns' somewhere...
# todo proper typevar?
def set_error_datetime(e: Exception, dt: datetime | None) -> None:
    if dt is None:
        return
    e.args = (*e.args, dt)
    # todo not sure if should return new exception?


def attach_dt(e: Exception, *, dt: datetime | None) -> Exception:
    set_error_datetime(e, dt)
    return e


# todo it might be problematic because might mess with timezones (when it's converted to string, it's converted to a shift)
def extract_error_datetime(e: Exception) -> datetime | date | None:
    for x in reversed(e.args):
        if isinstance(x, (datetime, date)):
            return x
        if not isinstance(x, str):
            continue
        m = re.search(r'\d{4}-\d\d-\d\d(?P<hhmmss>...:..:..)?(?P<micros>\.\d{6})?(?P<tz>\+.....)?', x)
        if m is None:
            continue
        ss = m.group(0)
        # ugh. fromisoformat("2001-01-01") would return datetime, but with hh:mm set to 00:00
        # so need to check manually with a regex group..
        if m.group('hhmmss') is None:
            return date.fromisoformat(ss)
        else:
            return datetime.fromisoformat(ss)
    return None


def error_to_json(e: Exception) -> Json:
    estr = ''.join(traceback.format_exception(Exception, e, e.__traceback__))
    return {'error': estr}


def warn_at_definition(
    obj: object,
    message: str,
    *,
    category: type[Warning] = UserWarning,
) -> None:
    """
    Emit a warning attributed to where obj is defined, rather than to the line calling this.

    Meant for warnings about something defined elsewhere, which is what needs changing:
      a function that a decorator noticed a problem with, e.g. warn_if_empty or import_source,
      or a class or module in the user's config with a deprecated setting.
    The warning points at a function's first decorator (or its def), a class's first line or a module's top,
      so that's what shows in the warning, and warning filters can match on obj's module.
    Classes record their first line since Python 3.13, so before that it points at the top of the class's module.
    Anything else, e.g. a config given as a SimpleNamespace, has no definition to point at,
      so the warning points at the line calling this instead.
    Like warnings.warn() at that line, it shows once per message.
    """
    if isinstance(obj, ModuleType):
        module_name = obj.__name__
        module_globals = vars(obj)
        filename = module_globals.get('__file__')
        lineno = 1
    elif isinstance(obj, type):
        module_name = obj.__module__
        module_globals = vars(sys.modules[module_name])
        filename = module_globals.get('__file__')
        lineno = getattr(obj, '__firstlineno__', 1)
    elif not callable(obj):
        warnings.warn(message, category, stacklevel=2)
        return
    else:
        func = inspect.unwrap(obj)
        assert isinstance(func, FunctionType), func
        module_name = func.__module__
        module_globals = func.__globals__
        filename = func.__code__.co_filename
        lineno = func.__code__.co_firstlineno
    if filename is None:
        # e.g. a class defined in the __main__ of 'python -c', which has no file
        filename = f'<{module_name}>'
    warnings.warn_explicit(
        message,
        category,
        filename=filename,
        lineno=lineno,
        module=module_name,
        # the registry warnings.warn() would use for a warning attributed to obj's module
        registry=module_globals.setdefault('__warningregistry__', {}),
        module_globals=module_globals,
    )


def test_warn_at_definition_beyond_functions() -> None:
    import linecache
    from types import SimpleNamespace

    class flat:
        export_path = '/path/to/export'

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        warn_at_definition(flat, 'flat config should be nested', category=FutureWarning)
        warn_at_definition(sys.modules[__name__], 'this module moved')
        warn_at_definition(SimpleNamespace(export_path='/path/to/export'), 'config layout changed')
    [for_class, for_module, for_instance] = caught
    assert (for_class.category, for_class.filename) == (FutureWarning, __file__)
    # classes record their first line since Python 3.13
    if sys.version_info >= (3, 13):
        assert linecache.getline(for_class.filename, for_class.lineno).strip() == 'class flat:'
    assert (for_module.category, for_module.filename, for_module.lineno) == (UserWarning, __file__, 1)
    # an instance has no definition, so the warning points at the line calling warn_at_definition()
    assert for_instance.filename == __file__
    source = linecache.getline(for_instance.filename, for_instance.lineno)
    assert source.strip().startswith('warn_at_definition(SimpleNamespace('), source


MODULE_SETUP_URL = 'https://github.com/karlicoss/HPI/blob/master/doc/SETUP.org#private-configuration-myconfig'


def _config_import_hint(
    err: ImportError | AttributeError,
    *,
    help_url: str | None = None,
    module_name: str | None = None,
) -> str | None:
    """
    If the user tried to import something from my.config but it failed,
    possibly due to missing the config block in my.config?

    Returns a hint for the user if it matched a possible config error, None otherwise
    """
    if help_url is None:
        help_url = MODULE_SETUP_URL
    if isinstance(err, ImportError):
        if err.name != 'my.config':
            return None
        # parse name that user attempted to import
        em = re.match(r"cannot import name '(\w+)' from 'my.config'", str(err))
        if em is not None:
            section_name = em.group(1)
            return f"You may be missing the '{section_name}' section from your config.\nSee {help_url}"
    else:
        # test if user had a nested config block missing
        # https://github.com/karlicoss/HPI/issues/223
        if hasattr(err, 'obj') and hasattr(err, "name"):
            config_obj = cast(object, getattr(err, 'obj'))  # the object that caused the attribute error
            # e.g. active_browser for my.browser
            nested_block_name = err.name
            errmsg = f"""You're likely missing the nested config block for '{getattr(config_obj, '__name__', str(config_obj))}.{nested_block_name}'.
See {help_url} or check the corresponding module.py file for an example"""
            # getattr since e.g. None or a module have no __module__
            if getattr(config_obj, '__module__', None) == 'my.config':
                return errmsg
            if module_name is not None and nested_block_name == module_name.split('.')[-1]:
                # this tries to cover cases like these
                # user config:
                # class location:
                #     class via_ip:
                #         accuracy = 10_000
                # then when we import it, we do something like
                # from my.config import location
                # user_config = location.via_ip
                # so if location is present, but via_ip is not, we get
                # AttributeError: type object 'location' has no attribute 'via_ip'
                return errmsg
    return None


def test_datetime_errors() -> None:
    import pytz

    dt_notz = datetime.now()
    dt_tz = datetime.now(tz=pytz.timezone('Europe/Amsterdam'))
    for dt in [dt_tz, dt_notz]:
        e1 = RuntimeError('whatever')
        assert extract_error_datetime(e1) is None
        set_error_datetime(e1, dt=dt)
        assert extract_error_datetime(e1) == dt

        e2 = RuntimeError(f'something something {dt} something else')
        assert extract_error_datetime(e2) == dt

    e3 = RuntimeError(str(['one', '2019-11-27T08:56:00', 'three']))
    assert extract_error_datetime(e3) is not None

    # date only
    e4 = RuntimeError(str(['one', '2019-11-27', 'three']))
    r4 = extract_error_datetime(e4)
    assert r4 is not None
    assert type(r4) is date

    # org-mode date within the text
    e5 = RuntimeError("While parsing OrgNote(created=None, heading='[2017-08-14 Mon] hello', tags=[])")
    r5 = extract_error_datetime(e5)
    assert r5 is not None
    assert type(r5) is date
