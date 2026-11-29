import tomllib
from pathlib import Path

import jedi

REPO = Path(__file__).parent.parent
SRC = REPO / "src"

with (REPO / "pyproject.toml").open("rb") as fo:
    pyproject = tomllib.load(fo)
GITHUB = pyproject["project"]["urls"]["Homepage"]
assert isinstance(GITHUB, str), GITHUB
assert GITHUB.startswith("https://github.com/"), GITHUB

project = jedi.Project(SRC)


def github_link(name: str) -> str:
    completions = list(project.complete_search(name, all_scopes=True))
    assert len(completions) == 1, f"github_link({name!r}): expected one completion, got {completions}"
    [c] = completions
    gotos = c.goto()
    assert len(gotos) == 1, f"github_link({name!r}): expected one definition, got {gotos}"
    [c] = gotos
    assert c.module_path is not None, f"github_link({name!r}): resolved to {c} with no module_path"
    mpath = Path(c.module_path)
    assert mpath.is_relative_to(SRC), (
        f"github_link({name!r}): resolved to {mpath} outside {SRC} (likely re-exported from an external package)"
    )
    assert c.line is not None, f"github_link({name!r}): resolved to {c} with no line number"
    rpath = mpath.relative_to(SRC)
    return f"{GITHUB}/blob/master/src/{rpath}#L{c.line}"
