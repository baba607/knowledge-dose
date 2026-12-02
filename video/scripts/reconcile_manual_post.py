#!/usr/bin/env python3
"""One-off: mark a vault video's platform as posted outside the pipeline
(e.g. published by a diagnostic run) and finish the entry if complete.

Usage:
  python reconcile_manual_post.py <topic_id> <platform> <post_id>

Example:
  python reconcile_manual_post.py shahad-kabhi-kharab-nahi instagram \
      https://www.instagram.com/reel/DgcKF3zBnwO/

Loads the vault manifest, marks the platform done, and if every platform
is done calls run.finish_entry (deletes the vault video asset, moves the
entry to done, updates state.json + topics_db.json). Otherwise it just
saves the manifest. The workflow then commits video/state.json +
video/topics_db.json back to main. Without this step the next daily run
would retry the platform and post a DUPLICATE.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vault
import run as runmod

topic_id, platform, post_id = sys.argv[1], sys.argv[2], sys.argv[3]

manifest = vault.load_manifest()
entry = manifest["pending"].get(topic_id)
if entry is None and topic_id in manifest.get("quarantined", {}):
    # A quarantined video can still be published by hand (e.g. a
    # diagnostic run proved the host was at fault, not the file).
    # Restore it to pending first so finish_entry can close it out.
    entry = manifest["quarantined"].pop(topic_id)
    manifest["pending"][topic_id] = entry
    print(f"restored {topic_id} from quarantined to pending for reconcile")
if entry is None:
    raise SystemExit(f"not pending in vault: {topic_id}")
if platform not in entry["platforms"]:
    raise SystemExit(f"no {platform} platform on {topic_id}")
entry["platforms"][platform] = {"status": "done", "id": str(post_id),
                                 "error": None}
state = runmod.load("state.json")
if all(s["status"] == "done" for s in entry["platforms"].values()):
    runmod.finish_entry(manifest, state, topic_id, entry)
    print(f"reconciled: {topic_id} fully done, entry finished")
else:
    vault.save_manifest(manifest)
    print(f"reconciled: {platform} done for {topic_id}; still pending others")
