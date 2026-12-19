# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Shared local vocabulary for labelled fields. No statistical model or network call."""

from functools import lru_cache


@lru_cache(maxsize=1)
def tokenizer():
    import spacy

    return spacy.blank("xx")


def phrases(groups):
    from spacy.matcher import PhraseMatcher

    nlp = tokenizer()
    matcher = PhraseMatcher(nlp.vocab, attr="LOWER")
    for key, forms in groups.items():
        matcher.add(key, [nlp.make_doc(value) for value in forms])
    return matcher


def fields(line, matcher):
    from spacy.util import filter_spans

    return filter_spans(matcher(tokenizer().make_doc(line), as_spans=True))
