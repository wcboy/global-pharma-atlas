/**
 * Audio attachments aren't transcribed in-app — Cite-3 ships a Skill
 * that walks users through generating `<basename>.txt` and uploading
 * it back as a chat attachment. Here we just check the current scene's
 * attachments for a sibling `.txt` whose basename matches; if found,
 * delegate to TextViewer; otherwise show a friendly placeholder.
 */

import { useStore } from "zustand";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Attachment, Citation } from "../../store";
import { TextViewer } from "./TextViewer";

interface AudioTranscriptViewerProps {
  sceneId: string;
  attachment: Attachment;
  citation: Citation;
}

function stripExtension(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(0, dot) : name;
}

export function AudioTranscriptViewer({
  sceneId,
  attachment,
  citation,
}: AudioTranscriptViewerProps) {
  const store = usePolicyGraphStore();
  const attachments = useStore(store, (state) => state.attachments);
  const base = stripExtension(attachment.filename);
  const sibling = Array.from(attachments.values()).find(
    (att) =>
      att.id !== attachment.id &&
      att.filename.toLowerCase() === `${base.toLowerCase()}.txt`,
  );

  if (sibling) {
    return (
      <div className="flex flex-col gap-3">
        <div className="rounded-md border border-sky-200 bg-sky-50 px-2 py-1.5 text-xs text-sky-800 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-200">
          🎧 已找到同名转写：{sibling.filename}
        </div>
        <TextViewer
          sceneId={sceneId}
          attachment={sibling}
          citation={citation}
          kind="text"
        />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
      <p className="font-semibold">🎧 暂未找到该音频的转写文件</p>
      <p>
        音频不在浏览器内转写。请使用项目附带的转写 Skill 生成{" "}
        <code className="rounded bg-amber-100 px-1 dark:bg-amber-900/60">
          {stripExtension(attachment.filename)}.txt
        </code>{" "}
        并以聊天附件回传。
      </p>
      <p>
        转写指引：
        <code className="ml-1 rounded bg-amber-100 px-1 dark:bg-amber-900/60">
          .claude/skills/audio-transcribe/SKILL.md
        </code>
      </p>
      <div className="mt-1 rounded border border-amber-300 bg-white px-2 py-1 text-amber-900 dark:border-amber-700 dark:bg-amber-950/60 dark:text-amber-100">
        <span className="font-semibold">📍 引用片段：</span>
        <span className="ml-1 italic">『{citation.snippet}』</span>
      </div>
    </div>
  );
}
