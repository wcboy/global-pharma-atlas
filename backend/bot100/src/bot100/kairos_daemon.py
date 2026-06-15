import glob
import logging
import os
import shutil
from datetime import datetime

logger = logging.getLogger("BOT100_Kairos")
logger.setLevel(logging.INFO)

class KairosDaemon:
    """
    Kairos autoDream Engine: Memory Consolidation
    Sweeps daily logs and learnings, condenses them into a Dream Proposal
    for the Agent to rewrite into long-term MECE stores.
    """
    def __init__(self, bot_root: str):
        self.bot_root = bot_root
        self.memory_dir = os.path.join(bot_root, "memory")
        self.logs_dir = os.path.join(self.memory_dir, "0_daily_logs")
        self.learnings_dir = os.path.join(self.memory_dir, "learnings")
        self.archive_dir = os.path.join(self.memory_dir, "archive")
        self.proposal_path = os.path.join(self.memory_dir, "DREAM_PROPOSAL.md")

        # Ensure directories exist
        os.makedirs(self.logs_dir, exist_ok=True)
        os.makedirs(self.learnings_dir, exist_ok=True)
        os.makedirs(self.archive_dir, exist_ok=True)

    def _sweep_files(self):
        """Finds all raw log files that need consolidation."""
        target_files = []

        # 1. Sweep daily logs
        for file in glob.glob(os.path.join(self.logs_dir, "*.md")):
            if not file.endswith("INDEX.md"):
                target_files.append(file)

        # 2. Sweep Learnings & Errors
        # Typically these are continually appended. We should read their diff since last dream,
        # but for simplicity in this bridge mode, we grab the whole file to summarize,
        # and then the Agent (after proposing) can truncate them.
        for fname in ["LEARNINGS.md", "ERRORS.md"]:
            fpath = os.path.join(self.learnings_dir, fname)
            if os.path.exists(fpath) and os.path.getsize(fpath) > 10: # > 10 bytes
                target_files.append(fpath)

        return target_files

    def _archive_file(self, filepath: str):
        """Moves a processed file to cold storage archive via date-based renaming."""
        if not os.path.exists(filepath):
            return

        basename = os.path.basename(filepath)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        archived_name = f"{timestamp}_{basename}"
        dest_path = os.path.join(self.archive_dir, archived_name)

        try:
            shutil.copy(filepath, dest_path)
            # Empty the file if it's LEARNINGS/ERRORS, otherwise delete daily log
            if basename in ["LEARNINGS.md", "ERRORS.md"]:
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write(f"# {basename.split('.')[0]}\n> Last consolidated: {timestamp}\n")
            else:
                os.remove(filepath)
            logger.info(f"Archived memory to: {archived_name}")
        except Exception as e:
            logger.error(f"Failed to archive {filepath}: {e}")

    def trigger_dream(self) -> dict:
        """
        The core bridging function.
        Gathers short-term memory, creates a proposal for structural routing.
        """
        files_to_dream = self._sweep_files()

        if not files_to_dream:
            logger.info("Kairos autoDream: No new raw memories to consolidate.")
            return {"status": "skipped", "reason": "no_raw_files"}

        proposal_content = [
            "# Kairos autoDream Proposal",
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "\n> **Agent Instruction**: Please review the following raw memories. Extract Entities, "
            "Rules, and Methods. Append them to the appropriate `1_core_knowledge`, `3_methods_tools`, "
            "`4_entities`, or `5_preferences` files. When done, update `memory/INDEX.md` if new files were created.\n"
        ]

        total_chars = 0
        for fpath in files_to_dream:
            basename = os.path.basename(fpath)
            proposal_content.append(f"\n## Source: {basename}")
            proposal_content.append("```markdown")
            try:
                with open(fpath, encoding="utf-8") as f:
                    content = f.read()
                    proposal_content.append(content)
                    total_chars += len(content)
            except Exception as e:
                proposal_content.append(f"[Error reading file: {e}]")
            proposal_content.append("```")

        # 1. Write the aggregated proposal
        with open(self.proposal_path, "w", encoding="utf-8") as f:
            f.write("\n".join(proposal_content))

        logger.info(f"Kairos autoDream: Assembled {len(files_to_dream)} files ({total_chars} chars) into {self.proposal_path}")

        # 2. Archive the raw files to prevent double-processing
        for fpath in files_to_dream:
            self._archive_file(fpath)

        return {
            "status": "success",
            "files_processed": len(files_to_dream),
            "proposal_path": self.proposal_path
        }

if __name__ == "__main__":
    # Test CLI execution
    bot_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    daemon = KairosDaemon(bot_root)
    res = daemon.trigger_dream()
    print(res)
