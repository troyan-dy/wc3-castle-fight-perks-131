"""Flat Warcraft III models for the icons used in the draft."""
import json
from pathlib import Path, PureWindowsPath

from downgrade_formats import _import_wc3mcp_mdx


def river_models(data_dir: Path) -> dict[str, bytes]:
    mdx = _import_wc3mcp_mdx()
    extent = {"bounds_radius": 45, "minimum": [-28, -34, 0], "maximum": [28, 34, 8]}
    layer = {"filter_mode": 2, "flags": 0x31, "texture_id": 0, "texture_animation_id": mdx.NO_ID,
             "coord_id": 0, "alpha": 1, "tracks": []}
    plane = {
        "vertices": [-28, -34, 8, 28, -34, 8, 28, 34, 8, -28, 34, 8],
        "uvs": [[0, 1, 1, 1, 1, 0, 0, 0]], "normals": [0, 0, 1] * 4,
        "face_types": [4], "face_groups": [6], "faces": [0, 1, 2, 0, 2, 3],
        "vertex_groups": [0] * 4, "matrix_groups": [1], "matrix_indices": [0],
        "material_id": 0, "selection_group": 0, "selection_flags": 4,
        "extent": extent, "sequence_extents": [extent],
    }
    models = {}
    for path in json.loads((data_dir / "river_icons.json").read_text("utf-8")):
        name = PureWindowsPath(path).stem
        models["River\\" + name + ".mdx"] = mdx.serialize({"version": 800, "chunks": [
            ("MODL", dict(extent, name=name, animation_file="", blend_time=0)),
            ("SEQS", [dict(extent, name="Stand", interval=[0, 1000], move_speed=0, flags=0,
                           rarity=0, sync_point=0)]),
            ("MTLS", [{"priority_plane": 0, "flags": 0, "layers": [layer]}]),
            ("TEXS", [{"replaceable_id": 0, "path": path, "flags": 0}]),
            ("GEOS", [plane]),
            ("BONE", [{"name": "Root", "object_id": 0, "parent_id": mdx.NO_ID, "flags": 256,
                       "tracks": [], "geoset_id": 0, "geoset_animation_id": mdx.NO_ID}]),
            ("PIVT", [[0, 0, 0]]),
        ]})
    return models
