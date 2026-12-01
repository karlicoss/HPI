REQUIRES = ["ipgeocache @ git+https://github.com/purarue/ipgeocache"]

import warnings

from my.core.compat import HPIDeprecationWarning

from .fallback.via_ip import *

warnings.warn(
    "my.location.via_ip is deprecated, use my.location.fallback.via_ip instead",
    HPIDeprecationWarning,
    skip_file_prefixes=(__file__,),
)
