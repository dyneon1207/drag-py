# coding: utf-8

from graph import Subgraph
from layering import LpmLayering


def rank(g: Subgraph):
    """Compatibility wrapper for the migrated :class:`LpmLayering` class."""

    return LpmLayering().run(g)
