import { useState, useEffect, useRef } from 'react';
import {
  Activity, RefreshCw, Play, Terminal, Clock, CheckCircle2,
  AlertTriangle, XCircle, ChevronDown, ChevronUp, Zap, Globe2, Info,
} from 'lucide-react';
import { apiUrl } from '@/lib/apiBase';

interface CountryHealth {
  status: string;
  rows: number | null;
  cols: number | null;
  file_mtime: string | null;
  size_mb: number;
  issues: string[];
  label: string;
}

interface RunModule {
  status: string;
  checked_at: string;
  url: string;
  new_files: string[];
  message: string;
}

interface LatestRun {
  run_id: string;
  start_time: string;
  end_time: string | null;
  modules: Record<string, RunModule>;
  summary: {
    total: number;
    success: number;
    failed: number;
    skipped: number;
    new_files: number;
  };
}

interface PipelineStatusData {
  status: string;
  latest_run: LatestRun | null;
  countries: Record<string, CountryHealth>;
  summary: { total: number; healthy: number; warnings: number; errors: number };
  active_run_id: string | null;
  scheduled: { interval_days: number; mechanism: string };
}

interface ProgressData {
  alive: boolean;
  run_id: string;
  log_tail: string;
  total_lines: number;
  current_module: string | null;
  exit_code: number | null;
  finished: boolean;
}

const STATUS_ICON: Record<string, React.ReactNode> = {
  ok: <CheckCircle2 size={14} className="text-emerald-600" />,
  warning: <AlertTriangle size={14} className="text-amber-500" />,
  error: <XCircle size={14} className="text-red-500" />,
  missing: <XCircle size={14} className="text-red-400 opacity-60" />,
};

import { COUNTRY_FLAGS } from '@/lib/countryFlags';

function timeAgo(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const days = Math.floor(diff / 86400000);
  const hours = Math.floor((diff % 86400000) / 3600000);
  if (days > 0) return `${days}d ${hours}h ago`;
  const mins = Math.floor((diff % 3600000) / 60000);
  if (hours > 0) return `${hours}h ${mins}m ago`;
  return `${mins}m ago`;
}

export function PipelinePanel() {
  const [statusData, setStatusData] = useState<PipelineStatusData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  /** BOT003 placeholder: API returns JSON but pipeline is not wired (not a BOT001 network error). */
  const [offlineNotice, setOfflineNotice] = useState<string | null>(null);
  const [triggerLoading, setTriggerLoading] = useState(false);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [progress, setProgress] = useState<ProgressData | null>(null);
  const [showLog, setShowLog] = useState(false);
  const [expanded, setExpanded] = useState(true);
  const logRef = useRef<HTMLPreElement>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // Fetch pipeline status
  const fetchStatus = async () => {
    try {
      const res = await fetch(apiUrl('/api/pipeline/status'));
      const text = await res.text();
      let data: { status?: string; message?: string };
      try {
        data = JSON.parse(text);
      } catch {
        setError(
          res.ok
            ? 'Pipeline API returned non-JSON.'
            : `Pipeline API returned HTTP ${res.status} (expected JSON).`
        );
        return;
      }
      if (data.status === 'success') {
        setOfflineNotice(null);
        setStatusData(data as PipelineStatusData);
        if ((data as PipelineStatusData).active_run_id) {
          setActiveRunId((data as PipelineStatusData).active_run_id);
        }
      } else if (data.status === 'offline') {
        setError(null);
        setStatusData(null);
        setOfflineNotice(data.message || 'Pipeline control is not available in this build.');
      } else {
        setOfflineNotice(null);
        setError(data.message || 'Pipeline status unavailable');
      }
    } catch (e: unknown) {
      setOfflineNotice(null);
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchStatus();
    // Refresh status every 30 seconds
    const interval = setInterval(fetchStatus, 30000);
    return () => clearInterval(interval);
  }, []);

  // Poll progress when a run is active
  useEffect(() => {
    if (!activeRunId) {
      if (pollRef.current) clearInterval(pollRef.current);
      return;
    }
    setShowLog(true);

    const poll = async () => {
      try {
        const res = await fetch(apiUrl(`/api/pipeline/progress/${encodeURIComponent(activeRunId)}`));
        const text = await res.text();
        let data: { status?: string; finished?: boolean };
        try {
          data = JSON.parse(text);
        } catch {
          return;
        }
        if (data.status === 'success') {
          setProgress(data as ProgressData);
          if (data.finished) {
            setActiveRunId(null);
            fetchStatus(); // Refresh health data
          }
        }
      } catch {
        // ignore transient
      }
    };
    poll();
    pollRef.current = setInterval(poll, 3000);
    return () => { if (pollRef.current) clearInterval(pollRef.current); };
  }, [activeRunId]);

  // Auto-scroll log
  useEffect(() => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
  }, [progress?.log_tail]);

  const handleTrigger = async (module?: string) => {
    setTriggerLoading(true);
    try {
      // T3.2: write-token. Default dev: no token set → permissive (server
      // accepts the request anyway). If the operator has enabled
      // BOT003_WRITE_TOKEN on the server, stash a matching token in
      // localStorage["bot003.writeToken"] (DevTools console: localStorage
      // .setItem('bot003.writeToken', '<hex>')) and the request will be
      // signed automatically.
      const headers: Record<string, string> = {
        'Content-Type': 'application/json',
      };
      const writeToken =
        typeof window !== 'undefined'
          ? window.localStorage?.getItem('bot003.writeToken')?.trim() ?? ''
          : '';
      if (writeToken) {
        headers['Authorization'] = `Bearer ${writeToken}`;
      }

      const res = await fetch(apiUrl('/api/pipeline/trigger'), {
        method: 'POST',
        headers,
        body: JSON.stringify(module ? { module } : {}),
      });
      const text = await res.text();
      let data: {
        status?: string;
        message?: string;
        reason?: string;
        run_id?: string;
      };
      try {
        data = JSON.parse(text);
      } catch {
        alert(res.ok ? 'Trigger API returned non-JSON.' : `HTTP ${res.status}`);
        return;
      }
      if (data.status === 'success') {
        setActiveRunId(data.run_id ?? null);
        setProgress(null);
      } else if (data.reason === 'auth_required' || data.reason === 'auth_invalid') {
        // Surface the actionable hint the server already returned.
        alert(
          `${data.message ?? 'Pipeline trigger requires auth.'}\n\nSet the ` +
            'token via DevTools console:\n  localStorage.setItem(' +
            "'bot003.writeToken', '<your-token>')",
        );
      } else {
        alert(data.message || 'Failed to trigger pipeline');
      }
    } catch (e: unknown) {
      alert(e instanceof Error ? e.message : String(e));
    } finally {
      setTriggerLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="glass-card p-6 mb-8 flex items-center gap-3">
        <Activity className="animate-spin text-[#565e71]" size={20} />
        <span className="font-headline italic text-[#5e6058]">Loading pipeline status…</span>
      </div>
    );
  }

  if (offlineNotice) {
    return (
      <div className="glass-card p-4 mb-8 border border-[#b1b3a9]/20 bg-[#f3f4f0]/50 flex items-start gap-3 text-[#5e6058]">
        <Info className="text-[#8c8f85] mt-0.5 shrink-0" size={18} aria-hidden />
        <p className="text-sm leading-relaxed">
          <span className="font-medium text-[#31332c]">ETL / pipeline — </span>
          {offlineNotice}
        </p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="glass-card p-6 mb-8 border-red-200/40 bg-red-50/20 flex items-start gap-3">
        <XCircle className="text-red-500 mt-0.5" size={20} />
        <div>
          <h4 className="text-sm font-semibold text-red-900">Pipeline Offline</h4>
          <p className="text-xs text-red-800/70 mt-1">{error}</p>
        </div>
      </div>
    );
  }

  const sd = statusData!;
  const latestRun = sd.latest_run;

  return (
    <div className="mb-10 animate-fade-in">
      {/* Pipeline Header */}
      <div className="flex items-center justify-between mb-4">
        <button
          onClick={() => setExpanded(!expanded)}
          className="flex items-center gap-2 group"
        >
          <Zap size={16} className="text-[#d97757]" />
          <h3 className="font-label text-xs uppercase tracking-[0.15em] text-[#5e6058] font-semibold">
            Pipeline control (BOT001 ETL)
          </h3>
          {expanded ? <ChevronUp size={14} className="text-[#8c8f85]" /> : <ChevronDown size={14} className="text-[#8c8f85]" />}
        </button>

        <div className="flex items-center gap-3">
          {/* Refresh button */}
          <button
            onClick={fetchStatus}
            className="p-2 rounded-lg hover:bg-white/40 text-[#565e71] transition-colors"
            title="Refresh status"
          >
            <RefreshCw size={14} />
          </button>

          {/* Trigger button */}
          <button
            onClick={() => handleTrigger()}
            disabled={!!activeRunId || triggerLoading}
            className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition-all duration-200 ${
              activeRunId
                ? 'bg-amber-100/60 text-amber-700 border border-amber-300/40 cursor-not-allowed'
                : 'bg-gradient-to-br from-[#565e71] to-[#4b5265] text-[#f7f7ff] shadow-sm hover:opacity-90'
            }`}
          >
            {activeRunId ? (
              <><Activity size={13} className="animate-spin" /> Running...</>
            ) : triggerLoading ? (
              <><RefreshCw size={13} className="animate-spin" /> Starting...</>
            ) : (
              <><Play size={13} /> Run Full Update</>
            )}
          </button>
        </div>
      </div>

      {expanded && (
        <>
          {/* Latest Run Summary */}
          {latestRun && (
            <div className="glass-card p-4 mb-4 flex items-center justify-between text-xs">
              <div className="flex items-center gap-4 text-[#5e6058]">
                <div className="flex items-center gap-1.5">
                  <Clock size={12} />
                  <span className="font-mono">Last Run: {latestRun.run_id}</span>
                </div>
                <span className="text-[#8c8f85]">|</span>
                <span>{latestRun.start_time ? timeAgo(latestRun.start_time) : 'N/A'}</span>
                <span className="text-[#8c8f85]">|</span>
                <span className="font-medium">
                  ✅ {latestRun.summary.success} &nbsp; ❌ {latestRun.summary.failed} &nbsp; ⏭ {latestRun.summary.skipped}
                </span>
                {latestRun.summary.new_files > 0 && (
                  <span className="text-[#d97757] font-semibold">+{latestRun.summary.new_files} new files</span>
                )}
              </div>
              <div className="flex items-center gap-1 text-[#8c8f85]">
                <Globe2 size={12} />
                <span>launchd · every {sd.scheduled.interval_days}d</span>
              </div>
            </div>
          )}

          {/* Per-Country Health Grid */}
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3 mb-4">
            {Object.entries(sd.countries).map(([code, health]) => (
              <div
                key={code}
                className="glass-card p-3 flex flex-col gap-2 group hover:border-[#d97757]/20 transition-all duration-200 relative"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="text-base">{COUNTRY_FLAGS[code] || '🌍'}</span>
                    <span className="text-xs font-semibold text-[#31332c]">{code}</span>
                  </div>
                  {STATUS_ICON[health.status] || STATUS_ICON.error}
                </div>

                <div className="space-y-1 text-[10px] text-[#8c8f85]">
                  {health.rows != null && (
                    <div className="flex justify-between">
                      <span>Rows</span>
                      <span className="font-mono text-[#565e71]">{health.rows.toLocaleString()}</span>
                    </div>
                  )}
                  {health.file_mtime && (
                    <div className="flex justify-between">
                      <span>Updated</span>
                      <span className="font-mono text-[#565e71]">{timeAgo(health.file_mtime)}</span>
                    </div>
                  )}
                  {health.size_mb != null && (
                    <div className="flex justify-between">
                      <span>Size</span>
                      <span className="font-mono text-[#565e71]">
                        {health.size_mb >= 1000 ? (health.size_mb / 1024).toFixed(1) + 'G' : health.size_mb + 'M'}
                      </span>
                    </div>
                  )}
                </div>

                {health.issues.length > 0 && (
                  <div className="text-[9px] text-amber-600 mt-1 leading-tight">
                    {health.issues.join('; ')}
                  </div>
                )}

                {/* Per-country ETL trigger */}
                <button
                  onClick={(e) => { e.stopPropagation(); handleTrigger(`${code === 'CA_BC' ? 'CA_BC_PDDF' : code}_PBS_XML`); }}
                  disabled={!!activeRunId}
                  className="absolute top-2 right-2 p-1 rounded-md opacity-0 group-hover:opacity-100 hover:bg-[#d97757]/10 text-[#8c8f85] hover:text-[#d97757] transition-all"
                  title={`Rebuild ETL for ${code}`}
                >
                  <RefreshCw size={10} />
                </button>
              </div>
            ))}
          </div>

          {/* Live Log Terminal */}
          {showLog && (
            <div className="glass-card overflow-hidden mb-4">
              <div className="flex items-center justify-between px-4 py-2 border-b border-[#b1b3a9]/10 bg-[#31332c]/5">
                <div className="flex items-center gap-2">
                  <Terminal size={13} className="text-[#565e71]" />
                  <span className="text-xs font-mono font-semibold text-[#5e6058]">
                    Pipeline Log {progress?.run_id ? `— ${progress.run_id}` : ''}
                  </span>
                  {progress?.alive && (
                    <span className="flex items-center gap-1 text-[10px] text-emerald-600 font-medium">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                      LIVE
                    </span>
                  )}
                  {progress?.finished && (
                    <span className={`text-[10px] font-medium ${progress.exit_code === 0 ? 'text-emerald-600' : 'text-red-500'}`}>
                      {progress.exit_code === 0 ? '✓ COMPLETED' : `✗ EXIT ${progress.exit_code}`}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  {progress?.current_module && (
                    <span className="text-[10px] font-mono text-[#d97757]">▸ {progress.current_module}</span>
                  )}
                  <button onClick={() => setShowLog(false)} className="p-1 hover:bg-white/40 rounded text-[#8c8f85]">
                    <ChevronUp size={12} />
                  </button>
                </div>
              </div>
              <pre
                ref={logRef}
                className="p-4 text-[11px] font-mono leading-relaxed text-[#e8e8e2] bg-[#1e1f1c] max-h-64 overflow-y-auto overflow-x-hidden whitespace-pre-wrap"
              >
                {progress?.log_tail || 'Waiting for output...'}
              </pre>
            </div>
          )}
        </>
      )}
    </div>
  );
}
