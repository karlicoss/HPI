"""
[[https://getpocket.com][Pocket]] bookmarks and highlights

Reads JSON exports from [[https://github.com/karlicoss/pockexport][pockexport]].
"""

REQUIRES = [
    'pockexport @ git+https://github.com/karlicoss/pockexport',
]

from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import TYPE_CHECKING, cast

from pockexport import dal

from my.core import Paths, Stats, get_files, stat
from my.core.compat import HPIDeprecationWarning, deprecated
from my.core.error import warn_at_definition


class Config(ABC):
    @property
    @abstractmethod
    def export_path(self) -> Paths:
        """Paths or globs pointing to pockexport JSON files."""
        raise NotImplementedError


def make_config() -> Config:
    from my.config import pocket as user_config

    if hasattr(user_config, 'pockexport'):

        class combined_config(user_config.pockexport, Config):
            pass

        return combined_config()

    warn_at_definition(
        user_config,
        'The flat Pocket config is deprecated. Use my.config.pocket.pockexport.export_path instead.',
        category=HPIDeprecationWarning,
    )
    return cast(Config, user_config())


Article = dal.Article


# todo not sure if should be defensive against empty?
def _dal() -> dal.DAL:
    inputs = get_files(make_config().export_path)
    return dal.DAL(inputs)


def articles() -> Iterable[Article]:
    yield from _dal().articles()


def stats() -> Stats:
    from itertools import chain

    from more_itertools import ilen

    return {
        **stat(articles),
        'highlights': ilen(chain.from_iterable(a.highlights for a in articles())),
    }


# Legacy exports stay available at runtime but are rejected by type checkers.
if not TYPE_CHECKING:
    # HPI discovers providers by their return annotations.
    # Leave the wrapper unannotated so module queries and stats use articles().
    @deprecated(
        'my.pocket.pockexport.get_articles() is deprecated; '
        'use my.pocket.pockexport.articles() instead, wrapped in list() if you need a list',
        category=HPIDeprecationWarning,
    )
    def get_articles():
        return list(articles())
