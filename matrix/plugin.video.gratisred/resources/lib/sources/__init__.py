# -*- coding: utf-8 -*-

import importlib.util
import os
import pkgutil
import sys

from six import PY2

from resources.lib.modules import log_utils

__all__ = [x[1] for x in os.walk(os.path.dirname(__file__))][0]


def _load_provider(finder, module_name):
    """Same steps load_module() took. Python 3.15 (Kodi 23) removed that wrapper."""
    spec = finder.find_spec(module_name)
    if spec is None or getattr(spec, 'loader', None) is None:
        raise ImportError(module_name)
    module = sys.modules.get(module_name)
    if module is None:
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            if sys.modules.get(module_name) is module:
                del sys.modules[module_name]
            raise
        return module
    spec.loader.exec_module(module)
    return sys.modules.get(module_name, module)


def sources():
    sourceDict = []
    for i in __all__:
        for loader, module_name, is_pkg in pkgutil.walk_packages([os.path.join(os.path.dirname(__file__), i)]):
            if is_pkg:
                continue
            try:
                if PY2:
                    module = loader.find_module(module_name).load_module(module_name)
                else:
                    module = _load_provider(loader, module_name)
                sourceDict.append((module_name, module.source()))
            except Exception as e:
                log_utils.log('Provider loading Error - "%s" : %s' % (module_name, e), 1)
    return sourceDict


