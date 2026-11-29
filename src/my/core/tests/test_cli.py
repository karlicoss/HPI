import os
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
        ('ENLIGHTEN_ENABLE', 'yes', 'KLOGGY_PROGRESS=enlighten'),
    ],
)
def test_doctor_retired_logging_env_vars(tmp_path: Path, name: str, value: str, hint: str) -> None:
    result = _run_hpi('doctor', 'my.core.cfg', tmp_path=tmp_path, config='count = 1', env={name: value})

    assert result.returncode == 1, result.stderr
    assert f'environment variable {name} is set, but HPI no longer supports it' in result.stderr
    assert hint in result.stderr
