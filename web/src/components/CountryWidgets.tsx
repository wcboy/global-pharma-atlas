import { useState, useEffect, useMemo } from 'react';
import { Landmark, Euro, Coins, Stethoscope, Banknote, BarChart3, Tag, DollarSign,
  ArrowRight, Shield, Sparkles, FlaskConical, TestTubes, Truck, Users, Repeat, ArrowUpDown, Loader2 } from 'lucide-react';
import { CountryWidgetGeneric, KpiCard, SectionCard } from './CountryWidgetGeneric';
import { useDrug } from '@/lib/drugContextValue';
import { fetchCountrySummary } from '@/lib/api';

const fmt = (v: number | null | undefined, prefix = '', decimals = 2) =>
  v != null ? `${prefix}${v.toFixed(decimals)}` : '—';

const pctBadge = (v: number | null | undefined, invert = false) => {
  if (v == null) return null;
  const col = invert ? (v > 0 ? 'text-emerald-600' : 'text-rose-500') : (v > 0 ? 'text-rose-500' : 'text-emerald-600');
  return <span className={`text-[10px] font-mono ${col}`}>{v > 0 ? '+' : ''}{v.toFixed(1)}%</span>;
};

/* ────────────────────────────────
   Shared sub-components
   ──────────────────────────────── */

/** Horizontal waterfall bar showing price flow with labeled stages */
function WaterfallBar({ stages }: { stages: { label: string; value: number | null; color: string }[] }) {
  const maxVal = Math.max(...stages.map(s => s.value ?? 0), 1);
  return (
    <div className="flex flex-col gap-2">
      {stages.map((s, i) => (
        <div key={i} className="flex items-center gap-2">
          <span className="text-[10px] text-slate-400 w-[90px] text-right truncate">{s.label}</span>
          <div className="flex-1 h-4 bg-slate-100 rounded relative overflow-hidden">
            <div className="h-full rounded transition-all duration-500"
              style={{ width: `${((s.value ?? 0) / maxVal) * 100}%`, backgroundColor: s.color, opacity: 0.75, transitionTimingFunction: 'var(--ease-spring)' }} />
          </div>
          <span className="text-xs font-mono text-slate-600 w-[80px] text-right">{fmt(s.value, '', 2)}</span>
          {i < stages.length - 1 && <ArrowRight size={10} className="text-slate-300 absolute -right-3 hidden" />}
        </div>
      ))}
    </div>
  );
}

/** Bullet chart row for per-group/labeler/spec comparisons */
function BulletRow({ label, median, min, max, globalMax, color, count, prefix = '' }: {
  label: string; median: number | null; min?: number | null; max?: number | null;
  globalMax: number; color: string; count: number; prefix?: string;
}) {
  const medPct = median != null && globalMax > 0 ? (median / globalMax) * 100 : 0;
  const minPct = min != null && globalMax > 0 ? (min / globalMax) * 100 : 0;
  const maxPct = max != null && globalMax > 0 ? (max / globalMax) * 100 : 0;
  return (
    <div className="flex items-center gap-2 group">
      <span className="text-xs text-slate-500 w-[140px] truncate flex-shrink-0">{label}</span>
      <span className="text-[11px] font-mono text-slate-700 w-[75px] text-right flex-shrink-0">{fmt(median, prefix)}</span>
      <div className="flex-1 h-3 bg-slate-100 rounded relative">
        {min != null && max != null && (
          <div className="absolute h-full rounded opacity-20" style={{
            left: `${minPct}%`, width: `${Math.max(1, maxPct - minPct)}%`, backgroundColor: color
          }} />
        )}
        <div className="absolute w-1.5 h-full rounded-sm transition-all" style={{
          left: `${Math.min(98, Math.max(1, medPct))}%`, backgroundColor: color
        }} />
      </div>
      <span className="text-[10px] font-mono text-slate-400 w-6 text-right flex-shrink-0">{count}</span>
    </div>
  );
}

/* ────────────────────────────────
   🇩🇪 Germany: Festbetrag Price Waterfall
   ──────────────────────────────── */
export function CountryWidgetDE() {
  return (
    <CountryWidgetGeneric country="DE" title="Germany — Festbetrag Price Intelligence" icon={<Landmark size={16} className="text-yellow-500" />} accentColor="hsl(45,80%,50%)"
      renderContent={(data) => {
        const wf = data.waterfall || {};
        const levels = data.levels || [];
        const globalMax = Math.max(...levels.map((l: { max_pharmacy_price?: number }) => l.max_pharmacy_price ?? 0), wf.median_pharmacy ?? 1);
        const copay = wf.computed_copay ?? 0;
        const abovePct = wf.above_fixed_pct ?? 0;
        return (
          <div className="flex flex-col gap-5">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <KpiCard label="Pharmacy Price" value={fmt(wf.median_pharmacy, '€')} valueClass="text-yellow-600" />
              <KpiCard label="Fixed Amount" value={fmt(wf.median_fixed, '€')} />
              <KpiCard
                label="Est. Copay"
                value={copay > 0 ? fmt(copay, '€') : '€0.00'}
                valueClass={copay > 0 ? 'text-rose-500' : 'text-emerald-600'}
                subtitle={copay > 0 ? 'Pharmacy > Fixed' : 'Fully covered'}
              />
              <KpiCard
                label="Above Fixed %"
                value={`${abovePct}%`}
                valueClass={abovePct > 30 ? 'text-rose-500' : abovePct > 10 ? 'text-amber-500' : 'text-emerald-600'}
                subtitle={`${wf.above_fixed_count ?? 0} / ${wf.total_count ?? 0} records`}
              />
            </div>

            <SectionCard icon={<ArrowRight size={14} />} title="Price Structure (Median)">
              <WaterfallBar stages={[
                { label: 'Pharmacy', value: wf.median_pharmacy, color: 'hsl(45,80%,50%)' },
                { label: 'Fixed Amount', value: wf.median_fixed, color: 'hsl(200,60%,50%)' },
                { label: 'Est. Copay', value: copay, color: copay > 0 ? 'hsl(350,70%,55%)' : 'hsl(140,50%,45%)' },
              ]} />
              <div className="mt-2 text-[10px] text-slate-400">
                Copay = max(0, Pharmacy − Fixed). Raw median diff: {fmt(wf.median_diff, '€')}  (range: {fmt(wf.min_diff, '€')} ~ {fmt(wf.max_diff, '€')})
              </div>
            </SectionCard>

            {levels.length > 0 && (
              <SectionCard icon={<Shield size={14} />} title="Price by Festbetrag Level" gap={3}>
                {levels.map((l: { level: string; record_count: number; median_pharmacy_price: number; median_fixed_amount: number; min_pharmacy_price?: number; max_pharmacy_price?: number; median_diff_amount: number }) => {
                  const levelCopay = Math.max(0, (l.median_pharmacy_price ?? 0) - (l.median_fixed_amount ?? 0));
                  return (
                    <div key={l.level} className="flex flex-col gap-1">
                      <BulletRow label={`Level ${l.level}`} median={l.median_pharmacy_price} min={l.min_pharmacy_price} max={l.max_pharmacy_price}
                        globalMax={globalMax} color="hsl(45,80%,50%)" count={l.record_count} prefix="€" />
                      <div className="ml-[220px] flex gap-3 text-[10px]">
                        <span className="text-slate-400">Fixed: <span className="text-slate-600 font-mono">{fmt(l.median_fixed_amount, '€')}</span></span>
                        <span className={levelCopay > 0 ? 'text-rose-400' : 'text-emerald-500'}>
                          Copay: {levelCopay > 0 ? fmt(levelCopay, '€') : '€0'} {levelCopay > 0 ? '⚠️' : '✓'}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </SectionCard>
            )}
          </div>
        );
      }}
    />
  );
}

/* ────────────────────────────────
   🇮🇹 Italy: AIFA Price Transparency
   ──────────────────────────────── */
export function CountryWidgetIT() {
  return (
    <CountryWidgetGeneric country="IT" title="Italy — AIFA Price Transparency" icon={<Euro size={16} className="text-green-500" />} accentColor="hsl(140,60%,45%)"
      renderContent={(data) => {
        const s = data.stats || {};
        const types = data.price_types || [];
        const globalMax = Math.max(
          ...types.map((t: { max_public?: number }) => t.max_public ?? 0),
          s.public_median ?? 0, s.exfactory_median ?? 0, 1
        );
        return (
          <div className="flex flex-col gap-5">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <KpiCard label="Public Price" value={fmt(s.public_median, '€')} valueClass="text-green-600" subtitle={`${s.public_count ?? 0} records`} />
              <KpiCard label="Ex-Factory" value={fmt(s.exfactory_median, '€')} subtitle={`${s.exfactory_count ?? 0} records`} />
              <KpiCard
                label="ExF Markup"
                value={s.exf_type_markup_pct != null ? pctBadge(s.exf_type_markup_pct, true) : '—'}
                subtitle="Public ÷ ExFactory within ExF type"
              />
              <KpiCard label="Status">
                <div className="flex items-center gap-2 flex-wrap">
                  {s.innovative_total > 0 && <span className="text-[10px] bg-emerald-50 text-emerald-600 px-1.5 py-0.5 rounded-lg flex items-center gap-1"><Sparkles size={10} /> Innovative</span>}
                  {s.transparency_total > 0 && <span className="text-[10px] text-slate-500">{s.transparency_total} in transparency</span>}
                  {!s.innovative_total && !s.transparency_total && <span className="text-[10px] text-slate-400">Standard</span>}
                </div>
              </KpiCard>
            </div>

            {types.length > 0 && (
              <SectionCard icon={<FlaskConical size={14} />} title="Price by Type" gap={3}>
                {types.map((t: { price_type: string; record_count: number; median_public: number; min_public?: number; max_public?: number; median_ex_factory: number; median_ssn_ref: number; median_max_transfer: number; innovative_count: number; public_non_null: number; exf_non_null: number }) => (
                  <div key={t.price_type} className="bg-white/40 rounded-xl p-3">
                    <div className="flex items-center justify-between mb-2">
                      <span className="text-xs text-slate-700 font-medium">{t.price_type || 'Unknown'}
                        {t.innovative_count > 0 && <Sparkles size={10} className="inline text-emerald-500 ml-1" />}
                      </span>
                      <span className="text-[10px] font-mono text-slate-400">{t.record_count} records</span>
                    </div>
                    {t.median_public != null && (
                      <BulletRow label="Public Price" median={t.median_public} min={t.min_public} max={t.max_public}
                        globalMax={globalMax} color="hsl(140,60%,50%)" count={t.public_non_null ?? 0} prefix="€" />
                    )}
                    <div className="flex flex-wrap gap-x-4 gap-y-0.5 mt-1.5 text-[10px]">
                      {t.median_public != null && <span><span className="text-slate-400">Public: </span><span className="text-green-600 font-mono">{fmt(t.median_public, '€')}</span></span>}
                      {t.median_ex_factory != null && <span><span className="text-slate-400">ExFactory: </span><span className="text-slate-600 font-mono">{fmt(t.median_ex_factory, '€')}</span></span>}
                      {t.median_max_transfer != null && <span><span className="text-slate-400">MaxTransfer: </span><span className="text-slate-600 font-mono">{fmt(t.median_max_transfer, '€')}</span></span>}
                      {t.median_ssn_ref != null && <span><span className="text-slate-400">SSN: </span><span className="text-sky-600 font-mono">{fmt(t.median_ssn_ref, '€')}</span></span>}
                    </div>
                  </div>
                ))}
                <div className="text-[10px] text-slate-400 mt-1">
                  ⓘ IT data is segmented: Public-type rows carry retail prices; Ex-Factory rows carry manufacturer prices. Medians are computed within each type.
                </div>
              </SectionCard>
            )}
          </div>
        );
      }}
    />
  );
}

/* ────────────────────────────────
   🇫🇷 France: Reimbursement Intelligence
   ──────────────────────────────── */
export function CountryWidgetFR() {
  return (
    <CountryWidgetGeneric country="FR" title="France — Reimbursement Intelligence" icon={<Coins size={16} className="text-blue-500" />} accentColor="hsl(220,70%,55%)"
      renderContent={(data) => {
        const rates = data.rates || [];
        const totalBoxes = data.total_boxes || 0;
        const totalRecords = data.total_records || 0;
        const rateColors: Record<string, string> = { '100%': 'hsl(200,70%,55%)', '65%': 'hsl(160,60%,50%)', '30%': 'hsl(35,80%,55%)', '15%': 'hsl(350,70%,55%)' };
        return (
          <div className="flex flex-col gap-5">
            <div className="grid grid-cols-3 gap-3">
              <KpiCard label="Total Records" value={totalRecords} valueClass="text-blue-600" />
              <KpiCard label="Total Boxes" value={totalBoxes.toLocaleString()} />
              <KpiCard label="Rate Tiers" value={rates.length} />
            </div>

            {rates.length > 0 && (
              <SectionCard icon={<Coins size={14} />} title="Reimbursement Tiers" gap={3}>
                {rates.map((r: { reimb_rate: string; record_count: number; median_reimb_base: number; median_reimb_amount: number; total_boxes: number; effective_reimb_pct: number | null; min_base: number; max_base: number }) => {
                  const barPct = totalRecords > 0 ? (r.record_count / totalRecords) * 100 : 0;
                  const color = rateColors[r.reimb_rate] || 'hsl(0,0%,50%)';
                  return (
                    <div key={r.reimb_rate} className="bg-white/40 rounded-xl p-3">
                      <div className="flex items-center justify-between mb-1.5">
                        <div className="flex items-center gap-2">
                          <div className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: color }} />
                          <span className="text-sm font-semibold text-slate-700">Rate {r.reimb_rate}</span>
                        </div>
                        <span className="text-[10px] font-mono text-slate-400">{r.record_count} ({barPct.toFixed(0)}%)</span>
                      </div>
                      <div className="h-1 bg-slate-100 rounded-full overflow-hidden mb-2">
                        <div className="h-full rounded-full transition-all duration-500" style={{ width: `${barPct}%`, backgroundColor: color, transitionTimingFunction: 'var(--ease-spring)' }} />
                      </div>
                      <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-[10px]">
                        <span><span className="text-slate-400">Base: </span><span className="text-slate-600 font-mono">{fmt(r.median_reimb_base, '€')}</span></span>
                        <span><span className="text-slate-400">Reimbursed: </span><span className="text-blue-600 font-mono">{fmt(r.median_reimb_amount, '€')}</span></span>
                        <span><span className="text-slate-400">Effective: </span>{pctBadge(r.effective_reimb_pct, true)}</span>
                        <span><span className="text-slate-400">Boxes: </span><span className="text-slate-600 font-mono">{(r.total_boxes ?? 0).toLocaleString()}</span></span>
                      </div>
                    </div>
                  );
                })}
              </SectionCard>
            )}
          </div>
        );
      }}
    />
  );
}

/* ────────────────────────────────
   🇦🇺 Australia: PBS Supply Chain
   ──────────────────────────────── */
export function CountryWidgetAU() {
  return (
    <CountryWidgetGeneric country="AU" title="Australia — PBS Supply Chain Transparency" icon={<Stethoscope size={16} className="text-cyan-500" />} accentColor="hsl(180,60%,50%)"
      renderContent={(data) => {
        const sc = data.supply_chain || {};
        const progs = data.programs || [];
        const globalMax = Math.max(sc.median_dpmq ?? 0, sc.median_pharmacist ?? 0, sc.median_to_pharmacist ?? 0, sc.median_ex_manuf ?? 0, 1);
        return (
          <div className="flex flex-col gap-5">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <KpiCard label="Ex-Manufacturer" value={fmt(sc.median_ex_manuf, 'A$')} valueClass="text-cyan-600" />
              <KpiCard label="DPMQ" value={fmt(sc.median_dpmq, 'A$')} />
              <KpiCard label="Supply Markup" value={pctBadge(sc.supply_chain_markup_pct, true)} />
              <KpiCard label="Max Dispensing" value={`${sc.median_max_qty ?? '—'} × ${sc.median_repeats ?? '—'}`} />
            </div>

            <SectionCard icon={<Truck size={14} />} title="Supply Chain Price Flow">
              <WaterfallBar stages={[
                { label: 'Ex-Manuf', value: sc.median_ex_manuf, color: 'hsl(180,60%,45%)' },
                { label: 'To Pharmacist', value: sc.median_to_pharmacist, color: 'hsl(200,60%,50%)' },
                { label: 'Pharmacist', value: sc.median_pharmacist, color: 'hsl(35,70%,50%)' },
                { label: 'DPMQ', value: sc.median_dpmq, color: 'hsl(350,60%,50%)' },
              ]} />
            </SectionCard>

            {progs.length > 0 && (
              <SectionCard icon={<Shield size={14} />} title="By Program & Restriction" gap={2}>
                {progs.map((p: { program: string; restriction: string; record_count: number; median_price: number; median_dpmq: number }, i: number) => (
                  <BulletRow key={i} label={`${p.program} — ${p.restriction}`} median={p.median_price} globalMax={globalMax}
                    color={p.program === 'GE' ? 'hsl(180,60%,50%)' : 'hsl(35,70%,55%)'} count={p.record_count} prefix="A$" />
                ))}
              </SectionCard>
            )}
          </div>
        );
      }}
    />
  );
}

/* ────────────────────────────────
   🇯🇵 Japan: Generic Substitution Intelligence
   ──────────────────────────────── */
export function CountryWidgetJP() {
  return (
    <CountryWidgetGeneric country="JP" title="Japan — NHI Generic Substitution Intelligence" icon={<Banknote size={16} className="text-rose-500" />} accentColor="hsl(350,70%,55%)"
      renderContent={(data) => {
        const s = data.stats || {};
        const classes = data.classes || [];
        const globalMax = Math.max(...classes.map((c: { max_price?: number }) => c.max_price ?? 0), 1);

        const classColors: Record<string, string> = {
          '先発品': 'hsl(350,70%,55%)', '準先発品': 'hsl(35,80%,55%)', '後発品 (Generic)': 'hsl(200,60%,55%)',
        };
        return (
          <div className="flex flex-col gap-5">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <KpiCard label="NHI Median" value={fmt(s.median_nhi_price, '¥', 1)} valueClass="text-rose-500" />
              <KpiCard label="OG↔Generic Gap" value={s.og_generic_gap_pct != null ? `${s.og_generic_gap_pct}%` : '—'} />
              <KpiCard label="Generic Available" value={s.has_generic_pct != null ? `${s.has_generic_pct}%` : '—'} />
              <KpiCard label="Transitional">
                <div className="flex items-center gap-1.5">
                  <TestTubes size={14} className={s.total_transitional > 0 ? 'text-amber-500' : 'text-slate-300'} />
                  <span className="text-lg font-mono text-slate-700">{s.total_transitional ?? 0}</span>
                </div>
              </KpiCard>
            </div>

            {classes.length > 0 && (
              <SectionCard icon={<Repeat size={14} />} title="Price by Originator / Generic Class" gap={2}>
                {classes.map((c: { og_class: string; record_count: number; median_price: number; min_price?: number; max_price?: number; has_generic_count: number; transitional_count: number }) => (
                  <div key={c.og_class} className="flex flex-col gap-1">
                    <BulletRow label={c.og_class} median={c.median_price} min={c.min_price} max={c.max_price}
                      globalMax={globalMax} color={classColors[c.og_class] || 'hsl(0,0%,50%)'} count={c.record_count} prefix="¥" />
                    <div className="ml-[220px] flex gap-3 text-[10px] text-slate-400">
                      {c.has_generic_count > 0 && <span>🔄 {c.has_generic_count} with generic</span>}
                      {c.transitional_count > 0 && <span>⏳ {c.transitional_count} transitional</span>}
                    </div>
                  </div>
                ))}
              </SectionCard>
            )}
          </div>
        );
      }}
    />
  );
}

/* ────────────────────────────────
   🇰🇷 South Korea: HIRA Spec-Level
   ──────────────────────────────── */
export function CountryWidgetKR() {
  return (
    <CountryWidgetGeneric country="KR" title="South Korea — HIRA Spec-Level Pricing" icon={<BarChart3 size={16} className="text-sky-500" />} accentColor="hsl(200,70%,50%)"
      renderContent={(data) => {
        const s = data.stats || {};
        const specs = data.specs || [];
        const globalMax = Math.max(s.max_wa_price ?? 0, 1);
        return (
          <div className="flex flex-col gap-5">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <KpiCard label="WA Price (Med)" value={fmt(s.median_wa_price, '₩', 0)} valueClass="text-sky-600" />
              <KpiCard label="Specs" value={s.spec_count ?? 0} />
              <KpiCard label="Concentration" value={s.price_concentration != null ? `${s.price_concentration}×` : '—'} />
              <KpiCard label="Records" value={s.total_records ?? 0} />
            </div>

            {specs.length > 0 && (
              <SectionCard icon={<ArrowUpDown size={14} />} title="Price by Ingredient Spec" gap={2}>
                {specs.map((sp: { spec: string; ingredient_name: string; record_count: number; median_wa_price: number; min_wa_price?: number; max_wa_price?: number }, i: number) => (
                  <BulletRow key={i} label={sp.spec} median={sp.median_wa_price} min={sp.min_wa_price} max={sp.max_wa_price}
                    globalMax={globalMax} color="hsl(200,70%,55%)" count={sp.record_count} prefix="₩" />
                ))}
              </SectionCard>
            )}
          </div>
        );
      }}
    />
  );
}

/* ────────────────────────────────
   🇹🇼 Taiwan: NHI Classification & Price Intelligence
   ──────────────────────────────── */
export function CountryWidgetTW() {
  return (
    <CountryWidgetGeneric country="TW" title="Taiwan — NHI Price Intelligence" icon={<Tag size={16} className="text-teal-500" />} accentColor="hsl(170,60%,45%)"
      renderContent={(data) => {
        const s = data.stats || {};
        const classes = data.classifications || [];
        const dosageForms = data.dosage_forms || [];
        const globalMax = Math.max(...classes.map((c: { max_reimb_price?: number }) => c.max_reimb_price ?? 0), 1);
        const classColors: Record<string, string> = {};
        classes.forEach((c: { classification: string }, i: number) => {
          classColors[c.classification] = `hsl(${170 + i * 40}, 60%, ${50 - i * 5}%)`;
        });
        const zeroPct = s.total_all_records > 0 ? ((s.zero_price_count ?? 0) / s.total_all_records * 100).toFixed(0) : '0';
        return (
          <div className="flex flex-col gap-5">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <KpiCard label="Reimb Price (Med)" value={fmt(s.median_reimb_price, 'NT$')} valueClass="text-teal-600" subtitle={`${s.total_records ?? 0} priced records`} />
              <KpiCard label="Price Spread" value={s.price_spread != null ? `${s.price_spread}×` : '—'} subtitle={`${fmt(s.min_reimb_price, 'NT$')} → ${fmt(s.max_reimb_price, 'NT$')}`} />
              <KpiCard label="Manufacturers" value={s.manufacturer_count ?? 0} subtitle={`${s.supplier_count ?? 0} suppliers`} />
              <KpiCard
                label="Data Quality"
                value={`${zeroPct}% zero`}
                valueClass={Number(zeroPct) > 30 ? 'text-amber-500' : 'text-emerald-600'}
                subtitle={`${s.zero_price_count ?? 0} / ${s.total_all_records ?? 0} excluded`}
              />
            </div>

            {classes.length > 0 && (
              <SectionCard icon={<Tag size={14} />} title="Price by Classification (excl. zero-price)" gap={2}>
                {classes.map((c: { classification: string; compound_type: string; record_count: number; median_reimb_price: number; min_reimb_price?: number; max_reimb_price?: number }) => (
                  <BulletRow key={`${c.classification}-${c.compound_type}`}
                    label={`${c.classification} (${c.compound_type})`}
                    median={c.median_reimb_price} min={c.min_reimb_price} max={c.max_reimb_price}
                    globalMax={globalMax} color={classColors[c.classification] || 'hsl(170,60%,50%)'} count={c.record_count} prefix="NT$" />
                ))}
              </SectionCard>
            )}

            {dosageForms.length > 0 && (
              <SectionCard title="Dosage Forms">
                <div className="flex flex-wrap gap-2">
                  {dosageForms.map((d: { dosage_form: string; count: number; median_price: number }) => (
                    <span key={d.dosage_form} className="text-[11px] bg-white/60 border border-slate-200/50 text-slate-600 px-2.5 py-1 rounded-xl font-mono">
                      {d.dosage_form} <span className="text-teal-600">{d.count}</span>
                      <span className="text-slate-400 ml-1">({fmt(d.median_price, 'NT$')})</span>
                    </span>
                  ))}
                </div>
              </SectionCard>
            )}
          </div>
        );
      }}
    />
  );
}

/* ────────────────────────────────
   🇺🇸 United States: Medicare ASP Competition
   ──────────────────────────────── */
export function CountryWidgetUS() {
  return (
    <CountryWidgetGeneric country="US" title="United States — Medicare ASP Intelligence" icon={<DollarSign size={16} className="text-emerald-500" />} accentColor="hsl(160,65%,45%)"
      renderContent={(data) => {
        const s = data.stats || {};
        const hcpcs = data.hcpcs_codes || [];
        const globalMax = Math.max(...hcpcs.map((h: { max_payment_limit?: number }) => h.max_payment_limit ?? 0), 1);

        return (
          <div className="flex flex-col gap-5">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <KpiCard
                label="Billing Units"
                value={<>{s.hcpcs_count ?? 0} <span className="text-[12px] text-slate-400">HCPCS</span></>}
                valueClass="text-emerald-600"
                subtitle={`${s.total_records ?? 0} total records`}
              />
              <KpiCard label="Labelers">
                <div className="flex items-center gap-1.5">
                  <Users size={14} className="text-slate-400" />
                  <span className="text-lg font-mono text-slate-700">{s.labeler_count ?? 0}</span>
                </div>
              </KpiCard>
              <KpiCard label="NDC Count" value={s.ndc_count ?? 0} />
              <KpiCard label="Coinsurance" value={s.median_coinsurance != null ? `${s.median_coinsurance}%` : '—'} />
            </div>

            {hcpcs.length > 0 && (
              <SectionCard icon={<DollarSign size={14} />} title="Price by HCPCS Billing Unit" gap={2}>
                <div className="max-h-[350px] overflow-y-auto pr-1 custom-scrollbar flex flex-col gap-1.5 mt-2">
                  {hcpcs.map((h: { hcpcs_code: string; record_count: number; labeler_count: number; median_payment_limit: number; min_payment_limit?: number; max_payment_limit?: number; ndc_count: number }, i: number) => (
                    <BulletRow key={i}
                      label={`HCPCS: ${h.hcpcs_code} (${h.labeler_count} Labelers)`}
                      median={h.median_payment_limit} min={h.min_payment_limit} max={h.max_payment_limit}
                      globalMax={globalMax} color={i === 0 ? 'hsl(160,65%,50%)' : 'hsl(200,50%,55%)'} count={h.ndc_count} prefix="$" />
                  ))}
                </div>
              </SectionCard>
            )}
          </div>
        );
      }}
    />
  );
}

/* ────────────────────────────────
   🇨🇦 Canada (BC): PharmaCare Pricing Intelligence
   ──────────────────────────────── */

const ALL_BC_PLANS = [
  { code: 'I', label: 'Fair PharmaCare', short: 'I' },
  { code: 'C', label: 'Income Assistance', short: 'C' },
  { code: 'B', label: 'Residential Care', short: 'B' },
  { code: 'P', label: 'Palliative Care', short: 'P' },
  { code: 'W', label: 'First Nations', short: 'W' },
  { code: 'F', label: 'At Home', short: 'F' },
  { code: 'SA', label: 'Special Authority', short: 'SA' },
  { code: 'G', label: 'Psychiatric', short: 'G' },
  { code: 'NB', label: 'Non-Benefit', short: 'NB' },
  { code: 'NP', label: 'National', short: 'NP' },
  { code: 'Z', label: 'Assurance', short: 'Z' },
  { code: 'D', label: 'Cystic Fibrosis', short: 'D' },
];

interface BCSummaryStats {
  total_records?: number;
  benefit_count?: number;
  plan_count?: number;
  din_count?: number;
  manufacturer_count?: number;
  median_max_price?: number | null;
  median_lca_price?: number | null;
  median_rdp_price?: number | null;
  min_max_price?: number | null;
  max_max_price?: number | null;
  price_spread?: number | null;
}

interface BCPlanSummary {
  plan: string;
  plan_description: string;
  record_count: number;
  median_max_price: number | null;
  min_max_price?: number | null;
  max_max_price?: number | null;
  benefit_count: number;
}

interface BCSummaryData {
  stats?: BCSummaryStats;
  plans?: BCPlanSummary[];
}

export function CountryWidgetCA_BC() {
  const { drugId } = useDrug();
  const [data, setData] = useState<BCSummaryData | null>(null);
  const [loading, setLoading] = useState(false);
  const [year, setYear] = useState(2024);
  const [selectedPlans, setSelectedPlans] = useState<string[]>([]);
  const selectedPlansKey = useMemo(() => selectedPlans.join(','), [selectedPlans]);
  const allSelected = selectedPlans.length === 0; // empty = all

  useEffect(() => {
    if (!drugId) return;
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) setLoading(true);
    });
    const selectedPlansForFetch = selectedPlansKey ? selectedPlansKey.split(',') : [];
    const extra = selectedPlansForFetch.length > 0 ? { plan: selectedPlansForFetch } : undefined;
    fetchCountrySummary('CA_BC', drugId, year, extra)
      .then(res => { if (!cancelled) setData(res as BCSummaryData); })
      .catch(() => { if (!cancelled) setData(null); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [drugId, year, selectedPlansKey]);

  const togglePlan = (code: string) => {
    setSelectedPlans(prev =>
      prev.includes(code) ? prev.filter(c => c !== code) : [...prev, code]
    );
  };

  const visibleData = drugId ? data : null;
  const isLoading = Boolean(drugId) && loading;

  if (isLoading) {
    return <div className="flex items-center justify-center py-12"><Loader2 className="animate-spin text-slate-300" size={24} /></div>;
  }
  if (!visibleData) {
    return <div className="text-center py-8 text-slate-400 text-sm">No CA_BC data available ({year}).</div>;
  }

  const s = visibleData.stats || {};
  const plans = visibleData.plans || [];
  const globalMax = Math.max(...plans.map((p) => p.max_max_price ?? 0), s.max_max_price ?? 1);
  const totalRecords = s.total_records ?? 0;
  const benefitPct = totalRecords > 0 ? ((s.benefit_count ?? 0) / totalRecords * 100).toFixed(0) : '0';

  return (
    <div className="flex flex-col gap-4 animate-fade-in">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Banknote size={16} className="text-red-500" />
          <span className="text-sm font-medium text-slate-700">Canada (BC) — PharmaCare Pricing Intelligence</span>
        </div>
        <div className="flex gap-1">
          {[2022, 2023, 2024].map(y => (
            <button key={y} onClick={() => setYear(y)}
              className={`px-2.5 py-1 text-xs rounded-lg transition-all duration-200 ${year === y ? 'text-white shadow-sm' : 'bg-slate-100 text-slate-500 hover:bg-slate-200'}`}
              style={year === y ? { backgroundColor: 'hsl(0,70%,50%)', transitionTimingFunction: 'var(--ease-spring)' } : { transitionTimingFunction: 'var(--ease-spring)' }}
            >{y}</button>
          ))}
        </div>
      </div>

      {/* Plan Filter */}
      <div className="bg-white/50 border border-slate-200/50 rounded-2xl p-3.5">
        <div className="flex items-center gap-2 mb-2.5">
          <Shield size={14} className="text-red-400" />
          <span className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider">PharmaCare Plan Filter</span>
          <button onClick={() => setSelectedPlans([])}
            className={`ml-auto px-2 py-0.5 text-[10px] rounded-md transition-all ${allSelected ? 'bg-red-500 text-white' : 'bg-slate-100 text-slate-500 hover:bg-slate-200'}`}>
            All
          </button>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {ALL_BC_PLANS.map(p => {
            const active = allSelected || selectedPlans.includes(p.code);
            return (
              <button key={p.code} onClick={() => togglePlan(p.code)} title={p.label}
                className={`px-2 py-1 text-[10px] rounded-lg border transition-all duration-200 ${
                  active
                    ? 'bg-red-50 border-red-200 text-red-700 shadow-sm'
                    : 'bg-slate-50 border-slate-200/50 text-slate-400 hover:bg-slate-100'
                }`}
                style={{ transitionTimingFunction: 'var(--ease-spring)' }}
              >
                <span className="font-mono font-semibold">{p.short}</span>
                <span className="ml-1 hidden sm:inline">{p.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <KpiCard label="Max Price (Med)" value={fmt(s.median_max_price, 'C$')} valueClass="text-red-600" subtitle={`${s.total_records ?? 0} records`} />
        <KpiCard label="LCA Price (Med)" value={fmt(s.median_lca_price, 'C$')} />
        <KpiCard label="RDP Price (Med)" value={fmt(s.median_rdp_price, 'C$')} />
        <KpiCard
          label="Plans / DINs"
          value={`${s.plan_count ?? 0} / ${s.din_count ?? 0}`}
          subtitle={`${s.manufacturer_count ?? 0} manufacturers`}
        />
      </div>

      <div className="flex items-center gap-3 bg-white/40 border border-slate-200/50 rounded-xl px-4 py-2.5">
        <Shield size={14} className={Number(benefitPct) > 50 ? 'text-emerald-500' : 'text-amber-500'} />
        <span className="text-xs text-slate-500">PharmaCare Benefit Coverage:</span>
        <span className={`text-sm font-mono font-semibold ${Number(benefitPct) > 50 ? 'text-emerald-600' : 'text-amber-600'}`}>{benefitPct}%</span>
        <span className="text-[10px] text-slate-400">({s.benefit_count ?? 0} / {s.total_records ?? 0})</span>
      </div>

      <SectionCard icon={<ArrowRight size={14} />} title="Price Structure (Median)">
        <WaterfallBar stages={[
          { label: 'Max Price', value: s.median_max_price ?? null, color: 'hsl(0,70%,50%)' },
          { label: 'LCA Price', value: s.median_lca_price ?? null, color: 'hsl(200,60%,50%)' },
          { label: 'RDP Price', value: s.median_rdp_price ?? null, color: 'hsl(35,70%,50%)' },
        ]} />
        <div className="mt-2 text-[10px] text-slate-400">
          Price spread: {s.price_spread != null ? `${s.price_spread}×` : '—'} (range: {fmt(s.min_max_price, 'C$')} ~ {fmt(s.max_max_price, 'C$')})
        </div>
      </SectionCard>

      {plans.length > 0 && (
        <SectionCard icon={<BarChart3 size={14} />} title="Price by PharmaCare Plan" gap={2}>
          {plans.map((p) => (
            <div key={p.plan} className="flex flex-col gap-1">
              <BulletRow label={`${p.plan}`} median={p.median_max_price} min={p.min_max_price} max={p.max_max_price}
                globalMax={globalMax} color="hsl(0,70%,55%)" count={p.record_count} prefix="C$" />
              <div className="ml-[220px] flex gap-3 text-[10px] text-slate-400">
                <span title={p.plan_description}>{p.plan_description.length > 50 ? p.plan_description.slice(0, 47) + '...' : p.plan_description}</span>
                {p.benefit_count > 0 && <span className="text-emerald-500">✓ {p.benefit_count} benefit</span>}
              </div>
            </div>
          ))}
        </SectionCard>
      )}
    </div>
  );
}
