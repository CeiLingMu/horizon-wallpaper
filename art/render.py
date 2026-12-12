"""Render the bundled landscape. Build-time dependencies: numpy and Pillow."""
from pathlib import Path

import numpy as np
from PIL import Image


def render():
    width, height = 3840, 2160
    rng = np.random.default_rng(2077)
    x = np.arange(width, dtype=np.float32)[None, :] / height
    y = np.arange(height, dtype=np.float32)[:, None] / height
    dx, dy = x - 1.06, y - 0.38
    distance = np.hypot(dx, dy)

    def color(values):
        return np.array(values, dtype=np.float32)

    def blend(canvas, rgb, alpha):
        alpha = np.clip(alpha, 0, 1)[..., None]
        return canvas * (1 - alpha) + rgb * alpha

    # Dust at the horizon and light scattered around the planet.
    sky = color([13, 19, 33]) + np.exp(-((y - .62) / .24) ** 2)[..., None] * color([92, 53, 48])
    sky = sky + np.exp(-distance * 5)[..., None] * color([62, 31, 15])
    sy = rng.integers(0, int(height * .53), 1600)
    sx = rng.integers(0, width, len(sy))
    sky[sy, sx] += rng.gamma(1.1, 19, len(sy))[:, None]

    # An inclined annulus. The far half passes behind the planet.
    angle = -.24
    along = dx * np.cos(angle) + dy * np.sin(angle)
    across = dy * np.cos(angle) - dx * np.sin(angle)
    ring_radius = np.hypot(along, across / .20)
    bands = .53 + .23 * np.sin(ring_radius * 380) + .12 * np.sin(ring_radius * 1740)
    bands *= 1 - .94 * np.exp(-((ring_radius - .352) / .005) ** 2)
    alpha = np.clip((ring_radius - .259) * 800, 0, 1) * np.clip((.402 - ring_radius) * 500, 0, 1) * bands
    rings = color([224, 179, 143])
    sky = blend(sky, rings, alpha * (across < 0))

    radius = .194
    nx, ny = dx / radius, dy / radius
    nz = np.sqrt(np.maximum(0, 1 - nx * nx - ny * ny))
    light = np.maximum(0, -.77 * nx - .48 * ny + .24 * nz)
    latitude = ny * .92 + nx * .23 + nz * .21
    clouds = .068 * np.sin(32 * latitude + .7 * np.sin(nx * 7)) + .035 * np.sin(115 * latitude)
    planet = color([40, 39, 49]) + (light ** .8 * (1 + clouds))[..., None] * color([184, 122, 85])
    planet += ((1 - nz) ** 5 * light)[..., None] * color([38, 32, 24])
    sky = blend(sky, planet, (radius - distance) * height + .5)
    sky = blend(sky, rings, alpha * (across >= 0))

    # Layered silhouettes use independently seeded terrain at six spatial scales.
    for base, amplitude, rgb in [
        (.60, .055, [104, 76, 80]), (.64, .074, [85, 66, 74]),
        (.70, .090, [62, 54, 66]), (.79, .12, [40, 39, 51]),
        (.90, .15, [24, 27, 38]),
    ]:
        ridge = np.full(width, base)
        for knots, weight in [(7, 1), (24, .40), (68, .17), (172, .075), (460, .03), (1060, .013)]:
            ridge += amplitude * weight * np.interp(x[0], np.linspace(0, width / height, knots), rng.uniform(-1, 1, knots))
        depth = y - ridge.astype(np.float32)
        face = color(rgb) + np.exp(-np.maximum(depth, 0) * 27)[..., None] * color([10, 5, 4])
        sky = blend(sky, face, depth * height + .5)

    sky += rng.normal(0, .65, (height, width)).astype(np.float32)[..., None]
    dest = Path(__file__).resolve().parents[1] / "Horizon/assets/horizon.png"
    Image.fromarray(np.clip(sky, 0, 255).astype(np.uint8)).save(dest)


if __name__ == "__main__":
    render()
