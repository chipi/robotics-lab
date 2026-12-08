"""scene.json's floor and boxes as static MuJoCo geoms (RFC-0037): the scene the 2D world reads, for the MuJoCo world to stand in.

    spec = mj_scene.scene_spec(boxes, bounds)        # or add_scene(spec, boxes, bounds) into the robot's spec
    text = mj_scene.scene_mjcf(boxes, bounds)        # the same as MJCF

`boxes` are world.Box (name, cx, cy, z0, z1, hx, hy, yaw), as World takes them. A box is a box geom of half-sizes (hx, hy, (z1 - z0) / 2)
about (cx, cy, (z0 + z1) / 2), turned by yaw about z. Boxes below the floor (the stairwell's steps) are kept: they are in the scene,
and the floor plane hides them as it does in the 2D world."""

import math

import mujoco


def add_scene(spec: "mujoco.MjSpec", boxes: list, bounds: list | None = None) -> None:
    """The floor and every box as static geoms of the spec's world body. Default contact bits (1 and 1): the robot's geoms (contype 2)
    collide with these and not with each other."""
    if bounds is not None:
        x0, x1, y0, y1 = bounds
        centre, half = [(x0 + x1) / 2, (y0 + y1) / 2, 0.0], [(x1 - x0) / 2, (y1 - y0) / 2, 0.1]
    else:
        centre, half = [0.0, 0.0, 0.0], [5.0, 5.0, 0.1]
    # a plane collides everywhere; its size is only what a renderer draws
    spec.worldbody.add_geom(name="floor", type=mujoco.mjtGeom.mjGEOM_PLANE, pos=centre, size=half, rgba=[0.85, 0.85, 0.82, 1.0])
    for b in boxes:
        spec.worldbody.add_geom(name=b.name, type=mujoco.mjtGeom.mjGEOM_BOX, pos=[b.cx, b.cy, (b.z0 + b.z1) / 2],
                                size=[b.hx, b.hy, (b.z1 - b.z0) / 2], quat=[math.cos(b.yaw / 2), 0.0, 0.0, math.sin(b.yaw / 2)],
                                rgba=[0.55, 0.55, 0.6, 1.0])


def scene_spec(boxes: list, bounds: list | None = None) -> "mujoco.MjSpec":
    spec = mujoco.MjSpec()
    add_scene(spec, boxes, bounds)
    return spec


def scene_mjcf(boxes: list, bounds: list | None = None) -> str:
    return scene_spec(boxes, bounds).to_xml()
