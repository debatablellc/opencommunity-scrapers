"""extract/extractors/phrases.py — TF-IDF key phrase extraction (requires scikit-learn)."""
from __future__ import annotations
import logging
import re

log = logging.getLogger(__name__)


class KeyPhraseExtractor:
    def extract(self, text: str, n: int = 15) -> list[str]:
        """Return top N key phrases by TF-IDF across sentence chunks. Returns [] if scikit-learn unavailable."""
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
        except ImportError:
            log.debug("scikit-learn not installed; skipping key_phrases")
            return []

        sentences = [s.strip() for s in re.split(r"[.\n]+", text) if len(s.strip()) > 20]
        if len(sentences) < 3:
            return []
        sentences = sentences[:300]

        try:
            vec = TfidfVectorizer(
                ngram_range=(1, 3), stop_words="english",
                max_features=1000, min_df=1, sublinear_tf=True,
            )
            tfidf = vec.fit_transform(sentences)
            scores = tfidf.sum(axis=0).A1
            feature_names = vec.get_feature_names_out()
            top_indices = scores.argsort()[-(n * 2):][::-1]
            phrases = [feature_names[i] for i in top_indices if len(feature_names[i]) >= 4]
            return phrases[:n]
        except Exception as exc:
            log.debug("key_phrases extraction failed: %s", exc)
            return []
