"""Legal source adapters for OSEE Learning Hub."""

from src.adapters.bbc_rss_adapter import BBCRSSAdapter
from src.adapters.curated_catalog_adapter import Curated50CatalogAdapter
from src.adapters.doaj_adapter import DOAJAdapter
from src.adapters.gutenberg_adapter import GutenbergAdapter
from src.adapters.librivox_adapter import LibriVoxAdapter
from src.adapters.openalex_adapter import OpenAlexAdapter
from src.adapters.sibi_adapter import SIBIKemendikbudAdapter
from src.adapters.voa_rss_adapter import VOARSSAdapter
from src.adapters.wikibooks_adapter import WikibooksAdapter
from src.adapters.wikipedia_adapter import SimpleWikipediaAdapter
from src.adapters.youtube_adapter import YouTubeEmbedAdapter

__all__ = [
    "BBCRSSAdapter",
    "Curated50CatalogAdapter",
    "DOAJAdapter",
    "GutenbergAdapter",
    "LibriVoxAdapter",
    "OpenAlexAdapter",
    "SIBIKemendikbudAdapter",
    "SimpleWikipediaAdapter",
    "VOARSSAdapter",
    "WikibooksAdapter",
    "YouTubeEmbedAdapter",
]
