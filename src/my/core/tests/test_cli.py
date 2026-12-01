import os
import re
import sys
from pathlib import Path
from subprocess import CompletedProcess, check_call, run

import pytest


def test_lists_modules() -> None:
    # hack PYTHONUTF8 for windows
    # see  https://github.com/karlicoss/promnesia/issues/274
    # https://memex.zulipchat.com/#narrow/stream/279600-promnesia/topic/indexing.3A.20utf8.28emoji.29.20filenames.20in.20Windows
    # necessary for this test cause emooji is causing trouble
    # TODO need to fix it properly
    env = {
        **os.environ,
        'PYTHONUTF8': '1',
    }
    check_call([sys.executable, '-m', 'my.core', 'modules'], env=env)


def _run_hpi(*args: str, tmp_path: Path, config: str, env: dict[str, str] | None = None) -> CompletedProcess[str]:
    config_dir = tmp_path / 'my' / 'config'
    config_dir.mkdir(parents=True)
    (config_dir / '__init__.py').write_text(config)

    return run(
        [sys.executable, '-m', 'my.core', *args],
        cwd=tmp_path,
        env={**os.environ, 'MY_CONFIG': str(tmp_path), 'PYTHONUTF8': '1', **({} if env is None else env)},
        capture_output=True,
        encoding='utf-8',
        check=False,
    )


@pytest.mark.parametrize(('config', 'expected_exit_code'), [('count = 1', 0), ('count =', 1)])
def test_config_check_exit_code(tmp_path: Path, config: str, expected_exit_code: int) -> None:
    result = _run_hpi('config', 'check', tmp_path=tmp_path, config=config)
    assert result.returncode == expected_exit_code, result.stderr


@pytest.mark.parametrize('doctor_args', [(), ('--skip-config-check',)], ids=['default', 'skip-config-check'])
@pytest.mark.parametrize('cpu_pool', ['4', None], ids=['set', 'unset'])
def test_doctor_retired_env_vars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, doctor_args: tuple[str, ...], cpu_pool: str | None
) -> None:
    if cpu_pool is None:
        monkeypatch.delenv('HPI_CPU_POOL', raising=False)
    else:
        monkeypatch.setenv('HPI_CPU_POOL', cpu_pool)

    result = _run_hpi('doctor', *doctor_args, 'my.core.cfg', tmp_path=tmp_path, config='count = 1')

    error = 'environment variable HPI_CPU_POOL is set, but HPI no longer supports it'
    if cpu_pool is None:
        assert result.returncode == 0, result.stderr
        assert error not in result.stderr
    else:
        assert result.returncode == 1, result.stderr
        assert error in result.stderr
        # the module check still runs before doctor exits
        assert 'my.core.cfg' in result.stderr
        assert 'KONCURRENT_EXECUTOR=processes KONCURRENT_WORKERS=4' in result.stderr
        assert 'https://github.com/karlicoss/HPI/issues/483' in result.stderr


@pytest.mark.parametrize(
    ('name', 'value', 'hint'),
    [
        ('HPI_LOGS', 'debug', 'KLOGGY_LEVEL=my=debug in place of HPI_LOGS=debug'),
        ('LOGGING_COLLAPSE', 'debug', 'there is no replacement'),
        ('COLLAPSE_DEBUG_LOGS', '1', 'there is no replacement'),
        ('ENLIGHTEN_ENABLE', 'yes', 'KLOGGY_PROGRESS=enlighten'),
    ],
)
def test_doctor_retired_logging_env_vars(tmp_path: Path, name: str, value: str, hint: str) -> None:
    result = _run_hpi('doctor', 'my.core.cfg', tmp_path=tmp_path, config='count = 1', env={name: value})

    assert result.returncode == 1, result.stderr
    assert f'environment variable {name} is set, but HPI no longer supports it' in result.stderr
    assert hint in result.stderr


# logs from a process pool worker, which only inherits the environment from hpi, e.g. via forkserver (the default on Linux since Python 3.14)
WORKER_MODULE = """
import multiprocessing
import os

import koncurrent
from kloggy import get_logger

import my.core  # noqa: F401  # like every HPI module, which is what translates the legacy variables

logger = get_logger(__name__)


def _work(x: int) -> int:
    parent = multiprocessing.parent_process()
    assert parent is not None
    logger.debug('worker %d, parent %d', os.getpid(), parent.pid)
    return x


def items() -> list[int]:
    logger.debug('main process %d', os.getpid())
    with koncurrent.map_results(_work, [1, 2]) as results:
        return list(results)
"""


def _query_workerlog(
    *,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    args: tuple[str, ...],
    env: dict[str, str],
    init_hook: str | None,
) -> str:
    for name in list(os.environ):
        # FORCE_COLOR would put colour codes in between the parts matched below
        if name.startswith(('KLOGGY_', 'LOGGING_LEVEL_', '_HPI_LOGGING_LEVEL_')) or name == 'FORCE_COLOR':
            monkeypatch.delenv(name)

    overlay = tmp_path / 'overlay'
    (overlay / 'my').mkdir(parents=True)
    (overlay / 'my' / 'workerlog.py').write_text(WORKER_MODULE)
    if init_hook is not None:
        (overlay / 'my' / '_init_hook.py').write_text(init_hook)
    existing = os.environ.get('PYTHONPATH')
    pythonpath = str(overlay) if existing is None else os.pathsep.join([str(overlay), existing])

    result = _run_hpi(
        *args,
        'query',
        'my.workerlog.items',
        tmp_path=tmp_path,
        config='',
        env={
            **env,
            'PYTHONPATH': pythonpath,
            'KONCURRENT_EXECUTOR': 'processes',
            'KONCURRENT_WORKERS': '2',
        },
    )
    assert result.returncode == 0, result.stderr
    return result.stderr


def _worker_lines(stderr: str) -> list[tuple[int, int]]:
    return [
        (int(m[1]), int(m[2])) for m in re.finditer(r'DEBUG .* my\.workerlog .*\] worker (\d+), parent (\d+)', stderr)
    ]


@pytest.mark.parametrize(
    ('args', 'env', 'shown'),
    [
        ((), {}, False),
        (('--debug',), {}, True),
        # the flag beats an inherited entry for my
        (('--debug',), {'KLOGGY_LEVEL': 'my=warning'}, True),
        (('--debug',), {'LOGGING_LEVEL_HPI': 'warning'}, True),
        # legacy variables, translated into KLOGGY_LEVEL entries
        ((), {'LOGGING_LEVEL_HPI': 'debug'}, True),
        ((), {'LOGGING_LEVEL_my_workerlog': 'debug'}, True),
        ((), {'LOGGING_LEVEL_my.workerlog': 'debug'}, True),
        # the user's own KLOGGY_LEVEL beats them
        ((), {'LOGGING_LEVEL_HPI': 'debug', 'KLOGGY_LEVEL': 'my=info'}, False),
    ],
)
def test_debug_in_process_workers(
    *, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: tuple[str, ...], env: dict[str, str], shown: bool
) -> None:
    stderr = _query_workerlog(tmp_path=tmp_path, monkeypatch=monkeypatch, args=args, env=env, init_hook=None)

    lines = _worker_lines(stderr)
    main_line = re.search(r'DEBUG .* my\.workerlog .*\] main process \d+', stderr)
    if shown:
        assert len(lines) == 2, stderr
        assert all(pid != parent for pid, parent in lines)
        # workers inherit the environment, so also check the main process, which reads it first
        assert main_line is not None, stderr
    else:
        assert lines == [], stderr
        assert main_line is None, stderr

    # once from the main process, rather than again from each worker
    expected_warnings = sum(name.startswith('LOGGING_LEVEL_') for name in env)
    assert stderr.count('HPIDeprecationWarning: LOGGING_LEVEL_') == expected_warnings, stderr


def test_debug_with_logger_before_main(*, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # creates a logger before main() runs, so kloggy has read KLOGGY_LEVEL before --debug appends my=debug
    init_hook = "from kloggy import get_logger\n\nget_logger('my.inithook')\n"
    stderr = _query_workerlog(
        tmp_path=tmp_path, monkeypatch=monkeypatch, args=('--debug',), env={}, init_hook=init_hook
    )

    assert re.search(r'DEBUG .* my\.workerlog .*\] main process \d+', stderr), stderr
    assert len(_worker_lines(stderr)) == 2, stderr
