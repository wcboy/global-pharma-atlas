import { FileList } from "../sidebar-right/FileList";
import { EvidenceFactsPanel } from "../sidebar-right/EvidenceFactsPanel";
import { IssueSolutionsPanel } from "../sidebar-right/IssueSolutionsPanel";
import { NarrativeList } from "../sidebar-right/NarrativeList";
import { PropertyEditor } from "../sidebar-right/PropertyEditor";
import { RevisionsTimeline } from "../sidebar-right/RevisionsTimeline";
import { SelectionInfo } from "../sidebar-right/SelectionInfo";
import { CollapsibleSection } from "./CollapsibleSection";

export function RightSidebar() {
  return (
    <aside
      aria-label="Right sidebar"
      className="bot050-right-sidebar relative z-10 w-72 shrink-0 border-l border-black/10 bg-zinc-50 p-4 dark:border-white/10 dark:bg-zinc-950 flex flex-col gap-4 overflow-y-auto"
    >
      <section>
        <h2 className="text-xs font-semibold uppercase opacity-60 mb-2">Selection</h2>
        <SelectionInfo />
      </section>
      <CollapsibleSection storageKey="issue_proposals" title="拟解决方案" defaultCollapsed={false}>
        <IssueSolutionsPanel />
      </CollapsibleSection>
      <CollapsibleSection storageKey="evidence_facts" title="证据事实" defaultCollapsed={false}>
        <EvidenceFactsPanel />
      </CollapsibleSection>
      <section>
        <h2 className="text-xs font-semibold uppercase opacity-60 mb-2">Properties</h2>
        <PropertyEditor />
      </section>
      <section>
        <h2 className="text-xs font-semibold uppercase opacity-60 mb-2">Narratives</h2>
        <NarrativeList />
      </section>
      <CollapsibleSection storageKey="files" title="文件" defaultCollapsed>
        <FileList />
      </CollapsibleSection>
      <CollapsibleSection storageKey="revisions" title="历史变动" defaultCollapsed>
        <RevisionsTimeline />
      </CollapsibleSection>
    </aside>
  );
}
