"""
Tests for the user's `core` config section, including the legacy `common` fallback.

`my.core.core_config` reads `my.config` at import time,
  so each scenario runs in a fresh interpreter, with its own config.
"""

import inspect
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from textwrap import dedent

import pytest

DEPRECATION = "'common' config section is deprecated"


def _run(tmp_path: Path, scenario: Callable[..., None], *, section: str, **parameters: str | bool) -> None:
    assert inspect.isfunction(scenario)
    cfg_dir = tmp_path / 'config' / 'my'
    cfg_dir.mkdir(parents=True)
    (cfg_dir / 'config.py').write_text(
        f'''
class {section}:
    cache_dir = {str(tmp_path / 'cache')!r}
    disabled_modules = ['my.foo.*']
'''
    )
    env = {**os.environ, 'MY_CONFIG': str(cfg_dir.parent)}
    code = dedent(inspect.getsource(scenario)) + f'\n{scenario.__name__}(**{parameters!r})\n'
    subprocess.run([sys.executable, '-c', code], env=env, check=True)


@pytest.mark.parametrize('section', ['core', 'common'])
def test_config_section_is_used(tmp_path: Path, section: str) -> None:
    def check(*, cache_dir: str, deprecation: str, expect_deprecation: bool, config_file: str) -> None:
        import linecache
        import sys
        import warnings
        from pathlib import Path

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            from my.core.core_config import config

        assert config.cache_dir == cache_dir, config.cache_dir
        assert config.disabled_modules == ['my.foo.*'], config.disabled_modules

        deprecations = [w for w in caught if deprecation in str(w.message)]
        assert len(deprecations) == (1 if expect_deprecation else 0), caught
        if expect_deprecation:
            # points at the user's 'common' section, which is what needs renaming
            [w] = deprecations
            assert Path(w.filename).samefile(config_file), w.filename
            if sys.version_info >= (3, 13):  # classes record their first line since 3.13
                assert linecache.getline(w.filename, w.lineno).strip() == 'class common:', w.lineno

    _run(
        tmp_path,
        check,
        section=section,
        cache_dir=str(tmp_path / 'cache'),
        deprecation=DEPRECATION,
        expect_deprecation=section == 'common',
        config_file=str(tmp_path / 'config' / 'my' / 'config.py'),
    )


def test_common_deprecation_as_error_propagates(tmp_path: Path) -> None:
    """
    If the user turns deprecations into errors, the legacy `common` section must not be silently dropped in favour of defaults.
    """

    def check(*, deprecation: str) -> None:
        import re
        import warnings
        from importlib import import_module

        import pytest

        warnings.filterwarnings('error', message=re.escape(deprecation))
        with pytest.raises(Warning, match=re.escape(deprecation)):
            import_module('my.core.core_config')

    _run(tmp_path, check, section='common', deprecation=DEPRECATION)
