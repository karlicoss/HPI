import warnings

from my.core.compat import HPIDeprecationWarning

from .fallback.via_home import *

warnings.warn(
    "my.location.home is deprecated, use my.location.fallback.via_home instead, or estimate locations using the higher-level my.location.fallback.all.estimate_location",
    HPIDeprecationWarning,
    skip_file_prefixes=(__file__,),
)
