"""Convert the official AgileX LIMO meshes into MuJoCo-sized visual meshes.

Source: https://github.com/agilexrobotics/limo_ros2 (limo_description/meshes).
The official STL files are in millimetres and very dense (base: 756k faces),
so they are decimated and rescaled to metres. Collision geometry is NOT taken
from these meshes; it follows the URDF primitives (see model.py).

Usage: python -m robots.limo.build_assets [--src <limo_description dir>]
"""
from pathlib import Path
import argparse
import hashlib
import json

import fast_simplification
import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
DEFAULT_SRC = HERE.parents[3] / "third_party/limo_ros2/limo_description"
# The roof-mounted lidar/camera (face centroids above 190 mm) is a thin,
# separate part that global quadric decimation collapses; decimate it apart.
BANDS = {"limo_base": [(None, 190.0, 0.90), (190.0, None, 0.70)],
         "limo_wheel": [(None, None, 0.90)]}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _decimate(mesh, bands):
    zc = mesh.triangles_center[:, 2]
    parts = []
    for lo, hi, reduction in bands:
        keep = np.ones(len(zc), bool)
        if lo is not None:
            keep &= zc > lo
        if hi is not None:
            keep &= zc <= hi
        part = mesh.submesh([np.where(keep)[0]], append=True)
        v, f = fast_simplification.simplify(part.vertices, part.faces, target_reduction=reduction, agg=5)
        parts.append(trimesh.Trimesh(v, f, process=False))
    return trimesh.util.concatenate(parts)


def build(src=DEFAULT_SRC, out=HERE / "assets"):
    src, out = Path(src), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"source_repo": "https://github.com/agilexrobotics/limo_ros2",
                "source_dir": str(src), "unit_conversion": "mm -> m", "meshes": {}}
    for name, bands in BANDS.items():
        stl = src / "meshes" / f"{name}.stl"
        mesh = trimesh.load(stl, force="mesh")
        mesh.merge_vertices()
        reduced = _decimate(mesh, bands)
        reduced.apply_scale(1e-3)
        dst = out / f"{name}.stl"
        reduced.export(dst)
        manifest["meshes"][name] = {
            "source": str(stl), "source_sha256": sha256(stl), "source_faces": int(len(mesh.faces)),
            "faces": int(len(reduced.faces)), "bounds_m": np.round(reduced.bounds, 4).tolist(),
            "sha256": sha256(dst)}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(DEFAULT_SRC))
    print(json.dumps(build(ap.parse_args().src), indent=2))
