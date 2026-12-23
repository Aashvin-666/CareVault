from sqlalchemy import select

from app.models import DatasetRegistry, MedicineCatalog
from app.services.datasets.governance import CATALOG_ELIGIBLE

_STATES = ", ".join(f"'{s}'" for s in sorted(CATALOG_ELIGIBLE))
APPROVED_IDS_SQL = (
    "SELECT dataset_id FROM dataset_registry "
    f"WHERE kind = 'catalogue' AND zone = 'approved' AND licence_state IN ({_STATES})"
)


def approved_dataset_ids():
    return select(DatasetRegistry.dataset_id).where(
        DatasetRegistry.kind == "catalogue",
        DatasetRegistry.zone == "approved",
        DatasetRegistry.licence_state.in_(sorted(CATALOG_ELIGIBLE)),
    )


def approved_clause():
    return MedicineCatalog.source_dataset.in_(approved_dataset_ids())
