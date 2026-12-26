"""Loads the model in use of every region from the MLflow server at the given address."""

import logging
import sys

from gridcast.adapters.registry import CHAMPION, Registry
from gridcast.config import load_all_configs
from gridcast.logs import configure_logging

logger = logging.getLogger("gridcast.backup")
configure_logging()

for key, config in load_all_configs().items():
    settings = config.registry.model_copy(update={"tracking_uri": sys.argv[1]})
    registry = Registry(settings)
    if registry.find(CHAMPION) is None:
        logger.info("%s: no model is in use", key)
        continue
    model = registry.load(CHAMPION)
    inputs = len(model.model.feature_names_in_)
    logger.info("%s: version %s loads, it has %d inputs", key, model.version, inputs)
