"""场景构建与初始化；build(None) 只在内存编译，不推进物理或写旧产物。"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
import hashlib
import json
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = ROOT / "outputs" / "reorganized"


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def safe_output(out):
    path = Path(out).expanduser().resolve()
    if path == ROOT or path in ROOT.parents:
        raise ValueError("输出目录不能是原工程或其上级")
    if path.is_relative_to(ROOT) and not path.is_relative_to(OUTPUT_ROOT.resolve()):
        raise ValueError("工程内输出仅允许 outputs/reorganized，禁止覆盖旧源码或证据")
    return path


def absolute_assets(xml, source):
    root = ET.fromstring(xml)
    compiler = root.find("compiler")
    for element in root.iter():
        name = element.get("file")
        if not name:
            continue
        folder = "meshdir" if element.tag == "mesh" else "texturedir" if element.tag == "texture" else None
        base = source.parent
        if folder and compiler is not None and compiler.get(folder):
            base = (base / compiler.get(folder)).resolve()
        element.set("file", str((base / name).resolve()))
    return ET.tostring(root, encoding="unicode")


def asset_dependencies(xml):
    root = ET.fromstring(xml)
    compiler = root.find("compiler")
    paths = []
    for element in root.iter():
        if not element.get("file"):
            continue
        path = Path(element.get("file"))
        if not path.is_absolute():
            key = "meshdir" if element.tag == "mesh" else "texturedir"
            folder = compiler.get(key, "") if compiler is not None else ""
            path = Path(folder) / path
        paths.append(path.resolve())
    return [{"path": str(p), "exists": p.is_file(), "external": not p.is_relative_to(ROOT)}
            for p in sorted(set(paths))]


@dataclass
class SceneSpec:
    xml: str
    spec: dict
    manifest: dict
    xml_path: Path | None = None
    model: object = field(default=None, repr=False)

    def compile(self):
        import mujoco
        if self.model is None:
            self.model = mujoco.MjModel.from_xml_string(self.xml)
        return self.model

    @property
    def dimensions(self):
        m = self.compile()
        return {key: int(getattr(m, key)) for key in ("nq", "nv", "nu", "nbody", "ngeom", "nmesh", "neq")}

    def publish(self, out):
        out = safe_output(out)
        out.mkdir(parents=True, exist_ok=True)
        self.manifest.update(dimensions=self.dimensions, xml_sha256=hashlib.sha256(self.xml.encode()).hexdigest())
        files = {"scene.xml": self.xml, "scene_spec.json": json.dumps(self.spec, ensure_ascii=False, indent=2),
                 "scene_manifest.json": json.dumps(self.manifest, ensure_ascii=False, indent=2)}
        for name, content in files.items():
            path = out / name
            if path.exists():
                if path.read_text() != content:
                    raise FileExistsError(f"保留已有产物，拒绝覆盖 {path}")
            else:
                with path.open("x") as stream:
                    stream.write(content)
        self.xml_path = out / "scene.xml"
        return self


class Scene(ABC):
    @abstractmethod
    def build(self, out=None) -> SceneSpec:
        raise NotImplementedError

    def initialize(self, scene_spec, data=None):
        import mujoco
        model = scene_spec.compile()
        data = data if data is not None else mujoco.MjData(model)
        mujoco.mj_resetData(model, data)
        mujoco.mj_forward(model, data)
        return data
