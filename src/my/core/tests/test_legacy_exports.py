import ast
from pathlib import Path

import pytest

from my.core.compat import HPIDeprecationWarning


def test_deprecated_uses_hpi_category() -> None:
    """
    Every `deprecated()` in HPI must pass `category=HPIDeprecationWarning`.
    Python hides the default `DeprecationWarning` unless the deprecated call comes from `__main__`.
    """
    my_root = Path(__file__).parents[2]
    found = 0
    bare: list[str] = []
    for path in sorted(my_root.rglob('*.py')):
        # Parse bytes so the source encoding doesn't depend on the locale (e.g. cp1252 on Windows).
        for node in ast.walk(ast.parse(path.read_bytes())):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Attribute):
                name = func.attr
            elif isinstance(func, ast.Name):
                name = func.id
            else:
                continue
            if name != 'deprecated':
                continue
            found += 1
            category = next((kw.value for kw in node.keywords if kw.arg == 'category'), None)
            if not (isinstance(category, ast.Name) and category.id == HPIDeprecationWarning.__name__):
                bare.append(f'{path.relative_to(my_root.parent)}:{node.lineno}')
    assert found > 0
    assert bare == []


def _call_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return None


def _message_text(node: ast.Call) -> str:
    """
    Literal text of the call's message, including the literal parts of an f-string.
    The message is the first argument, or the second for warn_at_definition(), which takes what to point at first.
    """
    index = 1 if _call_name(node) == 'warn_at_definition' else 0
    if len(node.args) <= index:
        return ''
    return ''.join(
        n.value for n in ast.walk(node.args[index]) if isinstance(n, ast.Constant) and isinstance(n.value, str)
    )


def test_deprecation_warnings_use_hpi_category() -> None:
    """
    Every warning in HPI saying something is deprecated must be an `HPIDeprecationWarning`,
      e.g. `warnings.warn(..., HPIDeprecationWarning)` or `warn_at_definition(..., category=HPIDeprecationWarning)`,
      so users can filter all of them in one place.
    """
    my_root = Path(__file__).parents[2]
    found = 0
    other: list[str] = []
    for path in sorted(my_root.rglob('*.py')):
        if 'tests' in path.relative_to(my_root).parts:
            # e.g. pytest.warns(match=...) and filterwarnings markers mention deprecations too
            continue
        # Parse bytes so the source encoding doesn't depend on the locale (e.g. cp1252 on Windows).
        for node in ast.walk(ast.parse(path.read_bytes())):
            if not isinstance(node, ast.Call):
                continue
            name = _call_name(node)
            if name not in {'warn', 'warn_at_definition', 'low', 'medium', 'high'}:
                continue
            if 'deprecat' not in _message_text(node).lower():
                continue
            found += 1
            categories = [*node.args[1:2], *(kw.value for kw in node.keywords if kw.arg == 'category')]
            # either a bare name or an attribute, e.g. compat.HPIDeprecationWarning
            names = [
                c.id if isinstance(c, ast.Name) else c.attr if isinstance(c, ast.Attribute) else None
                for c in categories
            ]
            if HPIDeprecationWarning.__name__ not in names:
                other.append(f'{path.relative_to(my_root.parent)}:{node.lineno}')
    assert found > 0
    assert other == []


def test_legacy_pathish_imports() -> None:
    """Old annotations and isinstance checks keep working, with warnings at the importing code."""
    with pytest.warns(
        HPIDeprecationWarning, match=r'my\.core\.PathIsh is deprecated; use pathlib.Path \| str'
    ) as core_warnings:
        from my.core import PathIsh  # type: ignore[attr-defined]  # ty: ignore[missing-module-member]

    with pytest.warns(
        HPIDeprecationWarning, match=r'my\.core\.common\.PathIsh is deprecated; use pathlib.Path \| str'
    ) as common_warnings:
        from my.core.common import PathIsh as CommonPathIsh  # type: ignore[attr-defined]  # ty: ignore[missing-module-member]

    assert PathIsh == CommonPathIsh == Path | str
    assert isinstance(Path('export.json'), PathIsh)
    assert isinstance('export.json', CommonPathIsh)
    assert not isinstance(['export.json'], PathIsh)
    assert all(warning.filename == __file__ for warning in [*core_warnings, *common_warnings])


def test_legacy_stdlib_imports() -> None:
    """The standard-library names `my.core` used to re-export are still the originals, with warnings at the importing code."""
    import dataclasses

    with pytest.warns(
        HPIDeprecationWarning, match=r'my\.core\.Path is deprecated; use pathlib\.Path instead'
    ) as path_warnings:
        from my.core import Path as CorePath  # type: ignore[attr-defined]  # ty: ignore[missing-module-member]

    with pytest.warns(
        HPIDeprecationWarning, match=r'my\.core\.dataclass is deprecated; use dataclasses\.dataclass instead'
    ) as dataclass_warnings:
        from my.core import dataclass  # type: ignore[attr-defined]  # ty: ignore[missing-module-member]

    assert CorePath is Path
    assert dataclass is dataclasses.dataclass
    assert all(warning.filename == __file__ for warning in [*path_warnings, *dataclass_warnings])


def test_legacy_mcachew_call() -> None:
    """Using the legacy decorator warns at the caller and still produces a working decorated function."""
    from my.core.common import mcachew  # type: ignore[attr-defined]  # ty: ignore[missing-module-member]

    with pytest.warns(HPIDeprecationWarning, match=r'use my\.core\.cachew\.mcachew instead') as caught:

        @mcachew(cache_path=None)
        def values() -> list[int]:
            return [1, 2]

    assert list(values()) == [1, 2]
    assert caught.pop(HPIDeprecationWarning).filename == __file__


def test_legacy_unique_everseen_call() -> None:
    """Calling the wrapper through its legacy name warns at the caller and still deduplicates."""
    from my.core.common import unique_everseen  # type: ignore[attr-defined]  # ty: ignore[missing-module-member]

    def values() -> list[int]:
        return [1, 2, 1]

    with pytest.warns(HPIDeprecationWarning, match=r'use more_itertools\.unique_everseen instead') as caught:
        assert list(unique_everseen(values)) == [1, 2]

    assert caught.pop(HPIDeprecationWarning).filename == __file__


@pytest.mark.parametrize('name', ['low', 'medium', 'high'])
def test_legacy_core_warnings_helpers(name: str) -> None:
    """The deprecated `my.core.warnings` helpers still warn, and both warnings point at the caller."""
    import warnings

    from my.core import warnings as core_warnings

    helper = getattr(core_warnings, name)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        helper('some note')
    assert [(w.category, w.filename) for w in caught] == [
        (HPIDeprecationWarning, __file__),
        (UserWarning, __file__),
    ], caught
    assert f'my.core.warnings.{name} is deprecated' in str(caught[0].message)
    assert caught[0].lineno == caught[1].lineno
