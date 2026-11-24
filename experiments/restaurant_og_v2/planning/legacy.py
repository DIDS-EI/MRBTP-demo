"""只读加载已签名后端；provider 明确保留 legacy 执行边界。"""
from contextlib import contextmanager
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def load_module(relative):
    path = ROOT / relative
    name = "_architecture_legacy_" + relative.replace("/", "_").replace(".", "_")
    if name in sys.modules:
        return sys.modules[name]
    sys.dont_write_bytecode = True
    for folder in (ROOT / "baseline", path.parent, ROOT):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return module


@contextmanager
def redirected(module, **values):
    old = {key: getattr(module, key) for key in values}
    try:
        for key, value in values.items():
            setattr(module, key, value)
        yield module
    finally:
        for key, value in old.items():
            setattr(module, key, value)


class RestaurantProvider:
    backend = "legacy_pass_through"

    def assemble(self, task_id):
        runtime = load_module("runtime.py")
        return runtime.assemble(runtime.load_task(task_id))

    def run(self, task_id, output):
        return load_module("runtime.py").run(task_id, output=output)

    def plan(self, task_id):
        runtime = load_module("runtime.py")
        return runtime.scripts(runtime.load_task(task_id))
