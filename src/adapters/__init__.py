"""Legal source adapters for OSEE Learning Hub."""

from src.adapters.bbc_rss_adapter import BBCRSSAdapter
from src.adapters.doaj_adapter import DOAJAdapter
from src.adapters.gutenberg_adapter import GutenbergAdapter
from src.adapters.openalex_adapter import OpenAlexAdapter
from src.adapters.sibi_adapter import SIBIKemendikbudAdapter
from src.adapters.voa_rss_adapter import VOARSSAdapter
from src.adapters.wikibooks_adapter import WikibooksAdapter
from src.adapters.wikipedia_adapter import SimpleWikipediaAdapter
from src.adapters.youtube_adapter import YouTubeEmbedAdapter

__all__ = [
    "BBCRSSAdapter",
    "DOAJAdapter",
    "GutenbergAdapter",
    "OpenAlexAdapter",
    "SIBIKemendikbudAdapter",
    "SimpleWikipediaAdapter",
    "VOARSSAdapter",
    "WikibooksAdapter",
    "YouTubeEmbedAdapter",
]
