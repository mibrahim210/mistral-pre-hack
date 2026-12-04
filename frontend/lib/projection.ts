/**
 * Pinhole projection from world NED coordinates (metres) to AirSim image pixels.
 * AirSim camera frame: +X forward, +Y right, +Z down.
 * Quaternion orientation [w, x, y, z] maps camera-frame vectors into world NED.
 */

export type Vec3 = [number, number, number];
export type QuatWxyz = [number, number, number, number];

export interface CameraProjectionParams {
  position: Vec3;
  orientation: QuatWxyz;
  width: number;
  height: number;
  fov_deg: number;
}

export interface ProjectedPixel {
  u: number;
  v: number;
  depth_m: number;
}

export function rotateWorldToCamera(dp: Vec3, q: QuatWxyz): Vec3 {
  const [w, x, y, z] = q;
  const norm = Math.hypot(w, x, y, z);
  if (!Number.isFinite(norm) || norm === 0) {
    return dp;
  }
  // Inverse (conjugate) of unit quaternion: (w, -x, -y, -z)
  const qw = w / norm;
  const qx = -x / norm;
  const qy = -y / norm;
  const qz = -z / norm;

  const [px, py, pz] = dp;
  // t = 2 * cross(q_vec, p)
  const tx = 2 * (qy * pz - qz * py);
  const ty = 2 * (qz * px - qx * pz);
  const tz = 2 * (qx * py - qy * px);

  // v = p + qw * t + cross(q_vec, t)
  const vx = px + qw * tx + (qy * tz - qz * ty);
  const vy = py + qw * ty + (qz * tx - qx * tz);
  const vz = pz + qw * tz + (qx * ty - qy * tx);
  return [vx, vy, vz];
}

export function projectNedToPixel(
  point: Vec3 | null | undefined,
  cam: CameraProjectionParams
): ProjectedPixel | null {
  if (!point || point.length !== 3) return null;
  if (!point.every(Number.isFinite)) return null;
  if (cam.width <= 0 || cam.height <= 0 || cam.fov_deg <= 0 || cam.fov_deg >= 180) {
    return null;
  }

  const dp: Vec3 = [
    point[0] - cam.position[0],
    point[1] - cam.position[1],
    point[2] - cam.position[2],
  ];
  const [vx, vy, vz] = rotateWorldToCamera(dp, cam.orientation);
  if (vx <= 0.5) return null;

  const halfFovRad = ((cam.fov_deg * Math.PI) / 180) / 2;
  const fx = (cam.width / 2) / Math.tan(halfFovRad);
  const fy = fx;

  const u = cam.width / 2 + (fx * vy) / vx;
  const v = cam.height / 2 + (fy * vz) / vx;

  if (!Number.isFinite(u) || !Number.isFinite(v)) return null;
  if (u < 0 || u > cam.width || v < 0 || v > cam.height) return null;

  return { u, v, depth_m: vx };
}

/**
 * Project a world NED point without clipping to viewport bounds (still rejects points behind camera).
 * Useful for drawing polylines/circles clipped cleanly by an SVG <clipPath>.
 */
export function projectNedToPixelRaw(
  point: Vec3 | null | undefined,
  cam: CameraProjectionParams
): ProjectedPixel | null {
  if (!point || point.length !== 3) return null;
  if (!point.every(Number.isFinite)) return null;
  if (cam.width <= 0 || cam.height <= 0 || cam.fov_deg <= 0 || cam.fov_deg >= 180) {
    return null;
  }
  const dp: Vec3 = [
    point[0] - cam.position[0],
    point[1] - cam.position[1],
    point[2] - cam.position[2],
  ];
  const [vx, vy, vz] = rotateWorldToCamera(dp, cam.orientation);
  if (vx <= 0.5) return null;
  const halfFovRad = ((cam.fov_deg * Math.PI) / 180) / 2;
  const fx = (cam.width / 2) / Math.tan(halfFovRad);
  const u = cam.width / 2 + (fx * vy) / vx;
  const v = cam.height / 2 + (fx * vz) / vx;
  if (!Number.isFinite(u) || !Number.isFinite(v)) return null;
  return { u, v, depth_m: vx };
}

/** Sample N ground-plane circle points around an NED center. */
export function sampleCircleNed(
  center: Vec3,
  radiusM: number,
  segments = 64
): Vec3[] {
  const pts: Vec3[] = [];
  for (let i = 0; i <= segments; i += 1) {
    const ang = (2 * Math.PI * i) / segments;
    pts.push([
      center[0] + radiusM * Math.cos(ang),
      center[1] + radiusM * Math.sin(ang),
      center[2],
    ]);
  }
  return pts;
}

/** Sample intermediate points along a 3D segment so near-plane clipping preserves visible portion. */
export function sampleSegmentNed(a: Vec3, b: Vec3, steps = 32): Vec3[] {
  const pts: Vec3[] = [];
  for (let i = 0; i <= steps; i += 1) {
    const t = i / steps;
    pts.push([
      a[0] + (b[0] - a[0]) * t,
      a[1] + (b[1] - a[1]) * t,
      a[2] + (b[2] - a[2]) * t,
    ]);
  }
  return pts;
}

export interface PillPlacementInput {
  id: string;
  x: number;
  y: number;
  width: number;
  height?: number;
  anchorX?: number;
  anchorY?: number;
}

export interface PlacedPill extends PillPlacementInput {
  height: number;
  shifted: boolean;
}

function boxesIntersect(
  ax: number,
  ay: number,
  aw: number,
  ah: number,
  bx: number,
  by: number,
  bw: number,
  bh: number,
  pad = 2
): boolean {
  return (
    Math.abs(ax - bx) < (aw + bw) / 2 + pad &&
    Math.abs(ay - by) < (ah + bh) / 2 + pad
  );
}

/**
 * Push colliding overlay pills vertically by (height + 4) px (try up, then down)
 * so no two pill bounding boxes intersect. Preserves horizontal x and anchor coords.
 */
export function resolvePillCollisions<T extends PillPlacementInput>(
  pills: T[],
  viewHeight: number,
  gapPx = 4
): Array<T & { height: number; shifted: boolean }> {
  const placed: Array<T & { height: number; shifted: boolean }> = [];
  for (const pill of pills) {
    const h = pill.height ?? 22;
    const minY = h / 2 + 4;
    const maxY = viewHeight - h / 2 - 4;
    const clampY = (val: number) => Math.max(minY, Math.min(maxY, val));
    const baseY = clampY(pill.y);
    const step = h + gapPx;

    const collides = (cy: number) =>
      placed.some((p) =>
        boxesIntersect(pill.x, cy, pill.width, h, p.x, p.y, p.width, p.height)
      );

    let finalY = baseY;
    if (collides(finalY)) {
      let found: number | null = null;
      for (let k = 1; k <= 12; k += 1) {
        const up = baseY - k * step;
        if (up >= minY && !collides(up)) {
          found = up;
          break;
        }
        const down = baseY + k * step;
        if (down <= maxY && !collides(down)) {
          found = down;
          break;
        }
      }
      if (found !== null) {
        finalY = found;
      }
    }
    placed.push({
      ...pill,
      y: finalY,
      height: h,
      shifted: Math.abs(finalY - pill.y) > 0.5,
    });
  }
  return placed;
}

/**
 * Bounded linear interpolation between two NED samples.
 * Strictly clamped to [0, 1] and max 1000 ms duration: never extrapolates beyond `to`.
 */
export function interpolateNedLinear(
  from: Vec3,
  to: Vec3,
  elapsedMs: number,
  durationMs = 1000
): Vec3 {
  const dur = Math.min(1000, Math.max(1, durationMs));
  const t = Math.max(0, Math.min(1, elapsedMs / dur));
  return [
    from[0] + (to[0] - from[0]) * t,
    from[1] + (to[1] - from[1]) * t,
    from[2] + (to[2] - from[2]) * t,
  ];
}
