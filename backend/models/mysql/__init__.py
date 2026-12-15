# Aggregate MySQL model imports so Base.metadata registers all tables
from . import user  # noqa: F401
from . import project  # noqa: F401
from . import dict_data  # noqa: F401
from . import image  # noqa: F401
from . import image_group  # noqa: F401
from . import research_group  # noqa: F401
from . import annotation  # noqa: F401
from . import analysis  # noqa: F401
from . import statistics as stats_models  # noqa: F401
from . import compare  # noqa: F401
from . import upload_batch  # noqa: F401
from . import upload_batch_dismiss  # noqa: F401
from . import sbfsem  # noqa: F401
