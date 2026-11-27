let cached: boolean | null = null;

/**
 * Whether this browser can create a WebGL context. Shared and cached because creating a
 * context is expensive (~100+ ms) and the homepage alone has four 3D scenes that each
 * used to create (and leak) their own throwaway context just to ask this.
 */
export function hasWebGL(): boolean {
  if (cached !== null) return cached;
  try {
    const c = document.createElement("canvas");
    const gl = window.WebGLRenderingContext ? c.getContext("webgl2") || c.getContext("webgl") : null;
    cached = !!gl;
    // free the probe's GPU context right away instead of waiting for garbage collection
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
  } catch {
    cached = false;
  }
  return cached;
}
