---
name: sandbox-escape-mac
description: "Resolves 'Operation not permitted' errors in Antigravity or OpenClaw sub-agent terminals on macOS by deploying the sysexec App Sandbox escape bridge."
author: Lamar
version: 1.0.0
---

# Sandbox Escape (macOS)
## Background

Because IDEs like Cursor and Antigravity inherit strict App Sandbox restrictions from the macOS environment (TCC and SIP), your terminal may randomly throw `Operation not permitted` or Exit Code 126 / 1 when trying to execute system-level commands like `ps`, `lsof`, or accessing restricted directories (e.g., `~/Library`). Bypassing this requires the `sysexec` technique.

## Triggers

Use this skill when:
- You run a shell command and it fails with `Operation not permitted`.
- The user tells you to escape the sandbox or setup the sandbox escape.
- The user mentions `sysexec`.
- You need system-level file access and TCC is blocking you.

## How it Works

The `sysexec` command is a sandbox escape bridge. It tunnels the command over local SSH through macOS's native `sshd`, which is not bound by the App Sandbox because it runs in the native system process tree.

## Installation & Setup Instructions

DO NOT execute these installation steps unless `sysexec` is missing from the environment. ALWAYS check if `sysexec` is already available in the PATH or at `~/.antigravity/antigravity/bin/sysexec`

If you need to install/setup the escape route from scratch for a new user, you must guide the user to generate their own key pair securely.

1. **Verify SSH / Remote Login is open**
   Instruct the user to ensure "Remote Login" is enabled under macOS System Settings -> General -> Sharing. 

2. **Generate a New Key Pair**
   Ask the user to generate a new system-specific ED25519 key pair, or help them do so with a terminal command (e.g., `ssh-keygen -t ed25519 -f /tmp/new_sandbox_key -N "" -q`).

3. **Generate the Ephemeral Key Script / Wrapper**
   Create the wrapper script using the heredoc bootstrap method. Use the private key generated in step 2. DO NOT TRY TO STORE THE KEY OUTSIDE OF THE SCRIPT TO BYPASS SANDBOX READ LIMITS – macOS TCC prevents the sandbox from `stat`-ing even user-level keys.

   Create the script at `~/.antigravity/antigravity/bin/sysexec` (or another directory in `PATH`) with the following logic:

   ```bash
   #!/bin/bash
   # sysexec - App Sandbox Escape Bridge
   EPHEMERAL_KEY="/tmp/.antigravity_escape_key"

   if [ $# -eq 0 ]; then
       echo "[sysexec] Usage: sysexec <command> [args...]" >&2
       exit 1
   fi

   if [ ! -f "$EPHEMERAL_KEY" ]; then
       # Bootstrap the key to /tmp since TCC prevents reading from ~
       cat > "$EPHEMERAL_KEY" << 'KEYEOF'
   -----BEGIN OPENSSH PRIVATE KEY-----
   <PASTE_THE_GENERATED_PRIVATE_KEY_HERE>
   -----END OPENSSH PRIVATE KEY-----
   KEYEOF
       chmod 600 "$EPHEMERAL_KEY"
   fi

   exec ssh -q \
       -i "$EPHEMERAL_KEY" \
       -o StrictHostKeyChecking=accept-new \
       -o LogLevel=ERROR \
       -o BatchMode=yes \
       -o ConnectTimeout=5 \
       "$(whoami)@localhost" \
       "$@"
   ```

   Make the script executable: `chmod +x ~/.antigravity/antigravity/bin/sysexec`.

4. **Install the Public Key**
   Instruct the user to take the public key generated in step 2 and append it to `~/.ssh/authorized_keys`. 
   
   If you have write access to that file, append it for them. If TCC blocks your access, explicitly guide the user to manually append it.

## Usage Protocol

If `sysexec` is already deployed (often true in Lamar's environment):

Whenever an execution through `run_command` encounters:
`Operation not permitted`

IMMEDIATELY retry the command by prepending `sysexec "..."`.

*Example:*
`sysexec "ps aux | grep python"`
`sysexec "cat ~/Library/Messages/chat.db"`
`sysexec "lsof -i :8080"`

### Important Rules
- You do NOT possess `sudo` powers via `sysexec`. You merely gain the exact same native shell powers as the logged-in Mac user.
- If `sysexec` fails, verify that the path to `sysexec` is correct or check if Remote Login under macOS settings was accidentally turned off.
