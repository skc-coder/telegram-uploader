#!/usr/bin/env python3
"""
General-Purpose Telegram Forum/Topic Folder Uploader (Telethon)
Uploads any directory tree to a Telegram Forum Supergroup:
  - Top-level folders -> Separate Forum Topics (channels within the group)
  - Nested subfolders -> Text separator messages with hashtags
  - Files -> Uploaded in sorted order into the corresponding Topic
Supports files up to 2 GB (or 4 GB with Telegram Premium).
"""

import os
import re
import json
import asyncio
import argparse
from telethon import TelegramClient
from telethon.tl.functions.channels import CreateChannelRequest, ToggleForumRequest
from telethon.tl.functions.messages import CreateForumTopicRequest


def natural_key(text):
    return [int(c) if c.isdigit() else c.lower() for c in re.split(r'(\d+)', text)]


def make_hashtag(name):
    tag = re.sub(r'[^a-zA-Z0-9_]+', '_', name.strip()).strip('_').lower()
    return f"#{tag}" if tag else ""


async def get_or_create_forum_group(client, group_name, group_id=None):
    if group_id:
        return await client.get_entity(group_id)

    res = await client(CreateChannelRequest(
        title=group_name,
        about=f"Organized archive: {group_name}",
        megagroup=True
    ))
    chat = res.chats[0]
    await client(ToggleForumRequest(channel=chat, enabled=True, tabs=True, sidebar=False))
    print(f"[+] Created Forum Group: {group_name} (ID: {chat.id})")
    return chat


async def create_topic(client, chat, title):
    res = await client(CreateForumTopicRequest(
        peer=chat,
        title=title[:128]
    ))
    for upd in res.updates:
        if hasattr(upd, "id"):
            return upd.id
    return res.updates[0].id


async def upload_tree(args):
    client = TelegramClient(args.session, args.api_id, args.api_hash)
    await client.start()

    state_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".uploaded_state.json")
    uploaded = set()
    if os.path.exists(state_file):
        with open(state_file, "r", encoding="utf-8") as f:
            uploaded = set(json.load(f))

    chat = await get_or_create_forum_group(client, args.group_name, args.group_id)

    root_dir = os.path.abspath(args.folder)
    top_entries = sorted(
        [d for d in os.listdir(root_dir) if os.path.isdir(os.path.join(root_dir, d))],
        key=natural_key
    )

    if not top_entries:
        top_entries = ["."]

    uploaded_count = 0
    skipped_count = 0
    failed_items = []

    for subject in top_entries:
        subject_path = root_dir if subject == "." else os.path.join(root_dir, subject)
        topic_title = args.group_name if subject == "." else subject
        topic_id = await create_topic(client, chat, topic_title)
        print(f"\n[*] Topic: {topic_title} (topic_id={topic_id})")

        for cur_root, dirs, files in os.walk(subject_path):
            dirs.sort(key=natural_key)
            files.sort(key=natural_key)
            if not files:
                continue

            rel_mod = os.path.relpath(cur_root, subject_path)
            if rel_mod != ".":
                parts = rel_mod.split(os.sep)
                tags = " ".join(filter(None, [make_hashtag(p) for p in parts]))
                if args.extra_tag:
                    tags = f"{tags} {args.extra_tag}".strip()
                sep_msg = f"━━━━━━━━━━━━━━━━━━━━\n📁 **{rel_mod}**\n{tags}"
                await client.send_message(chat, sep_msg, reply_to=topic_id)

            for fname in files:
                fpath = os.path.join(cur_root, fname)
                if fpath in uploaded:
                    skipped_count += 1
                    print(f"  [SKIP] {fname}")
                    continue

                print(f"  [UP]   {fname}")
                try:
                    await client.send_file(
                        chat,
                        fpath,
                        caption=fname,
                        reply_to=topic_id,
                        force_document=True
                    )
                    uploaded.add(fpath)
                    uploaded_count += 1
                    with open(state_file, "w", encoding="utf-8") as f:
                        json.dump(sorted(uploaded), f, indent=2)

                    if args.delete_after_upload and os.path.exists(fpath):
                        os.remove(fpath)
                        print(f"  [DEL]  {fname}")
                except Exception as e:
                    failed_items.append((fpath, str(e)))
                    print(f"  [FAIL] {fname}: {e}")

    await client.disconnect()
    print("\n================ UPLOAD SUMMARY ================")
    print(f"  Uploaded: {uploaded_count}")
    print(f"  Skipped:  {skipped_count}")
    print(f"  Failed:   {len(failed_items)}")
    if failed_items:
        print("  Failed files:")
        for fp, err in failed_items[:20]:
            print(f"    - {fp}: {err}")
    print("================================================")


def main():
    parser = argparse.ArgumentParser(description="General-purpose Telegram Forum/Topic folder uploader.")
    parser.add_argument("folder", help="Root folder to upload")
    parser.add_argument("--api-id", type=int, required=True, help="Telegram API ID from my.telegram.org")
    parser.add_argument("--api-hash", required=True, help="Telegram API Hash from my.telegram.org")
    parser.add_argument("--group-name", default="Uploaded Archive", help="Name of Forum Group to create")
    parser.add_argument("--group-id", type=int, default=None, help="Existing Forum Group ID (optional)")
    parser.add_argument("--extra-tag", default="", help="Extra hashtag to append to separators (e.g. '#topper_notes')")
    parser.add_argument("--delete-after-upload", action="store_true", help="Delete local file after successful upload")
    parser.add_argument("--session", default="tg_uploader", help="Telethon session name")
    args = parser.parse_args()
    asyncio.run(upload_tree(args))


if __name__ == "__main__":
    main()
