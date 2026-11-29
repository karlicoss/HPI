import logging
import os
import warnings

import kloggy
import pytest

from my.core.compat import HPIDeprecationWarning
from my.core.logging import _LEGACY_TRANSLATED, _translate_legacy_env, setup_logger


def test_legacy_env_translation(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.startswith(('KLOGGY_', 'LOGGING_LEVEL_')):
            monkeypatch.delenv(name)
    # set first, since monkeypatch only restores variables it changed: so it removes the one the translation sets
    monkeypatch.setenv(_LEGACY_TRANSLATED, '1')
    monkeypatch.delenv(_LEGACY_TRANSLATED)

    monkeypatch.setenv('LOGGING_LEVEL_HPI', 'DEBUG')
    monkeypatch.setenv('LOGGING_LEVEL_my.location.google_takeout', 'info')
    monkeypatch.setenv('LOGGING_LEVEL_my_coding_commits', 'warning')
    # underscores in the module name too
    monkeypatch.setenv('LOGGING_LEVEL_my_time_tz_via_location', 'error')
    # not a module, so a guess
    monkeypatch.setenv('LOGGING_LEVEL_my_no_such_module', 'debug')
    monkeypatch.setenv('KLOGGY_LEVEL', 'my.location=info')

    with pytest.warns(HPIDeprecationWarning) as caught:
        _translate_legacy_env()

    *legacy, existing = os.environ['KLOGGY_LEVEL'].split(',')
    assert sorted(legacy) == [
        'my.coding.commits=warning',
        'my.location.google_takeout=info',
        'my.no.such.module=debug',
        'my.time.tz.via_location=error',
        'my=debug',
    ]
    # last, so the user's own entries win over the legacy ones
    assert existing == 'my.location=info'
    # lowercase, since Windows uppercases the names of environment variables, e.g. LOGGING_LEVEL_MY_CODING_COMMITS
    messages = sorted(str(w.message).lower() for w in caught)
    expected = [
        'logging_level_hpi is deprecated, use kloggy_level=my=debug instead',
        'logging_level_my.location.google_takeout is deprecated, use kloggy_level=my.location.google_takeout=info instead',
        'logging_level_my_coding_commits is deprecated, use kloggy_level=my.coding.commits=warning instead',
        'logging_level_my_no_such_module is deprecated, use kloggy_level with the dotted logger name, e.g. kloggy_level=my.no.such.module=debug instead',
        'logging_level_my_time_tz_via_location is deprecated, use kloggy_level=my.time.tz.via_location=error instead',
    ]
    assert [m.split(', see ')[0] for m in messages] == expected

    # e.g. in a worker process, which inherits the environment: already done
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        _translate_legacy_env()
    assert os.environ['KLOGGY_LEVEL'].split(',') == [*legacy, existing]


def test_setup_logger_root(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(kloggy, 'setup', lambda **kwargs: calls.append(kwargs))

    setup_logger(logging.getLogger(), level='warning')
    setup_logger('')

    assert calls == [{'level': 'warning'}, {'level': logging.INFO}]
