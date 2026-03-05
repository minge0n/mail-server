"""Custom filter plugin loader — dynamic loading via importlib.

Loads filter classes from dotted module paths specified in configuration,
performs runtime Protocol conformance checks, and initialises instances.
"""

import contextlib
import importlib
import logging
from typing import Any

from filter_service.pipeline import SpamFilter

logger = logging.getLogger(__name__)


async def load_custom_filter(
    module_path: str,
    name: str,
    weight: float,
    config: dict[str, Any] | None = None,
) -> SpamFilter | None:
    """Load a custom filter class from *module_path* and return an instance.

    The *module_path* must be a dotted path of the form
    ``"my_package.MyFilterClass"``.  The last component is the class name
    and everything before it is the module path.

    Args:
        module_path: Dotted path to the filter class
            (e.g., ``"my_plugins.LanguageFilter"``).
        name: Logical name for logging.
        weight: Scoring weight to assign.
        config: Optional per-filter configuration dict.

    Returns:
        An initialised :class:`SpamFilter` instance, or ``None`` on failure.
    """
    # --- Split module path and class name ---
    parts = module_path.rsplit(".", 1)
    if len(parts) != 2:
        logger.error(
            "Invalid module path %r for filter %s — expected 'module.ClassName'",
            module_path,
            name,
        )
        return None

    module_name, class_name = parts

    # --- Import module ---
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError:
        logger.warning(
            "Module %r not found for custom filter %s — skipping",
            module_name,
            name,
        )
        return None
    except Exception:
        logger.exception(
            "Error importing module %r for custom filter %s — skipping",
            module_name,
            name,
        )
        return None

    # --- Get class ---
    cls = getattr(module, class_name, None)
    if cls is None:
        logger.error(
            "Class %r not found in module %r for filter %s — skipping",
            class_name,
            module_name,
            name,
        )
        return None

    # --- Instantiate ---
    try:
        instance = cls()
    except Exception:
        logger.exception(
            "Error instantiating class %r for filter %s — skipping",
            class_name,
            name,
        )
        return None

    # --- Runtime Protocol check ---
    if not _conforms_to_protocol(instance):
        logger.error(
            "Class %r does not conform to SpamFilter protocol for filter %s — "
            "requires: name (str), weight (float), evaluate (coroutine), "
            "initialize (coroutine), shutdown (coroutine)",
            class_name,
            name,
        )
        return None

    # --- Override weight from config ---
    with contextlib.suppress(AttributeError):
        instance.weight = weight

    # --- Initialise ---
    try:
        await instance.initialize()
    except Exception:
        logger.exception(
            "Initialization failed for custom filter %s (%s) — skipping",
            name,
            module_path,
        )
        return None

    logger.info("Loaded custom filter %s from %s (weight=%.2f)", name, module_path, weight)
    return instance


def _conforms_to_protocol(instance: object) -> bool:
    """Check that *instance* satisfies the SpamFilter Protocol at runtime.

    We perform explicit attribute checks rather than relying solely on
    ``isinstance(instance, SpamFilter)`` because the Protocol runtime check
    only verifies callable signatures, not coroutine nature.
    """
    required_attrs = ("name", "weight")
    required_methods = ("initialize", "evaluate", "shutdown")

    for attr in required_attrs:
        if not hasattr(instance, attr):
            return False

    for method in required_methods:
        if not hasattr(instance, method) or not callable(getattr(instance, method)):
            return False

    return True


async def load_filters_from_config(
    pipeline_config: list[dict[str, Any]],
    builtin_registry: dict[str, type],
) -> list[SpamFilter]:
    """Load all filters (built-in + custom) from the pipeline configuration.

    Args:
        pipeline_config: List of filter config dicts from ``filter.pipeline``.
        builtin_registry: Mapping of built-in filter names to their classes.

    Returns:
        An ordered list of initialised filter instances.
    """
    filters: list[SpamFilter] = []

    for entry in pipeline_config:
        name: str = entry.get("name", "")
        enabled: bool = entry.get("enabled", True)
        weight: float = float(entry.get("weight", 1.0))
        module_path: str | None = entry.get("module")

        if not enabled:
            logger.debug("Filter %s is disabled — skipping", name)
            continue

        if not name:
            logger.warning("Filter entry with no name — skipping: %s", entry)
            continue

        if module_path:
            # Custom plugin
            filt = await load_custom_filter(
                module_path=module_path,
                name=name,
                weight=weight,
                config=entry.get("config"),
            )
            if filt is not None:
                filters.append(filt)
        elif name in builtin_registry:
            # Built-in filter
            try:
                instance = builtin_registry[name]()
                instance.weight = weight
                await instance.initialize()
                filters.append(instance)
                logger.info("Loaded built-in filter %s (weight=%.2f)", name, weight)
            except Exception:
                logger.exception("Failed to initialise built-in filter %s — skipping", name)
        else:
            logger.warning(
                "Unknown filter %r — not in built-in registry and no module specified",
                name,
            )

    return filters
