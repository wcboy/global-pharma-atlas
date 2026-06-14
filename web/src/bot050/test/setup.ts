import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// jsdom doesn't implement ResizeObserver; @xyflow/react (and a handful
// of other libs that watch element size for layout) blow up on import
// without it. A no-op stub is enough — layout effects just don't fire,
// which suits unit tests that don't measure real geometry.
class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}
if (!globalThis.ResizeObserver) {
  (globalThis as { ResizeObserver: typeof ResizeObserver }).ResizeObserver =
    ResizeObserverStub as unknown as typeof ResizeObserver;
}

// sigma checks for WebGL globals during module initialization. jsdom has the
// canvas element type but not browser WebGL constructors.
class WebGLRenderingContextStub {}
class WebGL2RenderingContextStub extends WebGLRenderingContextStub {}
const webglGlobal = globalThis as typeof globalThis & {
  WebGLRenderingContext?: typeof WebGLRenderingContext;
  WebGL2RenderingContext?: typeof WebGL2RenderingContext;
};
if (!webglGlobal.WebGLRenderingContext) {
  webglGlobal.WebGLRenderingContext =
    WebGLRenderingContextStub as unknown as typeof WebGLRenderingContext;
}
if (!webglGlobal.WebGL2RenderingContext) {
  webglGlobal.WebGL2RenderingContext =
    WebGL2RenderingContextStub as unknown as typeof WebGL2RenderingContext;
}

afterEach(() => {
  cleanup();
});
