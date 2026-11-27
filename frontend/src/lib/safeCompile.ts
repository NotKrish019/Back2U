import type * as THREE from "three";

/**
 * A disposal-safe replacement for `renderer.compileAsync(scene, camera, target)`.
 *
 * three.js's compileAsync polls each material's `currentProgram.isReady()` on a timer. If the
 * scene is disposed before compilation finishes (a route change, or React's dev-mode double
 * mount), the program is gone and that timer throws "Cannot read properties of undefined
 * (reading 'isReady')" outside the promise, where no `.catch` can reach it.
 *
 * This does the same wait (it still uses KHR_parallel_shader_compile, so it never blocks), but it
 * stops as soon as `isDisposed()` is true and treats a material without a program as done.
 * The returned promise always resolves; it never rejects.
 */
export function compileSafely(
  renderer: THREE.WebGLRenderer,
  object: THREE.Object3D,
  camera: THREE.Camera,
  isDisposed: () => boolean,
  targetScene: THREE.Scene | null = null,
): Promise<void> {
  return new Promise((resolve) => {
    let pending: Set<THREE.Material>;
    try {
      pending = renderer.compile(object, camera, targetScene) as unknown as Set<THREE.Material>;
    } catch {
      resolve(); // fall back to compiling at first draw
      return;
    }
    if (!(pending instanceof Set)) { resolve(); return; }
    const parallel = renderer.extensions.has("KHR_parallel_shader_compile");
    const check = () => {
      if (isDisposed()) { resolve(); return; }
      try {
        pending.forEach((m) => {
          const program = (renderer.properties.get(m) as { currentProgram?: { isReady?: () => boolean } }).currentProgram;
          if (!program || typeof program.isReady !== "function" || program.isReady()) pending.delete(m);
        });
      } catch {
        pending.clear();
      }
      if (pending.size === 0) resolve();
      else setTimeout(check, 10);
    };
    if (parallel) check();
    else setTimeout(check, 10);
  });
}
