import { Component, type ErrorInfo, type ReactNode } from 'react';

/**
 * App-wide React Error Boundary (T3.4).
 *
 * Catches render / lifecycle errors in any child component subtree and
 * renders a recovery panel instead of letting React unmount the whole
 * app to a blank screen. Provides:
 *   - a localized error message (English; Chinese is the project's other
 *     locale but a hard failure should not depend on i18n loading state),
 *   - a "Reset" button that re-mounts the subtree by bumping a key,
 *   - a "Reload" button that nukes the SPA state (window.location.reload),
 *   - an optional disclosure for the captured Error / componentStack so the
 *     developer doesn't have to open DevTools to triage.
 *
 * Multiple boundaries are wired at three nesting levels in App.tsx:
 *   - root: catches anything escaping the per-module boundaries (e.g.
 *     LocaleProvider crash);
 *   - PolicyGraphPanel boundary: ring-fences BOT050 SSE / Zustand crashes;
 *   - AgentsPanel boundary: ring-fences BOT100 chat-server crashes;
 *   - ExplorerModule boundary: ring-fences the 3D Three.js scene which is
 *     the most failure-prone single component (WebGL context loss, etc.).
 *
 * `label` shows up in the heading so the user / operator knows which
 * subtree fell over without needing to inspect the stack.
 */

interface Props {
  /** Label shown in the heading; defaults to "Dashboard". */
  label?: string;
  /** Children to guard. */
  children: ReactNode;
  /**
   * Optional dev-time hook fired when an error is captured. Tests use this
   * to assert the boundary intercepted the error instead of relying on a
   * fragile DOM snapshot.
   */
  onError?: (err: Error, info: ErrorInfo) => void;
}

interface State {
  err: Error | null;
  info: ErrorInfo | null;
  /** Bumped by Reset; remounts children via key={resetKey}. */
  resetKey: number;
}

export class AppErrorBoundary extends Component<Props, State> {
  state: State = { err: null, info: null, resetKey: 0 };

  static getDerivedStateFromError(err: Error): Partial<State> {
    return { err };
  }

  componentDidCatch(err: Error, info: ErrorInfo): void {
    this.setState({ info });
    // We also log to console.error so the captured payload is visible
    // when DevTools is open (matches React's default behavior pre-19).
    console.error('[AppErrorBoundary]', this.props.label ?? 'root', err, info);
    this.props.onError?.(err, info);
  }

  private handleReset = (): void => {
    this.setState((s) => ({ err: null, info: null, resetKey: s.resetKey + 1 }));
  };

  private handleReload = (): void => {
    if (typeof window !== 'undefined') {
      window.location.reload();
    }
  };

  render(): ReactNode {
    const { err, info, resetKey } = this.state;
    if (err) {
      const label = this.props.label ?? 'Dashboard';
      return (
        <div
          role="alert"
          className="flex flex-col items-stretch gap-4 m-8 p-6 rounded-2xl border border-red-200 bg-red-50/80 text-[#31332c] font-body max-w-2xl"
        >
          <div>
            <h2 className="text-lg font-semibold mb-1">
              {label} ran into an error
            </h2>
            <p className="text-sm opacity-80 leading-relaxed">
              Something in this panel crashed. Other panels are still
              available via the side nav. Use{' '}
              <span className="font-mono">Reset</span> to remount this
              panel, or <span className="font-mono">Reload</span> to do a
              full SPA reload if reset doesn't recover it.
            </p>
          </div>

          <div className="flex gap-3">
            <button
              type="button"
              onClick={this.handleReset}
              className="px-4 py-2 rounded-full bg-white border border-[#b1b3a9]/30 text-sm font-medium hover:bg-[#fefefe] transition-colors"
            >
              Reset
            </button>
            <button
              type="button"
              onClick={this.handleReload}
              className="px-4 py-2 rounded-full bg-[#31332c] text-white text-sm font-medium hover:bg-[#3b3d36] transition-colors"
            >
              Reload
            </button>
          </div>

          <details className="text-xs font-mono opacity-80 mt-2">
            <summary className="cursor-pointer select-none">
              Show error detail
            </summary>
            <pre className="mt-2 whitespace-pre-wrap break-words">
              {err.name}: {err.message}
              {info ? `\n\n${info.componentStack ?? ''}` : ''}
            </pre>
          </details>
        </div>
      );
    }
    return <div key={resetKey}>{this.props.children}</div>;
  }
}

export default AppErrorBoundary;
