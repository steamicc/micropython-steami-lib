from im34dt05 import device
from im34dt05.const import SLOT_AUTO
from im34dt05.device import IMP34DT05, compute_rms, db_spl_from_dbfs, rms_to_dbfs

__all__ = [
    "IMP34DT05",
    "SLOT_AUTO",
    "compute_rms",
    "db_spl_from_dbfs",
    "rms_to_dbfs",
]

# Only in a firmware built with IM34DT05_DIAG.
if hasattr(device, "compute_dominant_frequency"):
    compute_dominant_frequency = device.compute_dominant_frequency
    __all__ += ["compute_dominant_frequency"]
