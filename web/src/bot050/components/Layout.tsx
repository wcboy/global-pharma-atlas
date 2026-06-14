import { CanvasToolbar } from "../canvas";
import { ChatPanel } from "../chat/ChatPanel";
import { IssuePreview } from "../sidebar-right/IssuePreview";
import { IssuesPanel } from "../sidebar-right/IssuesPanel";
import { Canvas } from "./Canvas";
import { LeftSidebar } from "./LeftSidebar";
import { RightSidebar } from "./RightSidebar";

export function Layout() {
  return (
    // h-full inherits the viewport-locked height from PolicyGraphPanel's
    // h-screen wrapper; overflow-hidden ensures sidebar scroll stays inside
    // each <aside>'s overflow-y-auto box and never propagates upward into
    // a document-level scroll that would shift the canvas/toolbar.
    <div className="bot050-layout relative flex h-full w-full overflow-hidden">
      <LeftSidebar />
      <Canvas />
      <RightSidebar />
      {/* Layout-relative left-center: the editing toolbar (add entity /
          group / delete / auto-layout) sits 12px past the LeftSidebar
          (w-64 = 16rem = 256px). Using `absolute` (not `fixed`) means the
          toolbar follows .bot050-layout's coordinate space, so when this
          panel is embedded inside a host shell (e.g. BOT003) with its own
          left chrome, the toolbar stays glued to BOT050's own LeftSidebar
          instead of jumping to viewport-x=268. In standalone mode the
          layout fills the viewport, so the pixel position is identical. */}
      <div className="absolute left-[268px] top-1/2 z-40 -translate-y-1/2">
        <CanvasToolbar />
      </div>
      {/* IssuesPanel self-positions in .bot050-layout: collapsed button
          stays bottom-left; expanded review window opens into the left
          half of this layout and can be resized by the user. */}
      <IssuesPanel />
      {/* Issue preview drawer — floats just to the right of IssuesPanel
          when a problem is clicked. Self-positions; renders nothing
          until previewIssueId is set in the store. */}
      <IssuePreview />
      {/* Right-side drawer for the graph-editing agent. Toggles between
          a floating launcher button (collapsed) and a 360px drawer. */}
      <ChatPanel />
    </div>
  );
}
