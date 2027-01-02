# Changelog

One line per change, newest first. Pull requests add their line under **Unreleased**.

## Unreleased

- Instagram posts without a video are read: every picture of a photo or carousel, plus the whole caption, go to the judging step like a video does. Links from the app's Share button (`instagram.com/share/...`) now count as Instagram: read with the login, pacing and rest rules (they were read logged out as an unknown site, and a picture post failed with "There is no video in this post"). Carousels that mix pictures and videos keep both. Captions of links are kept up to 2,200 characters (was 300).
- Tools are judged against the user's computer: `brain.py index` hands over `Computer.md` from the Brain repo as `computer`. New "worth trying" value `by hand`: the PC can run it, the sandbox can't. The sandbox pre-check knows the sandbox's limits and skips a tool that can't run there.
- While Instagram rests, `inbox.py` reports its links as waiting at every check, so a receipt does not stay on "reading it" and cause a false late warning.
- The n8n sources match what is live: receipts for shared videos and tool tests, the sign of life from the PC, and "From your tool test" on notes that come from a test.
- Note updates that come from a sandbox test carry `origin: test`, so Telegram need not call them "From a video".
- `inbox.py check` sends n8n a sign of life every 5 minutes, also during a long run, so that silence means the PC is off.
- Receipts: `sandbox.py` tells n8n when a test starts and how long it can take, and `inbox.py` reports links that keep waiting, with the reason and when they are tried again.
- A sandbox test that did not run properly is offered again at the next check (it used to take 12 hours), at most 3 failed tries per tool; an expired Claude login is not counted.
- Sandbox: the pre-check also advises on Run all (`advice` yes / careful / no, with a plain reason) for the "Tools waiting to be tried" message, and lists at most 3 red flags in plain words. The message ends with a verdict. A tool that gets a key is never a plain yes; no valid advice, a missing key or a tool that cannot be tested sends none.
- The approval message says when a sandbox test of the note's tools can follow (repo copy synced with the live workflow).
- Sandbox: a tool whose key is not in `keys.env` yet is shown as "needs something first" with the key's name, not as ready. It stays queued, and is offered again by itself once the key is there. A test uses the tool's own spend limit, at most 1 USD.
- An expired Claude login on the PC is named as such: the inbox asks once in Telegram for `claude auth login`, keeps the videos and tries again every hour; a sandbox pre-check waits instead of filing the tool as "needs". Errors from headless Claude carry what it printed on stdout too.
- Share a video from the phone: a link sent to the new n8n workflow "Link Inbox" is read by the PC within about 5 minutes (`scripts/inbox.py check`, Task Scheduler), judged by headless Claude with narrow permissions, and what is new arrives in Telegram for Approve. Settings `INBOX_*`; setup in SETUP step 8.
- Approve no longer refuses a video proposal because a conversation point was added to the note: `brain.py` sends `base_content`, and n8n refuses only when the video part changed. The current conversation part is always kept, also when a new note's path was taken by a conversation-only note. The repo copy of the workflow has "Keep Conversation Part" now.
- One interest list: `brain.py index` returns `interests` from `Interests.md` in the Brain repo, and the skill uses it instead of the Areas in goals.md.
- Telegram messages say where they come from (🎬 video, 🧪 tool test), what each button does and why something was not saved. Confirmations are silent, notices are HTML (a lone `_` no longer stops them), a failed workflow sends an alert, and a proposal without an answer expires after 7 days without counting as a Reject.
- Docs: SETUP step 7 lists every sandbox setting with its default, the `sandbox.vmx` name the scripts insist on, the VMware shared folders and guest isolation, and the three firewall commands; step 5c says how to find the Telegram chat id. README shows the by-hand sandbox check and the sandbox in "Safety in one look".
- Sandbox "Tested" proposals carry the whole test summary (trimmed only past 1,500 characters, at the end of a sentence; it was cut at 300, mid-sentence) and list a link once when the source and the official link are the same. The Telegram result summary is trimmed the same way.
- n8n "Approve Brain Note": the Approve and Test in sandbox messages escape the characters _ * [ and backtick (a summary or title with them used to be refused by Telegram and never arrive); the Saved / Not saved / Stale notices are plain text. Sandbox error notices are plain text too, so `sandbox.py` no longer escapes them.
- Sandbox, from the first live test (ripgrep): the Telegram result is kept short (5 "odd" lines, summary capped) and the characters _ * [ and backtick are escaped, so Telegram no longer refuses it; the "before" record waits for the VM's desktop to finish starting, and kernel threads, on-demand Ubuntu services and desktop housekeeping files are left out of "changed" and "odd". Result folders use the PC's local date; the report's Source line no longer repeats a link.
- Sandbox: `check` and `run` also log to `~/video-digest/sandbox/sandbox.log` (rolled over at 1 MB), crashes included, since Task Scheduler starts them with `pythonw` and no console.
- Sandbox: headless Claude now starts on Windows. npm's `claude.cmd` shim is followed to its `claude.exe` (never run through cmd.exe, which would re-parse the prompt); `CLAUDE_BIN` in `.env` overrides.
- Sandbox testing: "Test in sandbox" in Telegram queues a tool; with the PC on, Claude pre-checks it, Run all starts the tests, and headless Claude drives a throwaway Ubuntu VM through `sandbox.py` (install, record packages, files, processes and network, check the reel's claim). The VM's only way out is a filtering proxy on a host-only network. Results go to Telegram, a "Tested" line proposed for the Brain note, and a full report on the PC. Proposals carry `try_now`; n8n workflows are kept as Workflow SDK sources.
- MIT LICENSE; THIRD_PARTY_NOTICES.md keeps the MIT notice of bradautomates/claude-video (six frame functions in media_digest.py) and credits devinilabs/claude-watch (idea only). README gains How to run and linked credits; the "private repo" line is gone. Personal names and the Brain repo name removed from tracked files.

## 3.0.0 (2026-11-25): links in, only new knowledge out
- `video_digest.py run --urls <file or links>`: Instagram, YouTube, TikTok or any yt-dlp link, through the same pipeline. Instagram keeps the Firefox login and its stop rules; other sites are read logged out and a refusal fails that link only. Creator handles still work.
- Videos over 10 minutes keep up to `MAX_FRAMES_LONG` (60) key frames and read on-screen text every 10 s.
- Judging is now "new or noise" against the Brain: only knowledge the Brain does not hold is proposed, each item marked try now / later / just good to know. Notes in English with the original term in brackets. Trading and investing are recorded as claims, never advice. The use/park/skip verdicts and `tools.csv` are gone.
- `brain.py index` tallies the Approve / Reject choices n8n saves in `video-digest/choices/`; rejected topics rank lower.
- `goals.md` now says what the Brain is for and its areas.
- Removed: the Sunday task, the session-start check, `creators.txt`, CONTRIBUTING.md.

## 2.0.0 (2026-11-25): video-digest
- ig-digest and media-digest merged into one skill, `skills/video-digest`; `ig_digest.py` renamed `video_digest.py`. Built on justyk99's ig-digest 1.4 and media-digest 1.1.
- Renamed the project video-digest; output folder `~/video-digest` (`VIDEO_DIGEST_HOME`; `IG_DIGEST_HOME` still works).
- Settings in `.env` (`vd_config.py`, template `.env.example`); `ASR_ENGINE` switches speech-to-text between sensevoice and qwen3.
- Key frames per reel (`key_frames.py`): scene changes plus one every few seconds, capped; Claude looks at them for the cards. `drop-frames` deletes them once the card exists.
- A transcript with too few words a minute is labelled `may be unreliable`.
- `brain.py`: `index` lists the Brain's notes, `propose` sends merge or new-topic proposals to an n8n webhook for Telegram approval. Replaces `playbook.md`.

## 1.4.0 (2026-11-22)
- First shared version. Goals now live in `~/ig-digest/goals.md` (see `goals.example.md`), not in SKILL.md.
- Output folder defaults to `~/ig-digest` (`IG_DIGEST_HOME` still overrides it).
- media-digest ships in the same repo, because ig-digest uses it for speech-to-text.
- Added README, SETUP, CONTRIBUTING, this changelog and a pull request template.

## 1.3.0 (2026-11-10)
- Judges methods and apps, not only installable tools. Keeps a learning guide, `playbook.md`.

## 1.2.0
- Reads every post: speech plus on-screen text, photos and carousels, and the reels tab.
- Weekly mode: Task Scheduler runs the listing and reading on Sundays; a session-start line reports what is new or wrong.

## 1.1.0
- Reads every reel (no more picking by caption).

## 1.0.0
- Instagram creators to post lists to transcripts to verdicts. Stops at the first login wall or rate limit.
