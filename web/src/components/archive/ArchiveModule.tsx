import { useState, useEffect } from 'react';
import { Download, HardDrive, Activity, AlertCircle, FileText, Globe } from 'lucide-react';
import { apiUrl } from '@/lib/apiBase';
import { getCountryFlag } from '@/lib/countryFlags';
import { PipelinePanel } from './PipelinePanel';

interface ArchiveFile {
  id: string;
  filename: string;
  country_code: string;
  country_label: string;
  size_mb: number;
  last_modified: number;
}

export function ArchiveModule() {
  const [files, setFiles] = useState<ArchiveFile[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [infoBanner, setInfoBanner] = useState<string | null>(null);

  const totalVolume = files.reduce((acc, f) => acc + f.size_mb, 0);

  useEffect(() => {
    fetch(apiUrl('/api/archive/files'))
      .then(async (res) => {
        const text = await res.text();
        try {
          return JSON.parse(text) as { status?: string; files?: ArchiveFile[]; message?: string };
        } catch {
          throw new Error(
            res.ok
              ? 'Invalid JSON from archive API'
              : `Archive API returned HTTP ${res.status} (non-JSON body).`
          );
        }
      })
      .then((data) => {
        if (data.status === 'success') {
          const list = data.files ?? [];
          setFiles(list);
          setInfoBanner(list.length === 0 && data.message ? data.message : null);
        } else {
          setInfoBanner(null);
          setError(data.message || 'Failed to load archive');
        }
      })
      .catch(err => {
        setInfoBanner(null);
        setError(err.message || 'Network error');
      })
      .finally(() => {
        setLoading(false);
      });
  }, []);

  const handleDownload = (filename: string) => {
    window.location.assign(apiUrl(`/api/archive/download/${encodeURIComponent(filename)}`));
  };

  return (
    <div className="flex-1 w-full animate-fade-in">

      {/* Header Section */}
      <section className="mb-8">

        <div className="flex justify-between items-end">
          <div>
            <h2 className="font-headline text-5xl font-semibold tracking-tight text-[#31332c] mb-2">
              Washed Datasets
            </h2>
            <p className="font-headline italic text-lg text-[#5e6058] opacity-80">
              Cleaned, standardized pharmaceutical pricing ledgers ready for downstream analysis.
            </p>
          </div>
        </div>
      </section>

      {/* Pipeline Control Panel */}
      <PipelinePanel />

      {infoBanner && (
        <div className="glass-card p-4 mb-8 border border-[#b1b3a9]/25 bg-[#e8ecf7]/40 text-sm text-[#4b5265] leading-relaxed">
          {infoBanner}
        </div>
      )}

      {/* Aggregate Statistics */}
      <div className="grid grid-cols-3 gap-6 mb-10">
        <div className="glass-card p-6 flex flex-col justify-between">
          <div className="flex items-center gap-3 text-[#5e6058] mb-4">
            <Globe size={18} />
            <h3 className="font-label text-xs uppercase tracking-widest font-semibold">Total Jurisdictions</h3>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-4xl font-headline tracking-tighter text-[#31332c]">{files.length}</span>
            <span className="text-sm font-medium text-[#8c8f85]">Countries</span>
          </div>
        </div>
        <div className="glass-card p-6 flex flex-col justify-between">
          <div className="flex items-center gap-3 text-[#5e6058] mb-4">
            <HardDrive size={18} />
            <h3 className="font-label text-xs uppercase tracking-widest font-semibold">Warehouse Volume</h3>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-4xl font-headline tracking-tighter text-[#31332c]">
              {totalVolume >= 1024 ? (totalVolume / 1024).toFixed(1) : totalVolume.toFixed(1)}
            </span>
            <span className="text-sm font-medium text-[#8c8f85]">{totalVolume >= 1024 ? 'GB' : 'MB'} Processed</span>
          </div>
        </div>
        <div className="glass-card p-6 flex flex-col justify-between bg-gradient-to-br from-[#e8e9e0]/80 to-[#efeee6]/30">
          <div className="flex items-center gap-3 text-[#5e6058] mb-4">
            <Activity size={18} className="text-[#d97757]" />
            <h3 className="font-label text-xs uppercase tracking-widest font-semibold">Update Schedule</h3>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-xl font-headline italic tracking-tighter text-[#31332c]">Every 3 Days</span>
            <span className="text-[10px] font-mono text-[#8c8f85] bg-white/40 px-2 py-1 rounded">launchd</span>
          </div>
        </div>
      </div>

      {/* File Download Cards */}
      {loading ? (
        <div className="flex flex-col items-center justify-center py-20 opacity-60">
          <Activity className="animate-spin mb-4 text-[#565e71]" size={32} />
          <p className="font-headline italic text-[#5e6058]">Fetching archive index...</p>
        </div>
      ) : error ? (
        <div className="glass-card p-8 border-red-200/50 bg-red-50/30 flex items-start gap-4">
          <AlertCircle className="text-red-500 mt-1" size={24} />
          <div>
            <h3 className="text-lg font-semibold text-red-900 mb-1">Archive Connection Failed</h3>
            <p className="text-red-800/80">{error}</p>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-6">
          {files.map((file) => (
            <div
              key={file.id}
              className="glass-card p-6 flex flex-col group hover:border-[#d97757]/30 transition-all duration-300 relative overflow-hidden"
            >
              {/* Highlight bar top */}
              <div className="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-transparent via-[#b1b3a9]/20 to-transparent opacity-0 group-hover:opacity-100 transition-opacity"></div>

              <div className="flex justify-between items-start mb-6">
                <div className="flex items-center justify-center w-12 h-12 rounded-2xl bg-white/60 shadow-sm border border-[#b1b3a9]/20 text-2xl">
                  {getCountryFlag(file.country_code)}
                </div>
                <div className="text-right">
                  <span className="inline-block px-2.5 py-1 rounded-md bg-[#e2e3d9]/50 text-[#5e6058] text-[10px] font-mono uppercase font-semibold">
                    v.002
                  </span>
                </div>
              </div>

              <div className="mb-6 flex-1">
                <h4 className="text-xl font-headline font-semibold text-[#31332c] mb-1">
                  {file.country_label}
                </h4>
                <div className="flex items-center gap-1.5 text-xs font-mono text-[#8c8f85]">
                  <FileText size={12} />
                  {file.filename}
                </div>
              </div>

              <div className="flex justify-between items-end">
                  <div className="flex flex-col">
                    <span className="text-[10px] font-label uppercase tracking-widest text-[#8c8f85] mb-1">File Size</span>
                    <span className="text-[#565e71] font-semibold text-sm">
                      {file.size_mb >= 1000
                        ? (file.size_mb / 1024).toFixed(2) + ' GB'
                        : file.size_mb.toFixed(1) + ' MB'}
                    </span>
                  </div>
                  <button
                    onClick={() => handleDownload(file.filename)}
                    className="p-3 bg-white/50 hover:bg-[#d97757] hover:text-[#FDFCF7] text-[#565e71] rounded-xl shadow-sm border border-[#b1b3a9]/20 transition-colors flex items-center justify-center group/btn"
                    title={`Download ${file.filename}`}
                  >
                    <Download size={18} className="group-hover/btn:-translate-y-0.5 transition-transform" />
                  </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
