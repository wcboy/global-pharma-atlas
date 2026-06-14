/**
 * ESM-friendly shim for the `events` polyfill (Node's EventEmitter).
 *
 * Why this exists:
 *   sigma-types.esm.js and graphology.esm.js both do
 *     import { EventEmitter } from "events";
 *   but the `events` npm package is pure CJS (`module.exports = EventEmitter`)
 *   and esbuild's CJS interop only emits `export default`, not a named
 *   `EventEmitter` binding. Result: SyntaxError on first sigma render.
 *
 *   Vite's resolve.alias rewrites the bare `events` specifier to this file,
 *   which forwards the default and re-exports the class as a named binding
 *   so both import shapes work.
 *
 *   This is intrinsic to the events package's export shape (CJS-only, no
 *   ESM build), not a side-effect of any project architecture.
 */
// Use the deeper subpath `events/events.js` so the bare-specifier alias
// (`events` → this shim) doesn't loop back here. Vite's regex alias
// `^events$` matches only the exact bare specifier, leaving subpath
// imports untouched.
import EE from "events/events.js";

const _EventEmitter =
  ((EE as unknown) as { EventEmitter?: unknown }).EventEmitter ?? EE;

export const EventEmitter = _EventEmitter as typeof EE;
export default EE;
